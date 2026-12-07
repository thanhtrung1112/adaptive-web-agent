import json
from pathlib import Path

from baseline.run_baseline import ROOT
from w9.e2e_eval import check_required_labels, load_e2e_tasks, summarize_rows


def test_unseen_e2e_dataset_is_disjoint_and_independent():
    e2e_tasks = load_e2e_tasks()
    w8_tasks = json.loads((ROOT / "tasks" / "tasks_w8.json").read_text(encoding="utf-8"))

    assert len(e2e_tasks) == 16
    w8_ids = {t["id"] for t in w8_tasks}
    w8_goals = {t["goal"] for t in w8_tasks}
    e2e_ids = [t["id"] for t in e2e_tasks]

    assert len(set(e2e_ids)) == 16
    assert set(e2e_ids).isdisjoint(w8_ids)
    assert all(t["seed"] == "seed_v1" for t in e2e_tasks)
    assert all(t["mutation"] == "W5_COMBINED" and t["mutation_seed"] in (29, 47) for t in e2e_tasks)
    assert all(t["goal"] not in w8_goals for t in e2e_tasks)
    assert all(t["success_criteria"] for t in e2e_tasks)
    assert {t["category"] for t in e2e_tasks} == {"unseen_phrasing", "unseen_combination", "safe_abstention"}


def test_required_trace_labels_and_summary():
    steps = [
        {"request": {"action": "select", "label": "Đã xác nhận"}},
        {"request": {"action": "click"}},
        {"request": {"action": "select", "label": "Đang giao"}},
    ]
    assert check_required_labels(steps, ["Đã xác nhận", "Đang giao"]) is True
    assert check_required_labels(steps, ["Đang giao", "Đã xác nhận"]) is False

    summary = summarize_rows([
        {"category": "unseen_phrasing", "passed": True, "seconds": 4.0, "api_calls": 2,
         "api_errors": 0, "input_tokens": 500, "cached_tokens": 0, "output_tokens": 50, "estimated_usd": 0.00028},
        {"category": "safe_abstention", "passed": True, "seconds": 2.0, "api_calls": 1,
         "api_errors": 0, "input_tokens": 400, "cached_tokens": 0, "output_tokens": 40, "estimated_usd": 0.00022},
    ])
    assert summary["runs"] == 2
    assert summary["passed"] == 2
    assert summary["pass_rate"] == 1.0
    assert summary["api_calls"] == 3
    assert summary["by_category"]["unseen_phrasing"]["passed"] == 1
    assert summary["by_category"]["safe_abstention"]["passed"] == 1
