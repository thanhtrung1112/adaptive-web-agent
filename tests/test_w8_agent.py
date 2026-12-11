import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from w8 import agent


class _FakeLocator:
    def evaluate(self, _script, target):
        return f"label::{target}"


class _FakePage:
    def __init__(self):
        self.url = "http://127.0.0.1:8000/about:blank"

    def locator(self, _selector):
        return _FakeLocator()


class _FakeSession:
    def __init__(self, output):
        self.output = Path(output)
        self.base = "http://127.0.0.1:8000"
        self.page = _FakePage()
        self.actions = []

    def act(self, request, *, decision=None):
        self.actions.append((request, decision))
        if request["action"] == "click" and request["locator"]["value"] == "//save_order":
            self.page.url = self.base + "/orders/ORD-1006"


class _FakeClient:
    def __init__(self, *args, **kwargs):
        self.closed = False

    def close(self):
        self.closed = True


def _step(action, control, value="", url="", requires_binding=None):
    step = {
        "action": action,
        "url": url,
        "value": value,
        "target": control,
        "context": {"control": control, "row": 1, "argument": value},
        "requires_binding": requires_binding or [],
    }
    return step


class W8AgentAdapterTests(unittest.TestCase):
    def test_capture_order_binding_uses_observed_detail_url(self):
        page = SimpleNamespace(url="http://127.0.0.1:8000/orders/ORD-1006")
        self.assertEqual(agent._capture_order_binding(page), "ORD-1006")

    def test_capture_order_binding_rejects_unobserved_id(self):
        page = SimpleNamespace(url="http://127.0.0.1:8000/orders")
        with self.assertRaises(ValueError):
            agent._capture_order_binding(page)

    def test_producer_binds_new_order_before_creating_ticket(self):
        steps = [
            _step("navigate", "navigate", url="/orders/new"),
            _step("select", "order_customer", "pham.ha@example.com"),
            _step("select", "line_sku", "SKU-100"),
            _step("fill", "line_qty", "2"),
            _step("click", "save_order"),
            _step("navigate", "navigate", url="/tickets/new"),
            _step("select", "ticket_order", "$last_order", requires_binding=["$last_order"]),
            _step("fill", "ticket_subject", "Hỏi thời gian giao"),
            _step("click", "save_ticket"),
        ]
        planned = {"plan": {"status": "ready"}, "semantic_steps": steps}
        with tempfile.TemporaryDirectory() as tmp:
            session = _FakeSession(tmp)
            with patch.object(agent, "StructuredClient", _FakeClient), \
                 patch.object(agent, "plan_with_client", return_value=planned), \
                 patch.object(agent, "_resolve_target",
                              side_effect=lambda page, base, step, client, index:
                              (f"//{step['context']['control']}", {"source": "semantic"})):
                agent.producer(session, {
                    "id": "T010", "goal": "create order then ticket",
                    "start_url": "/customers", "max_steps": 30,
                })

        ticket_select = next(
            request for request, _ in session.actions
            if request["action"] == "select"
            and request["locator"]["value"] == "//ticket_order"
        )
        self.assertEqual(ticket_select["label"], "label::ORD-1006")
        self.assertEqual(session.actions[-1][0]["locator"]["value"], "//save_ticket")

    def test_producer_binds_last_customer_and_last_ticket(self):
        steps = [
            _step("navigate", "navigate", url="/customers/new"),
            _step("fill", "new_name", "Trần Minh Tú"),
            _step("fill", "new_email", "minh.tu.w8@example.com"),
            _step("fill", "new_phone", "0911300039"),
            _step("click", "save_customer"),
            _step("navigate", "navigate", url="/orders/new"),
            _step("select", "order_customer", "$last_customer", requires_binding=["$last_customer"]),
            _step("select", "line_sku", "SKU-205"),
            _step("fill", "line_qty", "2"),
            _step("click", "save_order"),
            _step("navigate", "navigate", url="/tickets/new"),
            _step("select", "ticket_order", "$last_order", requires_binding=["$last_order"]),
            _step("fill", "ticket_subject", "Xác nhận đơn đầu tiên"),
            _step("click", "save_ticket"),
            _step("navigate", "navigate", url="/tickets"),
            _step("click", "ticket_open", "$last_ticket", requires_binding=["$last_ticket"]),
            _step("select", "ticket_assignee", "Hoàng Quang Huy"),
            _step("click", "assign_ticket"),
        ]
        planned = {"plan": {"status": "ready"}, "semantic_steps": steps}

        class _ChainSession(_FakeSession):
            def act(self, request, *, decision=None):
                super().act(request, decision=decision)
                loc = (request.get("locator") or {}).get("value")
                if loc == "//save_customer":
                    self.page.url = self.base + "/customers"
                elif loc == "//save_ticket":
                    self.page.url = self.base + "/tickets/TCK-2003"

        with tempfile.TemporaryDirectory() as tmp:
            session = _ChainSession(tmp)
            with patch.object(agent, "StructuredClient", _FakeClient), \
                 patch.object(agent, "plan_with_client", return_value=planned), \
                 patch.object(agent, "_resolve_target",
                              side_effect=lambda page, base, step, client, index:
                              (f"//{step['context']['control']}", {"source": "semantic"})):
                agent.producer(session, {
                    "id": "T039", "goal": "chain customer order ticket assign",
                    "start_url": "/customers", "max_steps": 30,
                })

        order_cust = next(r for r, _ in session.actions if (r.get("locator") or {}).get("value") == "//order_customer")
        ticket_open = next(r for r, _ in session.actions if (r.get("locator") or {}).get("value") == "//ticket_open")
        self.assertEqual(order_cust["label"], "label::minh.tu.w8@example.com")
        self.assertEqual(ticket_open["locator"]["value"], "//ticket_open")


    def test_w7_workflows_compile_for_the_four_handoff_milestones(self):
        from planner.workflows import compile_intent
        from planner.intent import validate as validate_intent
        from w7.planner_adapter import semantic_steps

        task_map = {
            task["id"]: task for task in __import__("json").loads(
                (Path(__file__).resolve().parents[1] / "tasks/tasks_w8.json").read_text(encoding="utf-8")
            )
        }

        def slot(key, value, source):
            return {"key": key, "value": value, "source": source}

        def item(sku, quantity, source):
            return {"sku": sku, "quantity": quantity, "source": source}

        email = "nguyen.dung@example.com"
        goals = {
            "T003": {"operations": [{"kind": "update_phone", "slots": [
                slot("customer_email", email, email),
                slot("phone", "0987654321", "0987654321")], "items": []}]},
            "T004": {"operations": [{"kind": "create_order", "slots": [
                slot("customer_email", "pham.ha@example.com", "pham.ha@example.com")],
                "items": [item("SKU-100", 1, "SKU-100 số lượng 1"),
                          item("SKU-205", 3, "SKU-205 số lượng 3")]}]},
            "T007": {"operations": [{"kind": "create_ticket", "slots": [
                slot("order_id", "ORD-1002", "ORD-1002"),
                slot("subject", "Giao hàng chậm", "Giao hàng chậm")], "items": []}]},
            "T010": {"operations": [
                {"kind": "find_customer", "slots": [
                    slot("customer_email", "vo.tam@example.com", "vo.tam@example.com")], "items": []},
                {"kind": "create_order", "slots": [
                    slot("customer_email", "vo.tam@example.com", "vo.tam@example.com")],
                    "items": [item("SKU-100", 2, "SKU-100 số lượng 2")]},
                {"kind": "create_ticket", "slots": [
                    slot("order_id", "$last_order", "đơn hàng vừa tạo"),
                    slot("subject", "Hỏi thời gian giao", "Hỏi thời gian giao")], "items": []},
            ]},
        }

        for task_id, intent in goals.items():
            task = task_map[task_id]
            validate_intent(intent, task["goal"])
            request = {
                "goal": task["goal"],
                "start_url": task["start_url"],
                "max_steps": task["max_steps"],
            }
            compiled = compile_intent(intent, request)
            steps = semantic_steps(compiled["plan"], compiled["workflow"], request, intent)
            self.assertEqual(compiled["plan"]["status"], "ready", task_id)
            self.assertLessEqual(len(steps), task["max_steps"], task_id)
            if task_id == "T010":
                self.assertIn("$last_order", steps[-3]["requires_binding"] + steps[-2]["requires_binding"]
                              + steps[-1]["requires_binding"] + steps[-4]["requires_binding"]
                              + steps[-5]["requires_binding"])

    def test_save_ticket_uses_unique_submit_under_renamed_label(self):
        candidates = [{
            "element_id": "e1",
            "tag": "button",
            "type": "submit",
            "text": "Tạo yêu cầu hỗ trợ",
            "label": "",
            "name": None,
            "placeholder": None,
            "id": "mdeadbeef1234",
            "href": None,
            "form": "/tickets/new?mutation=W5_COMBINED&seed=47",
            "context_text": "Tiêu đề Tạo yêu cầu hỗ trợ",
            "xpath": "//button[@type='submit']",
            "ord_n": 1,
        }]
        page = SimpleNamespace(url="http://127.0.0.1:8000/tickets/new?mutation=W5_COMBINED&seed=47")
        step = {"action": "click", "target": "Nút Gửi ticket", "value": "", "context": {"control": "save_ticket"}}
        with patch.object(agent, "capture", return_value=("<html/>", {})), \
             patch.object(agent, "runtime_candidates", return_value=candidates), \
             patch.object(agent, "validate_replacement"):
            xpath, dec = agent._resolve_target(page, "http://127.0.0.1:8000", step, object(), 0)
        self.assertEqual(xpath, "//button[@type='submit']")
        self.assertEqual(dec["source"], "semantic")
        self.assertEqual(dec["target_check"]["reason"], "unique_submit_in_recorded_form")

    def test_sibling_date_inputs_escalate_to_llm_fallback_when_labels_mutated(self):
        candidates = [
            {
                "element_id": "e1",
                "tag": "input", "type": "date", "text": "", "label": "Ngày bắt đầu (UTC)",
                "name": "from", "placeholder": None, "id": "m1", "href": None,
                "form": "/orders?mutation=W5_COMBINED&seed=29",
                "context_text": "Ngày bắt đầu (UTC) Ngày kết thúc (UTC)",
                "xpath": "//input[1]", "ord_n": 1,
            },
            {
                "element_id": "e2",
                "tag": "input", "type": "date", "text": "", "label": "Ngày kết thúc (UTC)",
                "name": "to", "placeholder": None, "id": "m2", "href": None,
                "form": "/orders?mutation=W5_COMBINED&seed=29",
                "context_text": "Ngày bắt đầu (UTC) Ngày kết thúc (UTC)",
                "xpath": "//input[2]", "ord_n": 2,
            },
        ]
        page = SimpleNamespace(url="http://127.0.0.1:8000/orders?mutation=W5_COMBINED&seed=29")
        step = {"action": "fill", "target": "Từ ngày (UTC)", "value": "2026-09-10", "context": {"control": "filter_from"}}
        with patch.object(agent, "capture", return_value=("<html/>", {})), \
             patch.object(agent, "runtime_candidates", return_value=candidates), \
             patch.object(agent, "validate_replacement"), \
             patch.object(agent, "resolve_fallback",
                          return_value={"decision": "select", "candidate_id": "c1", "reason": "start date"}) as mock_fb:
            xpath, dec = agent._resolve_target(page, "http://127.0.0.1:8000", step, object(), 1)
        mock_fb.assert_called_once()
        self.assertEqual(xpath, "//input[1]")
        self.assertEqual(dec["source"], "llm_fallback")


if __name__ == "__main__":
    unittest.main()
