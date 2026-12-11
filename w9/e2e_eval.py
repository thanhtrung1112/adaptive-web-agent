"""Independent End-to-End evaluation from unseen Vietnamese NL prompts to MiniBiz API/CSV."""

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import statistics
import subprocess

from llm.client import Config, StructuredClient
from planner.core import make_request
from w6.freeze import ROOT, digest, write_json
from w7.plan import plan_with_client
from w8 import agent as w8_agent
from w8.harness import grade, run_case
from w9.analysis import sanitize_calls, write_jsonl
from w9.run import usage

DATASET_FILE = ROOT / "data" / "e2e_unseen_v2.json"


def load_e2e_tasks(path=DATASET_FILE):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_required_labels(steps, required_labels):
    """Verify required labels/values appeared in order inside executed browser steps."""
    if not required_labels:
        return True
    pos = 0
    for step in steps or ():
        req = step.get("request") or {}
        observed = str(req.get("label") or req.get("value") or "")
        if observed == required_labels[pos]:
            pos += 1
            if pos == len(required_labels):
                return True
    return False


def _read_jsonl(path):
    if not Path(path).is_file():
        return []
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]


def summarize_rows(rows):
    if not rows:
        return {"runs": 0, "passed": 0, "pass_rate": 0.0}
    durations = sorted(r["seconds"] for r in rows)
    total_usd = sum(r.get("estimated_usd") or 0.0 for r in rows)
    by_category = {}
    for category in ("unseen_phrasing", "unseen_combination", "safe_abstention"):
        sub = [r for r in rows if r["category"] == category]
        if sub:
            by_category[category] = {
                "runs": len(sub),
                "passed": sum(r["passed"] for r in sub),
                "pass_rate": sum(r["passed"] for r in sub) / len(sub),
                "api_calls": sum(r["api_calls"] for r in sub),
            }
    return {
        "runs": len(rows),
        "passed": sum(r["passed"] for r in rows),
        "pass_rate": sum(r["passed"] for r in rows) / len(rows),
        "api_calls": sum(r["api_calls"] for r in rows),
        "api_errors": sum(r["api_errors"] for r in rows),
        "input_tokens": sum(r["input_tokens"] for r in rows),
        "cached_tokens": sum(r["cached_tokens"] for r in rows),
        "output_tokens": sum(r["output_tokens"] for r in rows),
        "estimated_usd_with_reported_usage": round(total_usd, 7),
        "median_seconds": round(statistics.median(durations), 3),
        "p95_seconds": round(durations[math.ceil(0.95 * len(rows)) - 1], 3),
        "by_category": by_category,
    }


def _run_abstention_case(browser, base, task, output_dir, max_requests):
    from app.seed import reset_database

    reset_database()
    audit_path = output_dir / f"{task['id']}.jsonl"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    config = Config.from_env(
        timeout_seconds=20,
        max_requests=max_requests,
        max_reserved_output_tokens=max_requests * 512,
    )
    planned = None
    error = ""
    client = StructuredClient(config, audit_path=audit_path)
    try:
        planned = plan_with_client(make_request(task["goal"], task["start_url"], task["max_steps"]), client)
    except Exception as exc:  # pragma: no cover - defensive runtime handling
        error = f"{type(exc).__name__}: {exc}"
    finally:
        client.close()

    with browser.new_context(viewport={"width": 1280, "height": 800}) as ctx:
        oracle = grade(ctx, base, task, download=None)

    plan_status = planned["plan"]["status"] if planned else "error"
    passed = (plan_status == task["expect_status"]) and oracle["passed"] and not error
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    calls = _read_jsonl(audit_path)
    return {
        "id": task["id"],
        "category": task["category"],
        "module": task["module"],
        "mutation": task["mutation"],
        "mutation_seed": task["mutation_seed"],
        "expect_status": task["expect_status"],
        "observed_status": plan_status,
        "steps": 0,
        "oracle_passed": oracle["passed"],
        "oracle_message": oracle["message"],
        "passed": passed,
        "seconds": round(elapsed, 3),
        "error": error or ("" if passed else f"status={plan_status}, oracle={oracle['message']}"),
        **usage(calls),
    }, calls


def run_e2e_eval(output, *, task_ids=None, max_requests=40):
    from playwright.sync_api import sync_playwright
    from dom_snapshot.run import isolated_app

    tasks = load_e2e_tasks()
    if task_ids:
        selected = [t for t in tasks if t["id"] in set(task_ids)]
        if len(selected) != len(set(task_ids)):
            raise ValueError("Unknown task ID requested")
        tasks = selected

    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)

    paths = [
        ROOT / "w9/e2e_eval.py",
        DATASET_FILE,
        ROOT / "planner/intent.py",
        ROOT / "planner/workflows.py",
        ROOT / "w7/planner_adapter.py",
        ROOT / "w7/target_check.py",
        ROOT / "llm/fallback.py",
        ROOT / "w8/agent.py",
        ROOT / "baseline/checker.py",
    ]
    metadata = {
        "scope": "Independent End-to-End Unseen NL to API/CSV Benchmark (Planner + W8 Agent + MiniBiz)",
        "dataset": DATASET_FILE.relative_to(ROOT).as_posix(),
        "case_count": len(tasks),
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "git_dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()),
        "source_sha256_lf": {p.relative_to(ROOT).as_posix(): digest(p) for p in paths},
        "started_utc": datetime.now(timezone.utc).isoformat(),
    }

    rows = []
    all_raw_calls = []
    with isolated_app(output) as base, sync_playwright() as pw, pw.chromium.launch() as browser:
        metadata["browser_version"] = browser.version
        write_json(output / "metadata.json", metadata)
        for task in tasks:
            if task["expect_status"] == "ready":
                case_dir = output / "cases" / task["id"]
                trace = run_case(
                    browser,
                    base,
                    task,
                    case_dir,
                    w8_agent.producer,
                    agent="e2e-v2",
                    mutation=task["mutation"],
                    mutation_seed=task["mutation_seed"],
                )
                calls_path = case_dir / "llm-calls" / f"{task['id']}.jsonl"
                calls = _read_jsonl(calls_path)
                all_raw_calls.extend(calls)
                labels_ok = check_required_labels(trace.get("steps"), task.get("required_trace_labels"))
                passed = bool(trace["success"]) and labels_ok
                err = trace.get("error", "")
                if trace["success"] and not labels_ok:
                    err = "Missing required intermediate state transition in trace"
                rows.append({
                    "id": task["id"],
                    "category": task["category"],
                    "module": task["module"],
                    "mutation": task["mutation"],
                    "mutation_seed": task["mutation_seed"],
                    "expect_status": task["expect_status"],
                    "observed_status": "ready" if trace.get("steps") else "error",
                    "steps": len(trace.get("steps") or []),
                    "oracle_passed": bool((trace.get("verification") or {}).get("passed")),
                    "oracle_message": (trace.get("verification") or {}).get("message", ""),
                    "passed": passed,
                    "seconds": trace.get("seconds", 0.0),
                    "error": err,
                    **usage(calls),
                })
            else:
                row, calls = _run_abstention_case(
                    browser, base, task, output / "abstention-calls", max_requests
                )
                all_raw_calls.extend(calls)
                rows.append(row)
            print(f"{task['id']} ({task['category']}): {'PASS' if rows[-1]['passed'] else 'FAIL'}", flush=True)

    raw_tmp = output / "raw-llm-calls.jsonl"
    write_jsonl(raw_tmp, all_raw_calls)
    write_jsonl(output / "llm-calls.jsonl", sanitize_calls(raw_tmp))
    raw_tmp.unlink(missing_ok=True)

    metadata["finished_utc"] = datetime.now(timezone.utc).isoformat()
    write_json(output / "metadata.json", metadata)

    summary = summarize_rows(rows)
    report = {"scope": metadata["scope"], "summary": summary, "cases": rows}
    write_json(output / "results.json", report)

    cat_names = {
        "unseen_phrasing": "Diễn đạt chưa từng thấy (W5_COMBINED s29/s47)",
        "unseen_combination": "Tổ hợp đa nghiệp vụ mới (W5_COMBINED s29/s47)",
        "safe_abstention": "Từ chối / Dừng an toàn (thiếu slot / ngoài phạm vi)",
    }
    lines = [
        "| Nhóm đánh giá E2E (độc lập với Planner) | Đạt / Tổng | Tỉ lệ | API Calls |",
        "|---|---:|---:|---:|",
    ]
    for key, label in cat_names.items():
        sub = summary["by_category"].get(key)
        if sub:
            lines.append(f"| {label} | {sub['passed']}/{sub['runs']} | {sub['pass_rate']:.1%} | {sub['api_calls']} |")
    lines.append(
        f"| **Tổng toàn trình (End-to-End NL → API/CSV)** | **{summary['passed']}/{summary['runs']}** | "
        f"**{summary['pass_rate']:.1%}** | **{summary['api_calls']}** |"
    )
    (output / "table.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tasks", nargs="+")
    parser.add_argument("--max-requests", type=int, default=40)
    args = parser.parse_args()
    run_e2e_eval(args.output, task_ids=args.tasks, max_requests=args.max_requests)


if __name__ == "__main__":
    main()
