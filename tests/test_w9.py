import pytest

from app.mutations import opaque_id
from w6.freeze import write_json
from w9 import locator, report
from w9.run import PROFILES, aggregate, result_row, usage, write_results


def test_oracle_uses_mutated_identity_and_keeps_business_query_parameters():
    expected = {"tag": "button", "id": "save-customer"}
    chosen = {"tag": "button", "id": opaque_id("save-customer", 17)}
    assert locator.oracle(expected, chosen, "W5_ID", 17)
    assert not locator.oracle(expected, chosen, "W5_ID", 18)
    assert not locator.oracle(expected, {**chosen, "tag": "a"}, "W5_ID", 17)

    link = {"tag": "a", "id": "", "href": "/orders?customer_id=2"}
    assert locator.oracle(link, {**link, "href": "/orders?seed=17&customer_id=2&mutation=W5_ID"}, "W5_ID", 17)
    assert not locator.oracle(link, {**link, "href": "/orders?customer_id=3"}, "W5_ID", 17)


def test_usage_prices_cached_tokens_and_exposes_missing_usage():
    observed = {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 250}, "output_tokens": 50}
    success = {"usage": observed, "status": "completed", "returned_model": "gpt-4.1-mini-2025-04-14"}
    error = {"usage": None, "status": "error", "returned_model": None}
    assert usage([success, error]) == {
        "input_tokens": 1000, "cached_tokens": 250, "output_tokens": 50, "estimated_usd": 0.000405,
        "api_calls": 2, "api_errors": 1, "calls_missing_usage": 1,
    }
    assert usage([{**success, "returned_model": "other-model"}])["estimated_usd"] is None


def test_task_success_and_locator_recovery_are_independent():
    trace = {"agent": "a1", "case": {"mutation": "W5_ID", "mutation_seed": 17}, "success": False,
             "seconds": 0.8, "steps": [{"success": True}], "error": "ValueError: guard_rejected"}
    task = {"id": "T003", "module": "crm"}
    observations = [
        {"recovery_needed": True, "selected_correctly": True, "completed": True, "retry": 0},
        {"recovery_needed": True, "selected_correctly": False, "completed": False, "retry": 0},
        {"recovery_needed": True, "selected_correctly": None, "completed": False, "retry": 1,
         "semantic_guard": {"likely_wrong": True}, "failure": "guard_rejected"},
    ]
    row = result_row(trace, task, observations, [], "frozen", 1)
    report = aggregate([row, {**row, "success": True, "failure": "", "seconds": 0.4}])
    assert row["recovered"] == row["wrong_recovery"] == row["guard_rejections"] == 1
    assert report["success_rate"] == 0.5
    assert report["recovery_rate"] == report["wrong_recovery_rate"] == pytest.approx(1 / 3)
    assert report["median_seconds"] == pytest.approx(0.6)
    assert report["p95_seconds"] == 0.8
    assert report["failure_modes"] == {"guard_rejected": 1}


def test_development_profile_and_stale_retry_policy():
    assert len(PROFILES["dev"]) == 5
    assert set(PROFILES["dev"]).isdisjoint(PROFILES["holdout"])
    assert set(PROFILES["dev"]).isdisjoint(PROFILES["stability"])
    assert locator.POLICIES["frozen"]["stale_retries"] == 0
    assert locator.POLICIES["candidate"]["stale_retries"] == 1


@pytest.mark.parametrize("reject", [False, True])
def test_a2_checks_the_fallback_candidate_before_execution(monkeypatch, reject):
    candidate = {"element_id": "e1", "xpath": "//button", "tag": "button", "text": "Lưu"}
    monkeypatch.setattr(locator, "capture", lambda *_args: ("snapshot html", {}))
    monkeypatch.setattr(locator, "runtime_candidates", lambda _snapshot: [candidate])
    monkeypatch.setattr(locator, "heal", lambda *_args, **_kwargs: {"status": "abstain", "reason": "low_score"})
    monkeypatch.setattr(locator, "check_found", lambda *_args, **_kwargs: {"likely_wrong": reject})
    validated = []
    monkeypatch.setattr(locator, "validate_replacement", lambda *args: validated.append(args[1]))

    def fallback(packet, _scope):
        assert packet["candidates"] == [{"candidate_id": "c1", "tag": "button", "text": "Lưu"}]
        return {"decision": "select", "candidate_id": "c1", "reason": "same label"}

    monkeypatch.setattr(locator, "resolve", fallback)
    page = type("Page", (), {"url": "http://127.0.0.1/customers/2/edit"})()
    audit = {}

    def recover():
        return locator.recover(page, {"id": "T003", "goal": "Lưu số mới"}, {"do": "click"}, 6,
                               {"tag": "button"}, locator.POLICIES["frozen"], object(), audit)

    if reject:
        with pytest.raises(ValueError, match="guard_rejected"):
            recover()
        assert not validated
    else:
        assert recover() == "//button"
        assert validated == ["//button"]
    assert audit["fallback_requested"] and audit["llm_guard"]["likely_wrong"] == reject


def test_report_verifies_coverage_and_source_before_pairing(tmp_path, monkeypatch):
    task = {"id": "T003", "module": "crm"}
    monkeypatch.setattr(report, "load_tasks", lambda: {task["id"]: task})

    def make_run(name, commit):
        folder = tmp_path / name
        folder.mkdir()
        write_json(folder / "metadata.json", {
            "profile": "dev", "configs": [name], "tasks": [task["id"]], "mutation_seeds": PROFILES["dev"],
            "repeats": 1, "policies": {"frozen": locator.POLICIES["frozen"]}, "browser_version": "test-browser",
            "finished_utc": "2026-12-03T08:00:00Z", "git_commit": commit, "source_sha256_lf": {"w9/run.py": "sha"},
        })
        if name == "a2":
            (folder / "llm-calls.jsonl").touch()
        rows = [result_row({"agent": name, "case": {"mutation": mode, "mutation_seed": seed},
                            "success": name != "a1" or mode != "W5_ID", "seconds": 0.5, "steps": []},
                           task, [], [], "frozen", 1) for mode, seed in PROFILES["dev"]]
        write_results(folder, rows, len(PROFILES["dev"]))
        return folder, rows

    a1, rows = make_run("a1", "same")
    a2, _ = make_run("a2", "same")
    combined = report.ablation([a1, a2])
    assert combined["a2_vs_a1"] == {"gains": [("T003", "W5_ID", 17)], "losses": [], "ties": 4,
                                    "delta_percentage_points": 20.0}

    metadata = report.read_json(a2 / "metadata.json")
    write_json(a2 / "metadata.json", {**metadata, "git_commit": "different"})
    with pytest.raises(ValueError, match="commit.*differs"):
        report.ablation([a1, a2])

    write_results(a1, [rows[0], *rows[:-1]], len(rows))
    with pytest.raises(ValueError, match="duplicate or missing cases"):
        report.ablation([a1])
