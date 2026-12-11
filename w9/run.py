"""Run a reproducible MiniBiz locator benchmark and retain per-case evidence."""

import argparse
import csv
import math
import statistics
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

from dom_snapshot.run import isolated_app
from llm.client import Config, StructuredClient
from w6.freeze import ROOT, digest, write_json
from w8.harness import run_case
from w8.run import TASK_FILE, load_tasks
from w9.locator import POLICIES, calibration, producer


CONFIGS = ("b0-css", "b0-xpath", "b1", "a1", "a2")
STABILITY_TASKS = ("T003", "T004", "T006", "T007", "T010", "T023", "T035", "T037")
PROFILES = {
    "dev": (("M0", 0), ("W5_ID", 17), ("W5_TEXT", 17), ("W5_STRUCTURE", 17), ("W5_COMBINED", 18)),
    "holdout": (("W5_COMBINED", 29), ("W5_COMBINED", 47)),
    "stability": (("W5_ID", 18), ("W5_COMBINED", 17)),
}
RATE_CARD = "https://developers.openai.com/api/docs/models/gpt-4.1-mini"


def usage(calls):
    # Standard GPT-4.1 mini prices, USD per million tokens, checked 25/11/2026.
    totals = {"input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "estimated_usd": 0.0}
    missing = 0
    for call in calls:
        data = call["usage"]
        if not data:
            missing += 1
            continue
        inp, out = data["input_tokens"], data["output_tokens"]
        cached = (data.get("input_tokens_details") or {}).get("cached_tokens", 0)
        totals["input_tokens"] += inp
        totals["cached_tokens"] += cached
        totals["output_tokens"] += out
        if totals["estimated_usd"] is None:
            continue
        if str(call["returned_model"] or "").startswith("gpt-4.1-mini"):
            totals["estimated_usd"] += ((inp - cached) * 0.40 + cached * 0.10 + out * 1.60) / 1_000_000
        else:
            totals["estimated_usd"] = None
    if totals["estimated_usd"] is not None:
        totals["estimated_usd"] = round(totals["estimated_usd"], 9)
    return {**totals, "api_calls": len(calls), "api_errors": sum(c["status"] != "completed" for c in calls),
            "calls_missing_usage": missing}


def result_row(trace, task, observations, calls, policy, repeat):
    recovery = [x for x in observations if x["recovery_needed"]]
    last = observations[-1] if observations else {}
    api_error = next((call.get("error_code") for call in calls if call.get("error_code")), "")
    return {"configuration": trace["agent"], "policy": policy, "repeat": repeat,
            "task_id": task["id"], "module": task["module"], "mutation": trace["case"]["mutation"],
            "seed": trace["case"]["mutation_seed"], "success": trace["success"],
            "seconds": trace["seconds"], "steps": sum(x["success"] for x in trace["steps"]),
            "retry": sum(x["retry"] for x in observations), "recovery_opportunities": len(recovery),
            "recovered": sum(x["selected_correctly"] is True and x["completed"] for x in recovery),
            "wrong_recovery": sum(x["selected_correctly"] is False for x in recovery),
            "wrong_selection": sum(x["selected_correctly"] is False for x in observations),
            "guard_rejections": sum(x.get("destination_rejected", False) or any(
                x.get(key, {}).get("likely_wrong", False) for key in ("semantic_guard", "llm_guard")) for x in observations),
            "failure": "" if trace["success"] else (last.get("failure") or (
                "execution_error" if trace.get("error") else "final_oracle_failed")),
            "error": trace.get("error", ""), "api_error": api_error, **usage(calls)}


def aggregate(rows):
    if not rows:
        return {}
    durations = sorted(x["seconds"] for x in rows)
    counts = {key: sum(x[key] for x in rows) for key in ("success", "recovery_opportunities", "recovered", "wrong_recovery",
                                                               "wrong_selection", "guard_rejections", "retry", "api_calls",
                                                               "api_errors", "calls_missing_usage", "input_tokens", "output_tokens", "cached_tokens")}
    opportunities = counts["recovery_opportunities"]
    costs = [x["estimated_usd"] for x in rows]
    return {"runs": len(rows), **counts, "success_rate": counts["success"] / len(rows),
            "recovery_rate": counts["recovered"] / opportunities if opportunities else None,
            "wrong_recovery_rate": counts["wrong_recovery"] / opportunities if opportunities else None,
            "median_seconds": statistics.median(durations), "p95_seconds": durations[math.ceil(0.95 * len(rows)) - 1],
            "mean_steps": statistics.mean(x["steps"] for x in rows),
            "estimated_usd_with_reported_usage": round(sum(costs), 9) if all(cost is not None for cost in costs) else None,
            "failure_modes": dict(Counter(x["failure"] for x in rows if x["failure"]))}


def write_results(output, rows, expected):
    if rows:
        with (output / "results.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    groups = sorted({(r["configuration"], r["policy"]) for r in rows})
    summaries = {}
    for configuration, policy in groups:
        group = [x for x in rows if (x["configuration"], x["policy"]) == (configuration, policy)]
        summaries[f"{configuration}/{policy}"] = {**aggregate(group), "by_mutation": {
            variant: aggregate([x for x in group if x["mutation"] == variant]) for variant in sorted({x["mutation"] for x in group})},
            "by_repeat": {str(rep): aggregate([x for x in group if x["repeat"] == rep]) for rep in sorted({x["repeat"] for x in group})}}
    write_json(output / "summary.json", {"expected": expected, "completed": len(rows), "complete": len(rows) == expected,
                                         "configurations": summaries})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--configs", nargs="+", choices=CONFIGS, default=list(CONFIGS))
    parser.add_argument("--tasks", nargs="+")
    parser.add_argument("--smoke", action="store_true", help="Use first development mutation and four representative tasks")
    parser.add_argument("--max-requests", type=int, default=200, help="Total live requests across the run")
    args = parser.parse_args()
    tasks = load_tasks()
    ids = args.tasks or (list(STABILITY_TASKS) if args.profile == "stability" else list(tasks))
    modes = PROFILES[args.profile]
    if args.smoke:
        if args.profile != "dev":
            parser.error("--smoke is limited to development")
        modes, ids = modes[1:2], args.tasks or ["T003", "T004", "T007", "T010"]
    if len(set(ids)) != len(ids) or set(ids) - tasks.keys():
        parser.error("Unknown or repeated task ID")
    if len(set(args.configs)) != len(args.configs) or args.max_requests < 1:
        parser.error("Provide unique configurations and a positive API budget")
    policies, repeats = (("frozen", "candidate"), 3) if args.profile == "stability" else (("frozen",), 1)
    expected = len(args.configs) * len(modes) * len(ids) * len(policies) * repeats
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    paths = [
        ROOT / "w9/locator.py",
        ROOT / "w9/run.py",
        ROOT / "w8/harness.py",
        ROOT / "w8/fixtures.py",
        ROOT / "w8/agent.py",
        ROOT / "w7/target_check.py",
        ROOT / "llm/fallback.py",
        TASK_FILE,
    ]
    git_dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
    metadata = {"profile": args.profile, "tasks": ids, "mutation_seeds": modes, "configs": args.configs,
                "policies": {name: POLICIES[name] for name in policies}, "repeats": repeats, "rate_card": RATE_CARD,
                "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                "git_dirty": git_dirty,
                "source_sha256_lf": {p.relative_to(ROOT).as_posix(): digest(p) for p in paths},
                "started_utc": datetime.now(timezone.utc).isoformat()}
    rows, reference, client = [], {}, None
    try:
        if "a2" in args.configs:
            config = Config.from_env(timeout_seconds=20, max_requests=args.max_requests,
                                     max_reserved_output_tokens=args.max_requests * 512)
            client = StructuredClient(config, audit_path=output / "llm-calls.jsonl")
            metadata["llm"] = client.metadata()
        with isolated_app(output) as base, sync_playwright() as pw, pw.chromium.launch() as browser:
            metadata["browser_version"] = browser.version
            write_json(output / "metadata.json", metadata)
            for task_id in ids:
                reference[task_id] = {}
                trace = run_case(browser, base, tasks[task_id], output / "reference", calibration(reference[task_id]), agent="reference")
                if not trace["success"]:
                    raise ValueError(f"Reference calibration failed for {task_id}: {trace.get('error')}")
            for repeat in range(1, repeats + 1):
                for mutation, seed in modes:
                    for policy in policies:
                        for configuration in args.configs:
                            group = output / "cases" / f"{mutation}-{seed}" / f"{policy}-{repeat}" / configuration
                            for task_id in ids:
                                task = tasks[task_id]
                                observations = []
                                live = client if configuration == "a2" else None
                                before = len(live.calls) if live else 0
                                trace = run_case(browser, base, task, group,
                                                 producer(configuration, reference[task_id], POLICIES[policy], live, observations),
                                                 agent=configuration, mutation=mutation, mutation_seed=seed)
                                calls = live.calls[before:] if live else []
                                row = result_row(trace, task, observations, calls, policy, repeat)
                                row["trace"] = (group / "traces" / f"{task_id}.json").relative_to(output).as_posix()
                                write_json(group / "observations" / f"{task_id}.json", observations)
                                rows.append(row)
                            print(f"{mutation} s{seed} {policy} r{repeat} {configuration}: {len(rows)}/{expected}", flush=True)
                            write_results(output, rows, expected)
    finally:
        if client:
            client.close()
        metadata["finished_utc"] = datetime.now(timezone.utc).isoformat()
        write_json(output / "metadata.json", metadata)
        write_results(output, rows, expected)
    return int(len(rows) != expected or any(r["failure"] in {"request_budget_exceeded", "output_reservation_budget_exceeded"} for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
