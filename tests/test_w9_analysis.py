import json
import pytest

from w6.freeze import write_json
from w9 import analysis, locator, report
from w9.run import PROFILES, STABILITY_TASKS, result_row, write_results


def _make_dev_run(root, name, commit="same"):
    folder = root / name
    folder.mkdir()
    task = {"id": "T003", "module": "crm"}
    write_json(folder / "metadata.json", {
        "profile": "dev",
        "configs": [name],
        "tasks": [task["id"]],
        "mutation_seeds": PROFILES["dev"],
        "repeats": 1,
        "policies": {"frozen": locator.POLICIES["frozen"]},
        "browser_version": "test-browser",
        "finished_utc": "2026-12-04T08:00:00Z",
        "git_commit": commit,
        "source_sha256_lf": {"w9/run.py": "sha"},
    })
    calls = []
    if name == "a2":
        calls = [{
            "index": 0,
            "prompt_sha256": "p0",
            "requested_model": "gpt-4.1-mini",
            "returned_model": "gpt-4.1-mini-2025-04-14",
            "schema_name": "w7_fallback_decision",
            "schema_sha256": "s0",
            "seconds": 2.0,
            "status": "completed",
            "usage": {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 50},
            "request_id": "req_secret",
        }]
        analysis.write_jsonl(folder / "llm-calls.jsonl", calls)
    rows = []
    for idx, (mode, seed) in enumerate(PROFILES["dev"]):
        is_fail = mode == "W5_COMBINED"
        obs = [{
            "step": 5,
            "recovery_needed": True,
            "selected_correctly": False if is_fail else True,
            "completed": not is_fail,
            "retry": 0,
            "semantic": {"score": 0.69, "margin": 0.16},
            "semantic_guard": {"likely_wrong": is_fail, "score": 0.0 if is_fail else 1.0, "reason": "context_mismatch" if is_fail else "context_supported"},
            "fallback": {"decision": "abstain"} if (name == "a2" and is_fail) else None,
            **({"failure": "guard_rejected"} if is_fail else {}),
        }]
        trace_rel = f"cases/{mode}-{seed}/frozen-1/{name}/traces/T003.json"
        obs_path = folder / f"cases/{mode}-{seed}/frozen-1/{name}/observations/T003.json"
        trace_path = folder / trace_rel
        obs_path.parent.mkdir(parents=True, exist_ok=True)
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(obs_path, obs)
        write_json(trace_path, {"ok": not is_fail})
        row = result_row(
            {"agent": name, "case": {"mutation": mode, "mutation_seed": seed}, "success": not is_fail,
             "seconds": 1.0 + 0.1 * idx, "steps": [{"success": True}] * 5},
            task, obs, calls if (name == "a2" and is_fail) else [], "frozen", 1,
        )
        row["trace"] = trace_rel
        rows.append(row)
    write_results(folder, rows, len(PROFILES["dev"]))
    return folder


def test_w10_analysis_aggregates_latency_cost_and_failure_diagnostics(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "load_tasks", lambda: {"T003": {"id": "T003", "module": "crm"}})
    local_dir = _make_dev_run(tmp_path, "a1")
    live_dir = _make_dev_run(tmp_path, "a2")

    res = analysis.analyze_w10(local_dir, live_dir)
    assert res["configurations"]["a2"]["api_calls"] == 1
    assert res["configurations"]["a2"]["estimated_usd_with_reported_usage"] == pytest.approx(0.00048)
    assert res["configurations"]["a1"]["failure_modes_by_mutation"] == {"W5_COMBINED": {"guard_rejected": 1}}
    assert res["live_api_latency"] == {"calls": 1, "min_seconds": 2.0, "median_seconds": 2.0, "max_seconds": 2.0}
    assert len(res["detailed_failing_cases"]) == 2
    assert res["detailed_failing_cases"][1]["diagnostic"]["fallback"]["decision"] == "abstain"

    out_dir = tmp_path / "w10-out"
    analysis.write_w10_outputs(out_dir, res, figure=False)
    assert (out_dir / "w10-analysis.json").exists()
    assert (out_dir / "table.md").exists()
    assert "context_mismatch" in (out_dir / "failure-modes.md").read_text(encoding="utf-8")


def _make_holdout_run(root, name, commit="same", complete=True):
    folder = root / name
    folder.mkdir()
    task = {"id": "T003", "module": "crm"}
    write_json(folder / "metadata.json", {
        "profile": "holdout",
        "configs": [name],
        "tasks": [task["id"]],
        "mutation_seeds": PROFILES["holdout"],
        "repeats": 1,
        "policies": {"frozen": locator.POLICIES["frozen"]},
        "browser_version": "test-browser",
        "finished_utc": "2026-12-04T08:00:00Z",
        "git_commit": commit,
        "source_sha256_lf": {"w9/run.py": "sha"},
    })
    calls = []
    if name == "a2":
        calls = [{
            "index": 0,
            "prompt_sha256": "p0",
            "requested_model": "gpt-4.1-mini",
            "returned_model": "gpt-4.1-mini-2025-04-14",
            "schema_name": "w7_fallback_decision",
            "schema_sha256": "s0",
            "seconds": 1.5,
            "status": "completed",
            "usage": {"input_tokens": 500, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 25},
            "request_id": "req_123",
            "response_id": "resp_456",
        }]
        analysis.write_jsonl(folder / "llm-calls.jsonl", calls)

    rows = []
    for idx, (mode, seed) in enumerate(PROFILES["holdout"]):
        success = name == "a2" or seed == 29
        trace_rel = f"cases/{mode}-{seed}/frozen-1/{name}/traces/T003.json"
        obs_path = folder / f"cases/{mode}-{seed}/frozen-1/{name}/observations/T003.json"
        trace_path = folder / trace_rel
        obs_path.parent.mkdir(parents=True, exist_ok=True)
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(obs_path, [{"step": 1, "recovery_needed": True, "selected_correctly": success, "completed": success, "retry": 0}])
        write_json(trace_path, {"ok": success})
        row = result_row(
            {"agent": name, "case": {"mutation": mode, "mutation_seed": seed}, "success": success,
             "seconds": 0.5, "steps": [{"success": True}]},
            task, [{"recovery_needed": True, "selected_correctly": success, "completed": success, "retry": 0}],
            calls if (name == "a2" and idx == 0) else [], "frozen", 1,
        )
        row["trace"] = trace_rel
        rows.append(row)
    write_results(folder, rows if complete else rows[:1], len(rows))
    return folder


def test_w11_holdout_validates_provenance_and_sanitizes_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(analysis, "load_tasks_safe", lambda: {"T003": {"id": "T003", "module": "crm"}})
    a1 = _make_holdout_run(tmp_path, "a1")
    a2 = _make_holdout_run(tmp_path, "a2")

    res, packaged = analysis.analyze_w11([a1, a2])
    assert res["a2_vs_a1"] == {
        "gains": [("T003", "W5_COMBINED", 47)],
        "losses": [],
        "ties": 1,
        "delta_percentage_points": 50.0,
    }
    out_dir = tmp_path / "w11-out"
    analysis.write_w11_outputs(out_dir, res, packaged, figure=False)
    sanitized = (out_dir / "holdout-live" / "llm-calls.jsonl").read_text(encoding="utf-8")
    assert "req_123" not in sanitized and "resp_456" not in sanitized
    assert "gpt-4.1-mini-2025-04-14" in sanitized

    mismatch = _make_holdout_run(tmp_path, "b1", commit="other")
    with pytest.raises(ValueError, match="provenance differs"):
        analysis.analyze_w11([a1, mismatch])

    incomplete = _make_holdout_run(tmp_path, "b0-css", complete=False)
    with pytest.raises(ValueError, match="incomplete holdout run"):
        analysis.analyze_w11([incomplete])


def _make_stability_run(root, name, missing_repeat=False):
    folder = root / name
    folder.mkdir()
    task_id = STABILITY_TASKS[0]
    task = {"id": task_id, "module": "crm"}
    write_json(folder / "metadata.json", {
        "profile": "stability",
        "configs": [name],
        "tasks": list(STABILITY_TASKS),
        "mutation_seeds": PROFILES["stability"],
        "repeats": 3,
        "policies": {p: locator.POLICIES[p] for p in ("frozen", "candidate")},
        "browser_version": "test-browser",
        "finished_utc": "2026-12-04T08:00:00Z",
        "git_commit": "same",
        "source_sha256_lf": {"w9/run.py": "sha"},
    })
    if name == "a2":
        analysis.write_jsonl(folder / "llm-calls.jsonl", [])
    rows = []
    for rep in (1, 2, 3):
        if missing_repeat and rep == 3:
            continue
        for mode, seed in PROFILES["stability"]:
            for policy in ("frozen", "candidate"):
                for tid in STABILITY_TASKS:
                    success = policy == "candidate" or mode == "W5_ID"
                    row = result_row(
                        {"agent": name, "case": {"mutation": mode, "mutation_seed": seed}, "success": success,
                         "seconds": 0.4 + 0.1 * rep, "steps": [{"success": True}]},
                        {"id": tid, "module": "crm"},
                        [{"recovery_needed": True, "selected_correctly": success, "completed": success, "retry": int(policy == "candidate")}],
                        [], policy, rep,
                    )
                    rows.append(row)
    expected = len(STABILITY_TASKS) * len(PROFILES["stability"]) * 2 * 3
    write_results(folder, rows, expected)
    return folder


def test_w12_stability_computes_repeat_stats_and_rejects_missing_repeat(tmp_path):
    a1 = _make_stability_run(tmp_path, "a1")
    res, packaged = analysis.analyze_w12([a1])
    assert res["configurations"]["a1/frozen"]["repeat_stats_sample"]["success_rate"]["mean"] == pytest.approx(0.5)
    assert res["configurations"]["a1/candidate"]["repeat_stats_sample"]["success_rate"]["mean"] == pytest.approx(1.0)
    assert res["candidate_vs_frozen"]["a1"]["delta_percentage_points"] == pytest.approx(50.0)

    out_dir = tmp_path / "w12-out"
    analysis.write_w12_outputs(out_dir, res, packaged, figure=False)
    assert (out_dir / "stability.json").exists()
    assert (out_dir / "table.md").exists()

    broken = _make_stability_run(tmp_path, "a2", missing_repeat=True)
    with pytest.raises(ValueError, match="incomplete stability run"):
        analysis.analyze_w12([broken])
