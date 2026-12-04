"""Build the W9 ablation report from complete, compatible development runs."""

import argparse
import csv
import json
from itertools import product
from pathlib import Path

from w6.freeze import write_json
from w9.run import CONFIGS, PROFILES, aggregate, load_tasks, usage


IDENTITY = ("git_commit", "source_sha256_lf", "tasks", "mutation_seeds", "policies", "repeats", "browser_version")
API_COUNTS = ("api_calls", "api_errors", "calls_missing_usage", "input_tokens", "cached_tokens", "output_tokens")
COUNTS = ("seed", "repeat", "steps", "retry", "recovery_opportunities", "recovered", "wrong_recovery",
          "wrong_selection", "guard_rejections", *API_COUNTS)
RUN_ERRORS = {"request_budget_exceeded", "output_reservation_budget_exceeded", "input_budget_exceeded",
              "step_request_budget_exceeded", "AuthenticationError", "PermissionDeniedError", "RateLimitError",
              "APIConnectionError", "APITimeoutError", "InternalServerError", "BadRequestError", "NotFoundError",
              "provider_error"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return [{**row, **{key: int(row[key]) for key in COUNTS}, "seconds": float(row["seconds"]),
                 "success": {"True": True, "False": False}[row["success"]],
                 "estimated_usd": float(row["estimated_usd"]) if row["estimated_usd"] else None}
                for row in csv.DictReader(stream)]


def case_key(row):
    return row["task_id"], row["mutation"], row["seed"]


def read_run(path):
    metadata = read_json(path / "metadata.json")
    summary = read_json(path / "summary.json")
    modes = tuple(map(tuple, metadata["mutation_seeds"]))
    configs, tasks = metadata["configs"], metadata["tasks"]
    if (metadata["profile"] != "dev" or modes != PROFILES["dev"] or tasks != list(load_tasks())
            or metadata["repeats"] != 1 or set(metadata["policies"]) != {"frozen"}
            or not configs or set(configs) - set(CONFIGS) or len(configs) != len(set(configs))):
        raise ValueError(f"{path}: expected the full W9 development matrix with the frozen policy")
    if not (metadata.get("finished_utc") and metadata.get("git_commit") and metadata.get("source_sha256_lf")):
        raise ValueError(f"{path}: run completion or source provenance is missing")

    expected = {(configuration, task, *mode) for configuration, task, mode in product(configs, tasks, modes)}
    if not summary["complete"] or summary["completed"] != len(expected) or summary["expected"] != len(expected):
        raise ValueError(f"{path}: incomplete W9 development run")
    rows = read_rows(path / "results.csv")
    actual = {(row["configuration"], *case_key(row)) for row in rows}
    if len(rows) != len(expected) or actual != expected or any(
        row["policy"] != "frozen" or row["repeat"] != 1 for row in rows
    ):
        raise ValueError(f"{path}: duplicate or missing cases, or an unexpected policy/repeat")

    for configuration in configs:
        group = [row for row in rows if row["configuration"] == configuration]
        recorded = summary["configurations"][f"{configuration}/frozen"]
        if any(recorded.get(key) != value for key, value in aggregate(group).items()):
            raise ValueError(f"{path}: summary disagrees with results.csv for {configuration}")

    audit_path = path / "llm-calls.jsonl"
    calls = []
    if "a2" in configs:
        calls = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line]
    logged = usage(calls)
    for key in API_COUNTS:
        if (sum(row[key] for row in rows if row["configuration"] == "a2") != logged[key]
                or any(row[key] for row in rows if row["configuration"] != "a2")):
            raise ValueError(f"{path}: results.csv disagrees with the provider audit for {key}")
    return {key: metadata[key] for key in IDENTITY}, rows


def ablation(paths):
    reference = None
    groups = {}
    for path in paths:
        identity, rows = read_run(path)
        if reference is not None and reference != identity:
            raise ValueError(f"{path}: commit, source hash, task matrix, browser or policy differs")
        reference = identity
        for configuration in dict.fromkeys(row["configuration"] for row in rows):
            if configuration in groups:
                raise ValueError(f"{path}: duplicate configuration {configuration}")
            groups[configuration] = [row for row in rows if row["configuration"] == configuration]

    measured = {configuration: {**aggregate(groups[configuration]), "by_mutation": {
        mode: aggregate([row for row in groups[configuration] if row["mutation"] == mode])
        for mode, _ in PROFILES["dev"]}} for configuration in CONFIGS if configuration in groups}
    a2_errors = [row for row in groups.get("a2", []) if row["failure"] in RUN_ERRORS or row["api_error"] in RUN_ERRORS]
    paired = None
    if {"a1", "a2"} <= groups.keys() and not a2_errors:
        baseline = {case_key(row): row["success"] for row in groups["a1"]}
        gains = [case_key(row) for row in groups["a2"] if row["success"] and not baseline[case_key(row)]]
        losses = [case_key(row) for row in groups["a2"] if not row["success"] and baseline[case_key(row)]]
        paired = {"gains": gains, "losses": losses, "ties": len(baseline) - len(gains) - len(losses),
                  "delta_percentage_points": 100 * (len(gains) - len(losses)) / len(baseline)}
    return {"scope": "W9 development ablation", "provenance": reference, "configurations": measured,
            "missing_configurations": [name for name in CONFIGS if name not in groups],
            "a2_infrastructure_errors": len(a2_errors) if "a2" in groups else None, "a2_vs_a1": paired}


def write_table(output, report):
    lines = ["| Cấu hình | Task đạt | Task success | Phục hồi đúng / cơ hội | Chọn nhầm | Median / P95 (s) | Gọi API |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for name, row in report["configurations"].items():
        lines.append(f"| {name} | {row['success']}/{row['runs']} | {row['success_rate']:.1%} | "
                     f"{row['recovered']}/{row['recovery_opportunities']} | {row['wrong_selection']} | "
                     f"{row['median_seconds']:.3f} / {row['p95_seconds']:.3f} | {row['api_calls']} |")
    output.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def write_figure(output, report):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    measured = report["configurations"]
    modes = [mode for mode, _ in PROFILES["dev"]]
    width = 0.78 / len(measured)
    figure, axes = plt.subplots(figsize=(10, 4.6), layout="constrained")
    for index, (name, row) in enumerate(measured.items()):
        offset = width * (index - (len(measured) - 1) / 2)
        bars = axes.bar([x + offset for x in range(len(modes))],
                        [100 * row["by_mutation"][mode]["success_rate"] for mode in modes], width=width, label=name)
        axes.bar_label(bars, fmt="%g", padding=2, fontsize=8)
    axes.set(title="W9 · Task success theo biến đổi DOM", ylabel="Tác vụ đạt (%)", ylim=(0, 121))
    axes.set_xticks(range(len(modes)), modes)
    axes.set_yticks([0, 25, 50, 75, 100])
    axes.legend(loc="upper center", ncols=len(measured), frameon=False)
    axes.spines[["top", "right"]].set_visible(False)
    axes.set_axisbelow(True)
    axes.yaxis.grid(alpha=0.18)
    figure.savefig(output, dpi=160)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--figure", action="store_true", help="Write a PNG chart (requires Matplotlib)")
    args = parser.parse_args()
    report = ablation(args.runs)
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "ablation.json", report)
    write_table(args.output / "table.md", report)
    if args.figure:
        write_figure(args.output / "task-success.png", report)


if __name__ == "__main__":
    main()
