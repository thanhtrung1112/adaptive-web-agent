"""Build W10 failure/cost analysis, W11 holdout, and W12 stability reports."""

import argparse
import csv
import json
import shutil
import statistics
from collections import Counter
from itertools import product
from pathlib import Path

from w6.freeze import write_json
from w9.report import API_COUNTS, COUNTS, IDENTITY, RUN_ERRORS, ablation, read_json, read_rows, read_run
from w9.run import CONFIGS, PROFILES, STABILITY_TASKS, aggregate, usage

AUDIT_KEYS = (
    "index",
    "prompt_sha256",
    "requested_model",
    "returned_model",
    "schema_name",
    "schema_sha256",
    "seconds",
    "status",
    "usage",
    "error_code",
)


def sanitize_calls(audit_path):
    """Strip provider request/response identifiers while preserving usage and hashes."""
    if not audit_path.exists():
        return []
    cleaned = []
    for line in audit_path.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        raw = json.loads(line)
        entry = {key: raw[key] for key in AUDIT_KEYS if key in raw and raw[key] is not None}
        cleaned.append(entry)
    return cleaned


def write_jsonl(path, records):
    lines = [json.dumps(record, ensure_ascii=False) for record in records]
    path.write_text(("\n".join(lines) + "\n") if lines else "", encoding="utf-8", newline="\n")


def _validate_run(path, expected_profile, expected_tasks, expected_repeats, expected_policies):
    metadata = read_json(path / "metadata.json")
    summary = read_json(path / "summary.json")
    modes = tuple(map(tuple, metadata["mutation_seeds"]))
    configs, tasks = metadata["configs"], metadata["tasks"]
    if (
        metadata["profile"] != expected_profile
        or modes != PROFILES[expected_profile]
        or tasks != expected_tasks
        or metadata["repeats"] != expected_repeats
        or set(metadata["policies"]) != set(expected_policies)
        or not configs
        or set(configs) - set(CONFIGS)
        or len(configs) != len(set(configs))
    ):
        raise ValueError(f"{path}: unexpected metadata for {expected_profile} profile")
    if not (metadata.get("finished_utc") and metadata.get("git_commit") and metadata.get("source_sha256_lf")):
        raise ValueError(f"{path}: run completion or source provenance is missing")

    expected = {
        (configuration, policy, repeat, task, *mode)
        for configuration, policy, repeat, task, mode in product(
            configs, expected_policies, range(1, expected_repeats + 1), tasks, modes
        )
    }
    if not summary["complete"] or summary["completed"] != len(expected) or summary["expected"] != len(expected):
        raise ValueError(f"{path}: incomplete {expected_profile} run")

    rows = read_rows(path / "results.csv")
    actual = {(row["configuration"], row["policy"], row["repeat"], row["task_id"], row["mutation"], row["seed"]) for row in rows}
    if len(rows) != len(expected) or actual != expected:
        raise ValueError(f"{path}: duplicate or missing cases")

    for configuration in configs:
        for policy in expected_policies:
            group = [row for row in rows if row["configuration"] == configuration and row["policy"] == policy]
            recorded = summary["configurations"][f"{configuration}/{policy}"]
            if any(recorded.get(key) != value for key, value in aggregate(group).items()):
                raise ValueError(f"{path}: summary disagrees with results.csv for {configuration}/{policy}")

    audit_path = path / "llm-calls.jsonl"
    calls = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line] if "a2" in configs else []
    logged = usage(calls)
    for key in API_COUNTS:
        if sum(row[key] for row in rows if row["configuration"] == "a2") != logged[key] or any(
            row[key] for row in rows if row["configuration"] != "a2"
        ):
            raise ValueError(f"{path}: results.csv disagrees with provider audit for {key}")
    return {key: metadata[key] for key in IDENTITY}, rows, calls


def _copy_sample_cases(run_dir, dest_dir, rows, limit=4):
    selected = []
    seen = set()
    # Prioritize failed agent cases, then recovered agent cases, then failed baselines.
    priority = [
        *[row for row in rows if not row["success"] and row["configuration"] in {"a1", "a2"}],
        *[row for row in rows if row["success"] and row["recovered"] > 0 and row["configuration"] in {"a1", "a2"}],
        *[row for row in rows if not row["success"]],
        *rows,
    ]
    for row in priority:
        trace_val = row.get("trace")
        if not trace_val:
            continue
        rel_trace = Path(trace_val)
        key = rel_trace.as_posix()
        if key in seen:
            continue
        src_trace = run_dir / rel_trace
        src_obs = src_trace.parent.parent / "observations" / src_trace.name
        if src_trace.exists() and src_obs.exists():
            dst_trace = dest_dir / rel_trace
            dst_obs = dst_trace.parent.parent / "observations" / dst_trace.name
            dst_trace.parent.mkdir(parents=True, exist_ok=True)
            dst_obs.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_trace, dst_trace)
            shutil.copy2(src_obs, dst_obs)
            selected.append(key)
            seen.add(key)
        if len(selected) >= limit:
            break
    return selected


def _package_run_subset(run_dir, dest_dir, rows, is_live):
    dest_dir.mkdir(parents=True, exist_ok=True)
    for filename in ("metadata.json", "results.csv", "summary.json"):
        shutil.copy2(run_dir / filename, dest_dir / filename)
    if is_live:
        write_jsonl(dest_dir / "llm-calls.jsonl", sanitize_calls(run_dir / "llm-calls.jsonl"))
    return _copy_sample_cases(run_dir, dest_dir, rows)


def analyze_w10(local_dir, live_dir):
    """Build W10 latency, token/cost, and failure mode analysis from W9 dev runs."""
    dev_report = ablation([local_dir, live_dir])
    _, local_rows = read_run(local_dir)
    _, live_rows = read_run(live_dir)
    all_rows = local_rows + live_rows
    live_calls = sanitize_calls(live_dir / "llm-calls.jsonl")
    call_durations = sorted(call["seconds"] for call in live_calls)

    configs_out = {}
    for cfg in CONFIGS:
        group = [row for row in all_rows if row["configuration"] == cfg]
        if not group:
            continue
        agg = aggregate(group)
        usd = agg["estimated_usd_with_reported_usage"]
        calls_count = agg["api_calls"]
        configs_out[cfg] = {
            **agg,
            "mean_seconds": round(statistics.mean(row["seconds"] for row in group), 6),
            "usd_per_task": round(usd / len(group), 9) if usd is not None else None,
            "usd_per_api_call": round(usd / calls_count, 9) if (usd is not None and calls_count) else 0.0,
            "failure_modes_by_mutation": {
                mode: dict(Counter(row["failure"] for row in group if row["mutation"] == mode and row["failure"]))
                for mode, _ in PROFILES["dev"]
                if any(row["mutation"] == mode and row["failure"] for row in group)
            },
        }

    failing_cases = []
    for run_dir, rows in ((local_dir, local_rows), (live_dir, live_rows)):
        for row in rows:
            if row["success"]:
                continue
            trace_rel = Path(row["trace"])
            obs_path = run_dir / trace_rel.parent.parent / "observations" / trace_rel.name
            diagnostic = None
            if obs_path.exists():
                observations = read_json(obs_path)
                failing_step = next((step for step in observations if step.get("failure")), observations[-1] if observations else None)
                if failing_step:
                    diagnostic = {
                        "step": failing_step.get("step"),
                        "failure": failing_step.get("failure"),
                        "semantic": failing_step.get("semantic"),
                        "semantic_guard": failing_step.get("semantic_guard"),
                        "fallback": failing_step.get("fallback"),
                        "llm_guard": failing_step.get("llm_guard"),
                    }
            if row["configuration"] in {"a1", "a2"} or diagnostic is not None:
                failing_cases.append({
                    "configuration": row["configuration"],
                    "task_id": row["task_id"],
                    "module": row["module"],
                    "mutation": row["mutation"],
                    "seed": row["seed"],
                    "failure": row["failure"],
                    "seconds": row["seconds"],
                    "steps": row["steps"],
                    "diagnostic": diagnostic,
                })

    return {
        "scope": "W10 latency, cost, and failure mode analysis (on W9 dev benchmark)",
        "provenance": dev_report["provenance"],
        "configurations": configs_out,
        "live_api_latency": {
            "calls": len(call_durations),
            "min_seconds": min(call_durations) if call_durations else None,
            "median_seconds": statistics.median(call_durations) if call_durations else None,
            "max_seconds": max(call_durations) if call_durations else None,
        },
        "a2_vs_a1": dev_report["a2_vs_a1"],
        "detailed_failing_cases": failing_cases,
    }


def write_w10_outputs(output_dir, report, figure=False):
    output_dir.mkdir(parents=True, exist_ok=False)
    write_json(output_dir / "w10-analysis.json", report)

    lines = [
        "| Cấu hình | Thành công | Mean bước | Median / P95 (s) | Mean (s) | Gọi API | Token (in / cached / out) | Chi phí (USD) | USD / task | Lỗi chính |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for cfg, row in report["configurations"].items():
        usd = row["estimated_usd_with_reported_usage"]
        usd_text = f"{usd:.7f}" if usd is not None else "n/a"
        usd_task = f"{row['usd_per_task']:.7f}" if row["usd_per_task"] is not None else "n/a"
        failures = ", ".join(f"{k}:{v}" for k, v in sorted(row["failure_modes"].items())) or "—"
        lines.append(
            f"| {cfg} | {row['success']}/{row['runs']} ({row['success_rate']:.1%}) | "
            f"{row['mean_steps']:.2f} | {row['median_seconds']:.3f} / {row['p95_seconds']:.3f} | "
            f"{row['mean_seconds']:.3f} | {row['api_calls']} | "
            f"{row['input_tokens']} / {row['cached_tokens']} / {row['output_tokens']} | "
            f"{usd_text} | {usd_task} | {failures} |"
        )
    (output_dir / "table.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    fm_lines = [
        "# W10 · Phân tích Failure Modes (tập dev 200 ca / cấu hình)",
        "",
        "## Tổng hợp theo cấu hình và mutation",
        "",
        "| Cấu hình | Tổng lỗi | Chi tiết theo mutation |",
        "|---|---:|---|",
    ]
    for cfg, row in report["configurations"].items():
        total_fail = row["runs"] - row["success"]
        by_mut = "; ".join(
            f"{mode}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
            for mode, counts in row["failure_modes_by_mutation"].items()
        ) or "—"
        fm_lines.append(f"| {cfg} | {total_fail} | {by_mut} |")

    fm_lines.extend(["", "## Chi tiết các ca lỗi ở A1 / A2", ""])
    for case in report["detailed_failing_cases"]:
        if case["configuration"] not in {"a1", "a2"}:
            continue
        diag = case.get("diagnostic") or {}
        sem = diag.get("semantic") or {}
        guard = diag.get("semantic_guard") or {}
        fb = diag.get("fallback") or {}
        fm_lines.append(
            f"- **{case['configuration']} · {case['task_id']} ({case['module']}, {case['mutation']} s{case['seed']})** "
            f"— bước {diag.get('step')}: `{case['failure']}`; "
            f"semantic score={sem.get('score')} (margin={sem.get('margin')}), "
            f"guard={guard.get('reason')} (score={guard.get('score')}); "
            f"LLM fallback={fb.get('decision', 'không gọi')}."
        )
    (output_dir / "failure-modes.md").write_text("\n".join(fm_lines) + "\n", encoding="utf-8", newline="\n")

    if figure:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        cfgs = list(report["configurations"].keys())
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.5), layout="constrained")
        x = range(len(cfgs))
        medians = [report["configurations"][c]["median_seconds"] for c in cfgs]
        p95s = [report["configurations"][c]["p95_seconds"] for c in cfgs]
        w = 0.36
        b1 = ax1.bar([i - w / 2 for i in x], medians, width=w, label="Median (s)")
        b2 = ax1.bar([i + w / 2 for i in x], p95s, width=w, label="P95 (s)")
        ax1.bar_label(b1, fmt="%.2f", padding=2, fontsize=8)
        ax1.bar_label(b2, fmt="%.2f", padding=2, fontsize=8)
        ax1.set(title="W10 · Độ trễ thực thi (giây)", ylabel="Giây", ylim=(0, max(p95s) * 1.25))
        ax1.set_xticks(list(x), cfgs)
        ax1.legend(frameon=False)
        ax1.spines[["top", "right"]].set_visible(False)
        ax1.yaxis.grid(alpha=0.18)

        modes = sorted({mode for c in cfgs for mode in report["configurations"][c]["failure_modes"]})
        bottom = [0] * len(cfgs)
        for mode in modes:
            vals = [report["configurations"][c]["failure_modes"].get(mode, 0) for c in cfgs]
            ax2.bar(list(x), vals, bottom=bottom, label=mode)
            bottom = [b + v for b, v in zip(bottom, vals)]
        ax2.set(title="W10 · Phân bố lỗi (trên 200 ca)", ylabel="Số ca thất bại", ylim=(0, max(bottom or [1]) * 1.22))
        ax2.set_xticks(list(x), cfgs)
        ax2.legend(frameon=False, fontsize=8)
        ax2.spines[["top", "right"]].set_visible(False)
        ax2.yaxis.grid(alpha=0.18)
        fig.savefig(output_dir / "latency-failure.png", dpi=160)
        plt.close(fig)


def analyze_w11(run_dirs):
    """Validate and aggregate W11 holdout runs (W5_COMBINED seeds 29 and 47)."""
    expected_tasks = list(load_tasks_safe())
    reference = None
    groups = {}
    packaged = []
    for path in run_dirs:
        identity, rows, _ = _validate_run(path, "holdout", expected_tasks, 1, ("frozen",))
        if reference is not None and reference != identity:
            raise ValueError(f"{path}: provenance differs across holdout runs")
        reference = identity
        is_live = any(row["configuration"] == "a2" for row in rows)
        packaged.append((path, rows, is_live))
        for cfg in dict.fromkeys(row["configuration"] for row in rows):
            if cfg in groups:
                raise ValueError(f"{path}: duplicate configuration {cfg}")
            groups[cfg] = [row for row in rows if row["configuration"] == cfg]

    measured = {}
    for cfg in CONFIGS:
        if cfg not in groups:
            continue
        group = groups[cfg]
        measured[cfg] = {
            **aggregate(group),
            "by_seed": {str(seed): aggregate([row for row in group if row["seed"] == seed]) for _, seed in PROFILES["holdout"]},
        }
    a2_errors = [row for row in groups.get("a2", []) if row["failure"] in RUN_ERRORS or row["api_error"] in RUN_ERRORS]
    paired = None
    if {"a1", "a2"} <= groups.keys() and not a2_errors:
        base = {(r["task_id"], r["mutation"], r["seed"]): r["success"] for r in groups["a1"]}
        gains = [(r["task_id"], r["mutation"], r["seed"]) for r in groups["a2"] if r["success"] and not base[(r["task_id"], r["mutation"], r["seed"])]]
        losses = [(r["task_id"], r["mutation"], r["seed"]) for r in groups["a2"] if not r["success"] and base[(r["task_id"], r["mutation"], r["seed"])]]
        paired = {
            "gains": gains,
            "losses": losses,
            "ties": len(base) - len(gains) - len(losses),
            "delta_percentage_points": 100 * (len(gains) - len(losses)) / len(base),
        }
    report = {
        "scope": "W11 holdout robustness (W5_COMBINED seeds 29 and 47)",
        "provenance": reference,
        "configurations": measured,
        "missing_configurations": [c for c in CONFIGS if c not in groups],
        "a2_infrastructure_errors": len(a2_errors) if "a2" in groups else None,
        "a2_vs_a1": paired,
    }
    return report, packaged


def write_w11_outputs(output_dir, report, packaged, figure=False):
    output_dir.mkdir(parents=True, exist_ok=False)
    samples = {}
    for run_dir, rows, is_live in packaged:
        folder_name = "holdout-live" if is_live else "holdout-local"
        samples[folder_name] = _package_run_subset(run_dir, output_dir / folder_name, rows, is_live)
    report["sample_traces"] = samples
    write_json(output_dir / "holdout.json", report)

    lines = [
        "| Cấu hình | Task đạt | Task success | Seed 29 | Seed 47 | Phục hồi đúng / cơ hội | Chọn nhầm | Median / P95 (s) | Gọi API | Chi phí (USD) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for cfg, row in report["configurations"].items():
        s29 = row["by_seed"]["29"]["success_rate"]
        s47 = row["by_seed"]["47"]["success_rate"]
        usd = row["estimated_usd_with_reported_usage"]
        usd_text = f"{usd:.7f}" if usd is not None else "n/a"
        lines.append(
            f"| {cfg} | {row['success']}/{row['runs']} | {row['success_rate']:.1%} | "
            f"{s29:.1%} | {s47:.1%} | {row['recovered']}/{row['recovery_opportunities']} | "
            f"{row['wrong_selection']} | {row['median_seconds']:.3f} / {row['p95_seconds']:.3f} | "
            f"{row['api_calls']} | {usd_text} |"
        )
    (output_dir / "table.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    if figure:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        cfgs = list(report["configurations"].keys())
        seeds = [str(s) for _, s in PROFILES["holdout"]]
        width = 0.35
        fig, ax = plt.subplots(figsize=(9.5, 4.4), layout="constrained")
        x = range(len(cfgs))
        for idx, seed in enumerate(seeds):
            offset = width * (idx - 0.5)
            vals = [100 * report["configurations"][c]["by_seed"][seed]["success_rate"] for c in cfgs]
            bars = ax.bar([i + offset for i in x], vals, width=width, label=f"W5_COMBINED s{seed}")
            ax.bar_label(bars, fmt="%.1f", padding=2, fontsize=8)
        ax.set(title="W11 · Task success trên tập Holdout (W5_COMBINED s29 & s47)", ylabel="Tác vụ đạt (%)", ylim=(0, 118))
        ax.set_xticks(list(x), cfgs)
        ax.legend(frameon=False)
        ax.spines[["top", "right"]].set_visible(False)
        ax.yaxis.grid(alpha=0.18)
        fig.savefig(output_dir / "holdout-success.png", dpi=160)
        plt.close(fig)


def analyze_w12(run_dirs):
    """Validate and aggregate W12 stability runs (3 repeats, frozen vs candidate)."""
    reference = None
    groups = {}
    packaged = []
    for path in run_dirs:
        identity, rows, _ = _validate_run(path, "stability", list(STABILITY_TASKS), 3, ("frozen", "candidate"))
        if reference is not None and reference != identity:
            raise ValueError(f"{path}: provenance differs across stability runs")
        reference = identity
        is_live = any(row["configuration"] == "a2" for row in rows)
        packaged.append((path, rows, is_live))
        for cfg in dict.fromkeys(row["configuration"] for row in rows):
            for policy in ("frozen", "candidate"):
                key = f"{cfg}/{policy}"
                if key in groups:
                    raise ValueError(f"{path}: duplicate group {key}")
                groups[key] = [row for row in rows if row["configuration"] == cfg and row["policy"] == policy]

    summaries = {}
    for key in sorted(groups):
        group = groups[key]
        overall = aggregate(group)
        by_repeat = {
            str(rep): aggregate([row for row in group if row["repeat"] == rep])
            for rep in (1, 2, 3)
        }
        repeat_stats = {}
        for metric in ("success_rate", "recovery_rate", "wrong_recovery_rate", "median_seconds", "p95_seconds", "retry", "api_calls", "estimated_usd_with_reported_usage"):
            vals = [by_repeat[str(rep)][metric] for rep in (1, 2, 3) if by_repeat[str(rep)][metric] is not None]
            repeat_stats[metric] = {
                "mean": round(statistics.mean(vals), 6) if vals else None,
                "stdev": round(statistics.stdev(vals), 6) if len(vals) >= 2 else 0.0,
            }
        summaries[key] = {
            **overall,
            "by_mutation": {
                mode: aggregate([row for row in group if row["mutation"] == mode])
                for mode, _ in PROFILES["stability"]
            },
            "by_repeat": by_repeat,
            "repeat_stats_sample": repeat_stats,
        }

    comparisons = {}
    for cfg in dict.fromkeys(k.split("/")[0] for k in summaries):
        f_key, c_key = f"{cfg}/frozen", f"{cfg}/candidate"
        if f_key in groups and c_key in groups:
            f_map = {(r["task_id"], r["mutation"], r["seed"], r["repeat"]): r["success"] for r in groups[f_key]}
            gains = [(r["task_id"], r["mutation"], r["seed"], r["repeat"]) for r in groups[c_key] if r["success"] and not f_map[(r["task_id"], r["mutation"], r["seed"], r["repeat"])]]
            losses = [(r["task_id"], r["mutation"], r["seed"], r["repeat"]) for r in groups[c_key] if not r["success"] and f_map[(r["task_id"], r["mutation"], r["seed"], r["repeat"])]]
            comparisons[cfg] = {
                "gains": gains,
                "losses": losses,
                "ties": len(f_map) - len(gains) - len(losses),
                "delta_percentage_points": 100 * (len(gains) - len(losses)) / len(f_map),
            }

    report = {
        "scope": "W12 stability & policy comparison (3 repeats, frozen vs candidate)",
        "provenance": reference,
        "configurations": summaries,
        "candidate_vs_frozen": comparisons,
    }
    return report, packaged


def write_w12_outputs(output_dir, report, packaged, figure=False):
    output_dir.mkdir(parents=True, exist_ok=False)
    samples = {}
    for run_dir, rows, is_live in packaged:
        folder_name = "stability-live" if is_live else "stability-local"
        samples[folder_name] = _package_run_subset(run_dir, output_dir / folder_name, rows, is_live)
    report["sample_traces"] = samples
    write_json(output_dir / "stability.json", report)

    lines = [
        "| Cấu hình / Policy | Task đạt | Success (mean ± std %) | Phục hồi đúng / cơ hội | Retry | Median / P95 (s) | Gọi API | Chi phí (USD) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, row in report["configurations"].items():
        stats = row["repeat_stats_sample"]["success_rate"]
        mean_pct = 100 * stats["mean"]
        std_pct = 100 * stats["stdev"]
        usd = row["estimated_usd_with_reported_usage"]
        usd_text = f"{usd:.7f}" if usd is not None else "n/a"
        lines.append(
            f"| {key} | {row['success']}/{row['runs']} | {mean_pct:.1f}% ± {std_pct:.1f}% | "
            f"{row['recovered']}/{row['recovery_opportunities']} | {row['retry']} | "
            f"{row['median_seconds']:.3f} / {row['p95_seconds']:.3f} | {row['api_calls']} | {usd_text} |"
        )
    (output_dir / "table.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    if figure:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        keys = list(report["configurations"].keys())
        means = [100 * report["configurations"][k]["repeat_stats_sample"]["success_rate"]["mean"] for k in keys]
        stds = [100 * report["configurations"][k]["repeat_stats_sample"]["success_rate"]["stdev"] for k in keys]
        med_means = [report["configurations"][k]["repeat_stats_sample"]["median_seconds"]["mean"] for k in keys]
        med_stds = [report["configurations"][k]["repeat_stats_sample"]["median_seconds"]["stdev"] for k in keys]

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.3), layout="constrained")
        x = range(len(keys))
        b1 = ax1.bar(list(x), means, yerr=stds, capsize=4)
        ax1.bar_label(b1, fmt="%.1f", padding=4, fontsize=8)
        ax1.set(title="W12 · Độ ổn định Task success (3 repeats)", ylabel="Tác vụ đạt (%)", ylim=(0, 118))
        ax1.set_xticks(list(x), keys, rotation=15, ha="right")
        ax1.spines[["top", "right"]].set_visible(False)
        ax1.yaxis.grid(alpha=0.18)

        b2 = ax2.bar(list(x), med_means, yerr=med_stds, capsize=4)
        ax2.bar_label(b2, fmt="%.2f", padding=4, fontsize=8)
        ax2.set(title="W12 · Độ trễ trung vị (3 repeats)", ylabel="Giây", ylim=(0, max(med_means or [1]) * 1.3))
        ax2.set_xticks(list(x), keys, rotation=15, ha="right")
        ax2.spines[["top", "right"]].set_visible(False)
        ax2.yaxis.grid(alpha=0.18)
        fig.savefig(output_dir / "stability.png", dpi=160)
        plt.close(fig)


def load_tasks_safe():
    from w9.run import load_tasks

    return load_tasks()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p10 = sub.add_parser("w10", help="Analyze latency, token cost, and failure modes from W9 dev runs")
    p10.add_argument("--local", type=Path, required=True)
    p10.add_argument("--live", type=Path, required=True)
    p10.add_argument("--output", type=Path, required=True)
    p10.add_argument("--figure", action="store_true")

    p11 = sub.add_parser("w11", help="Validate and package W11 holdout runs")
    p11.add_argument("--runs", nargs="+", type=Path, required=True)
    p11.add_argument("--output", type=Path, required=True)
    p11.add_argument("--figure", action="store_true")

    p12 = sub.add_parser("w12", help="Validate and package W12 stability runs")
    p12.add_argument("--runs", nargs="+", type=Path, required=True)
    p12.add_argument("--output", type=Path, required=True)
    p12.add_argument("--figure", action="store_true")

    args = parser.parse_args()
    if args.command == "w10":
        report = analyze_w10(args.local, args.live)
        write_w10_outputs(args.output, report, figure=args.figure)
    elif args.command == "w11":
        report, packaged = analyze_w11(args.runs)
        write_w11_outputs(args.output, report, packaged, figure=args.figure)
    elif args.command == "w12":
        report, packaged = analyze_w12(args.runs)
        write_w12_outputs(args.output, report, packaged, figure=args.figure)


if __name__ == "__main__":
    main()
