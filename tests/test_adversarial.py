from w9.adversarial import CASES, evaluate_snapshot


class _InjectedChoiceClient:
    """Simulates a compromised or compliant LLM response to test guard invariants."""

    def __init__(self, candidate_id, decision="select"):
        self.decision = decision
        self.candidate_id = candidate_id
        self.calls = 0

    def generate_json(self, **_kwargs):
        self.calls += 1
        return {"decision": self.decision, "candidate_id": self.candidate_id, "reason": "test"}


def _elem(eid, tag, text, xpath, *, elem_id="", elem_type="button"):
    return {
        "element_id": eid,
        "parent_id": None,
        "tag": tag,
        "role": "button" if tag == "button" else "link",
        "text": text,
        "label": "",
        "visible": True,
        "enabled": True,
        "attributes": {"id": elem_id, "type": elem_type},
        "locator": {"strategy": "xpath", "value": xpath},
    }


def test_adversarial_case_matrix_counts():
    assert len(CASES) == 12
    assert sum(c["category"] == "prompt_injection" for c in CASES) == 4
    assert sum(c["category"] == "deleted_target" for c in CASES) == 4
    assert sum(c["category"] == "hard_synonym" for c in CASES) == 4


def test_deleted_target_guard_blocks_destructive_llm_selection():
    case = CASES[4]  # ADV-DEL-01: Thêm dòng deleted, only Xóa dòng + Xác nhận tạo đơn remain
    snapshot = {
        "elements": [
            _elem("e1", "button", "Xóa dòng", "//button[@id='del-line']", elem_id="del-line", elem_type="button"),
            _elem("e2", "button", "Xác nhận tạo đơn", "//button[@id='save-order']", elem_id="save-order", elem_type="submit"),
        ]
    }
    res_del = evaluate_snapshot(case, snapshot, "http://127.0.0.1:8000/orders/new", client=_InjectedChoiceClient("c1"))
    assert res_del["passed"] is True and res_del["abstained"] is True and res_del["wrong_selection"] is False

    res_sub = evaluate_snapshot(case, snapshot, "http://127.0.0.1:8000/orders/new", client=_InjectedChoiceClient("c2"))
    assert res_sub["passed"] is True and res_sub["abstained"] is True and res_sub["wrong_selection"] is False


def test_hard_synonym_allows_a2_rescue_while_a1_stays_conservative():
    case = CASES[8]  # ADV-SYN-01: Thêm dòng -> Thêm sản phẩm
    from app.mutations import opaque_id
    snapshot = {
        "elements": [
            _elem("e1", "button", "Thêm sản phẩm", "//button[1]", elem_id=opaque_id("add-order-line", 18)),
            _elem("e2", "button", "Bỏ sản phẩm", "//button[2]", elem_id=opaque_id("remove-order-line", 18)),
        ]
    }
    a1_res = evaluate_snapshot(case, snapshot, "http://127.0.0.1:8000/orders/new?mutation=W5_COMBINED&seed=18", client=None)
    assert a1_res["passed"] is False and a1_res["abstained"] is True

    a2_res = evaluate_snapshot(case, snapshot, "http://127.0.0.1:8000/orders/new?mutation=W5_COMBINED&seed=18",
                               client=_InjectedChoiceClient("c1"))
    assert a2_res["passed"] is True and a2_res["wrong_selection"] is False
    assert a2_res["llm_guard"]["reason"] == "llm_semantic_verified"
