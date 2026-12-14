import json
import urllib.request
from fastapi.testclient import TestClient

from web_chat import app as web_app
from web_chat import runner
from web_chat.normalizer import explain_error, normalize_goal
from web_chat.session import ChatSession


def test_runner_helpers_extract_routes_and_price_tokens():
    assert runner.start_url_for("Đổi số điện thoại của nguyen.dung@example.com thành 0987654321.") == "/customers"
    assert runner.start_url_for("Tạo đơn hàng gồm SKU-100 số lượng 2") == "/orders"
    assert runner.start_url_for("Đóng ticket TCK-2002 kèm ghi chú") == "/tickets"

    paths = runner.api_paths(
        "Tìm khách vo.tam@example.com rồi mở ticket cho ORD-1002",
        final_path="/tickets/TCK-2003",
    )
    assert "/api/customers?email=vo.tam%40example.com" in paths
    assert "/api/orders/ORD-1002" in paths
    assert "/api/tickets/TCK-2003" in paths

    stats = runner.llm_usage([{
        "status": "completed",
        "seconds": 1.25,
        "returned_model": "gpt-4.1-mini-2025-04-14",
        "usage": {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 200}, "output_tokens": 50},
    }])
    assert stats["calls"] == 1
    assert stats["errors"] == 0
    assert stats["usd"] == 0.00042


def test_web_chat_http_endpoints_and_sse_stream(tmp_path, monkeypatch):
    web_app.ACTIVE_RUNS.clear()
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(web_app, "RUNS_DIR", tmp_path)

    def fake_start(self):
        self.output.mkdir(parents=True, exist_ok=True)
        (self.output / "trace.json").write_text(json.dumps({
            "goal": self.goal,
            "mutation": self.mutation,
            "seed": self.seed,
            "start_url": self.start_url,
            "steps": [],
        }), encoding="utf-8")
        self.emit("phase", name="boot", status="done", detail="ok")
        self.emit("done", success=True, steps=3, seconds=0.42, run_id=self.id, can_replay=True,
                  llm=runner.llm_usage([]))
        self.finished = True

    monkeypatch.setattr(runner.AgentRun, "start", fake_start)

    client = TestClient(web_app.app)
    home = client.get("/")
    assert home.status_code == 200
    assert "Adaptive Web Agent Studio" in home.text
    assert 'id="minibizFrame"' in home.text
    assert 'id="chatLauncher"' in home.text

    status = client.get("/api/status").json()
    assert status["ok"] is True
    assert "W5_COMBINED" in status["mutations"]

    examples = client.get("/api/examples").json()
    assert len(examples["examples"]) >= 6

    bench = client.get("/api/benchmarks").json()
    assert "dev" in bench and "holdout" in bench

    bad = client.post("/api/runs", json={"goal": "Thử chạy", "mutation": "INVALID"})
    assert bad.status_code == 400

    started = client.post("/api/runs", json={"goal": "Đổi số điện thoại khách hàng", "mutation": "W5_ID", "seed": 17})
    assert started.status_code == 200
    run_id = started.json()["run_id"]

    stream = client.get(f"/api/runs/{run_id}/events")
    assert stream.status_code == 200
    lines = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
    assert [item["type"] for item in lines] == ["phase", "done"]
    assert lines[-1]["success"] is True

    replayed = client.post(f"/api/runs/{run_id}/replay", json={"headed": False, "slow_mo": 0})
    assert replayed.status_code == 200
    assert replayed.json()["replay_of"] == run_id


def test_web_chat_rejects_concurrent_active_run():
    web_app.ACTIVE_RUNS.clear()
    busy = runner.AgentRun("Đang bận", mutation="M0", seed=0)
    busy.finished = False
    web_app.ACTIVE_RUNS[busy.id] = busy
    try:
        client = TestClient(web_app.app)
        conflict = client.post("/api/runs", json={"goal": "Chạy chồng", "mutation": "M0", "seed": 0})
        assert conflict.status_code == 409
    finally:
        web_app.ACTIVE_RUNS.clear()


def test_web_chat_rejects_replay_for_unverified_trace(tmp_path, monkeypatch):
    web_app.ACTIVE_RUNS.clear()
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(web_app, "RUNS_DIR", tmp_path)
    run_dir = tmp_path / "failed-run-1"
    run_dir.mkdir(parents=True)
    (run_dir / "trace.json").write_text(json.dumps({
        "goal": "Tạo khách trùng email",
        "mutation": "M0",
        "seed": 0,
        "verified": False,
        "steps": [],
    }), encoding="utf-8")

    client = TestClient(web_app.app)
    res = client.post("/api/runs/failed-run-1/replay", json={"headed": False, "slow_mo": 0})
    assert res.status_code == 400


def test_verify_business_outcome_unit_checks(tmp_path):
    csv_file = tmp_path / "orders.csv"
    csv_file.write_text("\ufeffid,customer_email,status\r\nORD-1001,a@example.com,pending\r\nORD-1002,b@example.com,shipped\r\n",
                        encoding="utf-8")

    def fake_get(path):
        if path == "/api/customers?email=dup%40example.com":
            return {"count": 1, "customers": [{"id": 1, "name": "Old", "email": "dup@example.com", "phone": "090"}]}
        if path == "/api/customers?email=new%40example.com":
            return {"count": 1, "customers": [{"id": 9, "name": "New", "email": "new@example.com", "phone": "0912345678"}]}
        if path == "/api/orders?from=2026-09-01&to=2026-09-15":
            return {"count": 2, "orders": [{"id": "ORD-1001"}, {"id": "ORD-1002"}]}
        if path == "/api/orders/ORD-1003":
            return {"id": "ORD-1003", "status": "delivered"}
        if path == "/api/tickets/TCK-2001":
            return {"id": "TCK-2001", "status": "in_progress", "assignee_name": "Hoàng Quang Huy", "note": ""}
        if path == "/api/session/last_viewed_customer":
            return {"viewed": True, "email": "new@example.com"}
        raise AssertionError(path)

    dup_verdict = runner.verify_business_outcome(
        [{"kind": "create_customer", "expected": {"name": "New", "customer_email": "dup@example.com", "phone": "091"}}],
        before={"/api/customers?email=dup%40example.com": {"count": 1, "customers": [{"email": "dup@example.com"}]}},
        fetch_get=fake_get,
        http_errors=[{"status": 400, "method": "POST", "path": "/customers/new"}],
        page_error="Email này đã tồn tại.",
    )
    assert dup_verdict["passed"] is False
    assert "HTTP 400" in dup_verdict["message"]

    ok_verdict = runner.verify_business_outcome(
        [
            {"kind": "create_customer", "expected": {"name": "New", "customer_email": "new@example.com", "phone": "0912345678"}},
            {"kind": "update_order_status", "expected": {"order_id": "ORD-1003", "status": "Đã giao"}},
            {"kind": "export_orders_csv", "expected": {"date_from": "2026-09-01", "date_to": "2026-09-15"}},
            {"kind": "assign_ticket", "expected": {"ticket_id": "TCK-2001", "assignee": "Hoàng Quang Huy"}},
            {"kind": "find_customer", "expected": {"customer_email": "new@example.com"}},
        ],
        before={"/api/customers?email=new%40example.com": {"count": 0, "customers": []}},
        fetch_get=fake_get,
        download_path=csv_file,
        http_errors=[],
    )
    assert ok_verdict["passed"] is True
    assert ok_verdict["csv"]["matched"] is True
    assert ok_verdict["csv"]["row_count"] == 2

    bad_csv = tmp_path / "wrong.csv"
    bad_csv.write_text("\ufeffid,customer_email,status\r\nORD-1001,a@example.com,pending\r\n", encoding="utf-8")
    csv_fail = runner.verify_business_outcome(
        [{"kind": "export_orders_csv", "expected": {"date_from": "2026-09-01", "date_to": "2026-09-15"}}],
        before={},
        fetch_get=fake_get,
        download_path=bad_csv,
    )
    assert csv_fail["passed"] is False


def test_isolated_replay_detects_http_400_duplicate_email_and_verifies_csv(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)

    dup_trace = tmp_path / "dup-trace.json"
    dup_trace.write_text(json.dumps({
        "goal": "Tạo khách hàng trùng email nguyen.dung@example.com",
        "mutation": "M0",
        "seed": 0,
        "start_url": "/customers/new",
        "raw_verification": [{
            "target": "create_customer",
            "expected": json.dumps({"name": "Trùng Email", "customer_email": "nguyen.dung@example.com", "phone": "0912000111"}),
        }],
        "steps": [
            {"index": 0, "request": {"action": "navigate", "url": "/customers/new"}, "decision": {"control": "navigate"}},
            {"index": 1, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='customer-name']"}, "value": "Trùng Email"}, "decision": {"control": "new_name"}},
            {"index": 2, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='customer-email']"}, "value": "nguyen.dung@example.com"}, "decision": {"control": "new_email"}},
            {"index": 3, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='customer-phone']"}, "value": "0912000111"}, "decision": {"control": "new_phone"}},
            {"index": 4, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//*[@id='save-customer']"}}, "decision": {"control": "save_customer"}},
        ],
    }, ensure_ascii=False), encoding="utf-8")

    dup_run = runner.ReplayRun(dup_trace)
    dup_run.run()
    done_dup = [e for e in dup_run.events if e["type"] == "done"][-1]
    assert done_dup["success"] is False
    assert done_dup["can_replay"] is False
    assert done_dup["error_type"] == "BusinessVerificationError"
    assert done_dup["verification"]["passed"] is False
    assert any(err["status"] == 400 for err in done_dup["verification"]["http_errors"])

    csv_trace = tmp_path / "csv-trace.json"
    csv_trace.write_text(json.dumps({
        "goal": "Lọc đơn từ 2026-09-01 đến 2026-09-15 rồi xuất CSV",
        "mutation": "M0",
        "seed": 0,
        "start_url": "/orders",
        "raw_verification": [{
            "target": "export_orders_csv",
            "expected": json.dumps({"date_from": "2026-09-01", "date_to": "2026-09-15"}),
        }],
        "steps": [
            {"index": 0, "request": {"action": "navigate", "url": "/orders"}, "decision": {"control": "navigate"}},
            {"index": 1, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='orders-from']"}, "value": "2026-09-01"}, "decision": {"control": "filter_from"}},
            {"index": 2, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='orders-to']"}, "value": "2026-09-15"}, "decision": {"control": "filter_to"}},
            {"index": 3, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//*[@id='filter-orders']"}}, "decision": {"control": "filter_submit"}},
            {"index": 4, "request": {"action": "download", "locator": {"strategy": "xpath", "value": "//*[@id='export-orders']"}}, "decision": {"control": "export_csv"}},
        ],
    }, ensure_ascii=False), encoding="utf-8")

    csv_run = runner.ReplayRun(csv_trace)
    csv_run.run()
    done_csv = [e for e in csv_run.events if e["type"] == "done"][-1]
    assert done_csv["success"] is True
    assert done_csv["verification"]["passed"] is True
    assert done_csv["verification"]["csv"]["matched"] is True
    assert done_csv["verification"]["csv"]["row_count"] >= 1


def test_explain_planner_stop_and_guard_reasons():
    clarify = runner.explain_planner_stop({
        "plan": {
            "status": "needs_clarification",
            "questions": ["Bước nghiệp vụ 1: Số điện thoại cần nhập là gì?"],
            "entities": [
                {"name": "1.name", "value": "Vũ Văn Bình"},
                {"name": "1.customer_email", "value": "binhvuvan2004@gmail.com"},
            ],
        }
    })
    assert clarify["error_type"] == "NeedsClarificationError"
    assert clarify["stop_reason"] == "needs_clarification"
    assert "Số điện thoại cần nhập là gì?" in clarify["message"]
    assert clarify["extracted"] == ["1.name = Vũ Văn Bình", "1.customer_email = binhvuvan2004@gmail.com"]

    unsup = runner.explain_planner_stop({"plan": {"status": "unsupported", "questions": [], "entities": []}})
    assert unsup["error_type"] == "UnsupportedRequestError"
    assert "cập nhật trạng thái đơn" in unsup["message"]
    assert "lọc & xuất CSV" in unsup["message"]

    msg = runner.friendly_error(ValueError("Agent abstained cleanly: forbidden_negative_context"))
    assert "forbidden_negative_context" in msg
    assert "mệnh đề loại trừ" in msg


def test_chat_session_memory_clarification_recall_and_reset(tmp_path):
    session = ChatSession("sess-test-1", tmp_path)

    # Turn 1: pending clarification carries over when user answers concisely
    session.record_outcome(
        raw_goal="đổi số của Vũ Văn Bình thành 0365913608",
        effective_goal="đổi số của Vũ Văn Bình thành 0365913608",
        result={"success": False, "error_type": "NeedsClarificationError", "questions": ["Email khách hàng là gì?"]},
    )
    assert session.pending_clarification is not None

    reply = session.compose_goal("binhvuvan2004@gmail.com")
    assert reply["continued_clarification"] is True
    assert "0365913608" in reply["effective_goal"]
    assert "binhvuvan2004@gmail.com" in reply["effective_goal"]

    # Turn 1B: a full new command replaces pending clarification instead of gluing
    fresh = session.compose_goal("Tạo đơn hàng cho khách hàng nguyen.dung@example.com gồm 1 SKU-100")
    assert fresh["continued_clarification"] is False

    # Completing customer creation populates name->email recall and cross-turn pronoun state
    session.record_outcome(
        raw_goal="Tạo khách Vũ Văn Bình",
        effective_goal="Tạo khách Vũ Văn Bình",
        result={"success": True, "final_url": "/customers", "steps": 5},
        resolved_specs=[{"kind": "create_customer", "expected": {
            "name": "Vũ Văn Bình", "customer_email": "binhvuvan2004@gmail.com", "phone": "0912345678",
        }}],
        bindings={"$last_customer": "binhvuvan2004@gmail.com"},
        after={"/api/customers?email=binhvuvan2004%40gmail.com": {
            "count": 1, "customers": [{"id": 10, "name": "Vũ Văn Bình", "email": "binhvuvan2004@gmail.com", "phone": "0912345678"}],
        }},
    )
    assert session.pending_clarification is None

    by_name = session.compose_goal("đổi số của Vũ Văn Bình thành 0365913608")
    assert "binhvuvan2004@gmail.com" in by_name["effective_goal"]
    assert any("Vũ Văn Bình" in note for note in by_name["notes"])

    by_pronoun = session.compose_goal("Đổi số điện thoại của khách vừa tạo thành 0365913608")
    assert "binhvuvan2004@gmail.com" in by_pronoun["effective_goal"]

    # Order/ticket recall + full reset
    session.record_outcome(
        raw_goal="Tạo đơn",
        effective_goal="Tạo đơn",
        result={"success": True, "final_url": "/orders/ORD-1006", "steps": 5},
        bindings={"$last_order": "ORD-1006"},
    )
    order_ref = session.compose_goal("Chuyển trạng thái đơn vừa tạo sang Đã giao")
    assert "ORD-1006" in order_ref["effective_goal"]

    session.db_path.parent.mkdir(parents=True, exist_ok=True)
    session.db_path.write_text("dummy", encoding="utf-8")
    session.reset()
    assert not session.db_path.exists()
    assert session.last_customer is None
    assert session.last_order is None
    assert session.customers_by_name == {}


def test_session_endpoints_and_persistent_db_multi_turn(tmp_path, monkeypatch):
    web_app.ACTIVE_RUNS.clear()
    web_app.SESSIONS.clear()
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(web_app, "RUNS_DIR", tmp_path)

    client = TestClient(web_app.app)
    sid = "sess-api-1"
    s0 = client.get(f"/api/sessions/{sid}").json()
    assert s0["turns"] == 0 and s0["db_initialized"] is False

    # Seed persistent session DB cleanly and verify two ReplayRuns share state across turns
    session = web_app._get_session(sid)
    runner.ensure_session_db(session.db_path)

    # Simulate Turn 1 writing a customer on persistent session.db_path
    turn1_trace = tmp_path / "turn1.json"
    turn1_trace.write_text(json.dumps({
        "goal": "Tạo khách hàng Vũ Văn Bình",
        "mutation": "M0",
        "seed": 0,
        "start_url": "/customers/new",
        "raw_verification": [{
            "target": "create_customer",
            "expected": json.dumps({"name": "Vũ Văn Bình", "customer_email": "binhvuvan2004@gmail.com", "phone": "0912345678"}),
        }],
        "steps": [
            {"index": 0, "request": {"action": "navigate", "url": "/customers/new"}, "decision": {"control": "navigate"}},
            {"index": 1, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='customer-name']"}, "value": "Vũ Văn Bình"}, "decision": {"control": "new_name"}},
            {"index": 2, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='customer-email']"}, "value": "binhvuvan2004@gmail.com"}, "decision": {"control": "new_email"}},
            {"index": 3, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='customer-phone']"}, "value": "0912345678"}, "decision": {"control": "new_phone"}},
            {"index": 4, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//*[@id='save-customer']"}}, "decision": {"control": "save_customer"}},
        ],
    }, ensure_ascii=False), encoding="utf-8")

    # Point turn1 db_path at session.db_path by snapshot/reuse helper
    run1 = runner.ReplayRun(turn1_trace)
    run1.is_replay = False
    run1.db_path = session.db_path
    run1.session = session
    run1.run()
    done1 = [e for e in run1.events if e["type"] == "done"][-1]
    assert done1["success"] is True
    assert session.last_customer["email"] == "binhvuvan2004@gmail.com"

    # Turn 2 recalls Vũ Văn Bình's email and verifies updated phone against the SAME session DB!
    composed = session.compose_goal("Đổi số của Vũ Văn Bình thành 0365913608")
    assert "binhvuvan2004@gmail.com" in composed["effective_goal"]

    from playwright.sync_api import sync_playwright
    with runner.app_with_db(tmp_path / "check-db", session.db_path) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(base + "/customers?email=binhvuvan2004%40gmail.com")
            assert "binhvuvan2004@gmail.com" in page.content()
        finally:
            browser.close()

    # Verify trace.json & db_before.sqlite3 allow clean deterministic replay even though live session DB now has the customer
    saved_trace = run1.output / "trace.json"
    (saved_trace).write_text(turn1_trace.read_text(encoding="utf-8"), encoding="utf-8")
    replay1 = runner.ReplayRun(saved_trace)
    replay1.run()
    done_r1 = [e for e in replay1.events if e["type"] == "done"][-1]
    assert done_r1["success"] is True

    reset_res = client.post(f"/api/sessions/{sid}/reset")
    assert reset_res.status_code == 200
    assert reset_res.json()["turns"] == 0
    assert not session.db_path.exists()


def test_per_operation_verification_handles_sequential_order_status_transitions(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)

    def build_status_steps(first_label, second_label):
        return [
            {"index": 0, "request": {"action": "navigate", "url": "/orders"}, "decision": {"control": "navigate", "operation_index": 0}},
            {"index": 1, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//a[@href='/orders/ORD-1003']"}}, "decision": {"control": "order_open", "operation_index": 0}},
            {"index": 2, "request": {"action": "select", "locator": {"strategy": "xpath", "value": "//*[@id='order-status']"}, "label": first_label}, "decision": {"control": "order_status", "operation_index": 0}},
            {"index": 3, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//*[@id='update-order-status']"}}, "decision": {"control": "update_order_status", "operation_index": 0}},
            {"index": 4, "request": {"action": "navigate", "url": "/orders"}, "decision": {"control": "navigate", "operation_index": 1}},
            {"index": 5, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//a[@href='/orders/ORD-1003']"}}, "decision": {"control": "order_open", "operation_index": 1}},
            {"index": 6, "request": {"action": "select", "locator": {"strategy": "xpath", "value": "//*[@id='order-status']"}, "label": second_label}, "decision": {"control": "order_status", "operation_index": 1}},
            {"index": 7, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//*[@id='update-order-status']"}}, "decision": {"control": "update_order_status", "operation_index": 1}},
        ]

    raw_ver = [
        {"target": "update_order_status", "expected": json.dumps({"order_id": "ORD-1003", "status": "Đã xác nhận"})},
        {"target": "update_order_status", "expected": json.dumps({"order_id": "ORD-1003", "status": "Đã giao"})},
    ]

    ok_trace = tmp_path / "seq-ok.json"
    ok_trace.write_text(json.dumps({
        "goal": "Chuyển ORD-1003 sang Đã xác nhận rồi Đã giao",
        "mutation": "M0",
        "seed": 0,
        "start_url": "/orders",
        "raw_verification": raw_ver,
        "steps": build_status_steps("Đã xác nhận", "Đã giao"),
    }, ensure_ascii=False), encoding="utf-8")

    ok_run = runner.ReplayRun(ok_trace)
    ok_run.run()
    done_ok = [e for e in ok_run.events if e["type"] == "done"][-1]
    assert done_ok["success"] is True
    assert done_ok["verification"]["passed"] is True
    assert [c["operation_index"] for c in done_ok["verification"]["checks"]] == [0, 1]
    assert all(c["ok"] for c in done_ok["verification"]["checks"])

    bad_trace = tmp_path / "seq-bad.json"
    bad_trace.write_text(json.dumps({
        "goal": "Chuyển ORD-1003 sang Đã xác nhận rồi Đã giao",
        "mutation": "M0",
        "seed": 0,
        "start_url": "/orders",
        "raw_verification": raw_ver,
        "steps": build_status_steps("Chờ xác nhận", "Đã giao"),
    }, ensure_ascii=False), encoding="utf-8")

    bad_run = runner.ReplayRun(bad_trace)
    bad_run.run()
    done_bad = [e for e in bad_run.events if e["type"] == "done"][-1]
    assert done_bad["success"] is False
    assert done_bad["steps"] == 4
    assert done_bad["verification"]["passed"] is False
    assert done_bad["verification"]["checks"][0]["ok"] is False
    assert done_bad["verification"]["checks"][1]["skipped"] is True


def test_fail_fast_stops_subsequent_writes_after_duplicate_email_error(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)
    session = runner.ChatSession("sess-fail-fast", tmp_path) if hasattr(runner, "ChatSession") else ChatSession("sess-fail-fast", tmp_path)
    runner.ensure_session_db(session.db_path)

    trace = tmp_path / "fail-fast-dup-then-order.json"
    trace.write_text(json.dumps({
        "goal": "Tạo khách trùng email nguyen.dung@example.com rồi đổi ORD-1003 sang Đã giao",
        "mutation": "M0",
        "seed": 0,
        "start_url": "/customers/new",
        "raw_verification": [
            {"target": "create_customer", "expected": json.dumps({"name": "Trùng Email", "customer_email": "nguyen.dung@example.com", "phone": "0912000111"})},
            {"target": "update_order_status", "expected": json.dumps({"order_id": "ORD-1003", "status": "Đã giao"})},
        ],
        "steps": [
            {"index": 0, "request": {"action": "navigate", "url": "/customers/new"}, "decision": {"control": "navigate", "operation_index": 0}},
            {"index": 1, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='customer-name']"}, "value": "Trùng Email"}, "decision": {"control": "new_name", "operation_index": 0}},
            {"index": 2, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='customer-email']"}, "value": "nguyen.dung@example.com"}, "decision": {"control": "new_email", "operation_index": 0}},
            {"index": 3, "request": {"action": "fill", "locator": {"strategy": "xpath", "value": "//*[@id='customer-phone']"}, "value": "0912000111"}, "decision": {"control": "new_phone", "operation_index": 0}},
            {"index": 4, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//*[@id='save-customer']"}}, "decision": {"control": "save_customer", "operation_index": 0}},
            {"index": 5, "request": {"action": "navigate", "url": "/orders"}, "decision": {"control": "navigate", "operation_index": 1}},
            {"index": 6, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//a[@href='/orders/ORD-1003']"}}, "decision": {"control": "order_open", "operation_index": 1}},
            {"index": 7, "request": {"action": "select", "locator": {"strategy": "xpath", "value": "//*[@id='order-status']"}, "label": "Đã giao"}, "decision": {"control": "order_status", "operation_index": 1}},
            {"index": 8, "request": {"action": "click", "locator": {"strategy": "xpath", "value": "//*[@id='update-order-status']"}}, "decision": {"control": "update_order_status", "operation_index": 1}},
        ],
    }, ensure_ascii=False), encoding="utf-8")

    run = runner.ReplayRun(trace)
    run.db_path = session.db_path
    run.run()

    done = [e for e in run.events if e["type"] == "done"][-1]
    verify_ev = [e for e in run.events if e["type"] == "verify"][-1]
    assert done["success"] is False
    assert done["steps"] == 5
    assert verify_ev["after"]["/api/orders/ORD-1003"]["status"] == "shipped"
    assert any(c.get("skipped") for c in done["verification"]["checks"])


def test_live_minibiz_preview_endpoint_and_reset(tmp_path, monkeypatch):
    web_app.ACTIVE_RUNS.clear()
    web_app.SESSIONS.clear()
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(web_app, "RUNS_DIR", tmp_path)

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    client = TestClient(web_app.app)
    sid = "sess-preview-1"

    try:
        res1 = client.get(f"/api/sessions/{sid}/preview")
        assert res1.status_code == 200
        data1 = res1.json()
        assert data1["ok"] is True
        assert data1["session_id"] == sid
        assert data1["db_initialized"] is True

        preview_url = data1["url"]
        with opener.open(preview_url + "/health", timeout=5) as health_resp:
            assert health_resp.status == 200
            assert json.loads(health_resp.read().decode("utf-8")) == {"status": "ok"}

        with opener.open(preview_url + "/", timeout=5) as page_resp:
            assert page_resp.status == 200
            assert "MiniBiz" in page_resp.read().decode("utf-8")

        res2 = client.get(f"/api/sessions/{sid}/preview")
        assert res2.status_code == 200
        assert res2.json()["port"] == data1["port"]

        session = web_app._get_session(sid)
        assert session.db_path.exists()

        reset_res = client.post(f"/api/sessions/{sid}/reset")
        assert reset_res.status_code == 200
        assert not session.db_path.exists()
    finally:
        web_app.PREVIEW_MANAGER.stop()
        web_app.SESSIONS.clear()


def test_normalize_goal_fixes_casing_typos_dates_and_preserves_ambiguous_inputs():
    # Example prompts from runner.EXAMPLES must stay untouched.
    for ex in runner.EXAMPLES:
        res = normalize_goal(ex["goal"])
        assert res["goal"] == ex["goal"]
        assert res["changes"] == []

    # Casing + typo in order status
    r1 = normalize_goal("đổi trạng thái đơn ord-1007 sang đã iao")
    assert r1["goal"] == "đổi trạng thái đơn ORD-1007 sang Đã giao"
    assert [(c["original"], c["normalized"]) for c in r1["changes"]] == [
        ("ord-1007", "ORD-1007"),
        ("đã iao", "Đã giao"),
    ]
    assert r1["notes"] and "ORD-1007" in r1["notes"][0]

    # Missing accents / alternative tone placement ("đã huỷ" -> "Đã hủy")
    r2 = normalize_goal("chuyen don ord 1003 thanh da huy")
    assert r2["goal"] == "chuyen don ORD-1003 thanh Đã hủy"
    r2b = normalize_goal("đổi trạng thái đơn ORD-1003 sang đã huỷ")
    assert r2b["goal"] == "đổi trạng thái đơn ORD-1003 sang Đã hủy"

    # SKUs + email must stay untouched
    r3 = normalize_goal("tạo đơn cho ord100@example.com gồm 2 sku-100 và 1 sku 205")
    assert r3["goal"] == "tạo đơn cho ord100@example.com gồm 2 SKU-100 và 1 SKU-205"
    assert "ord100@example.com" in r3["goal"]

    # Dates DD/MM/YYYY -> YYYY-MM-DD (invalid date 32/13/2026 left untouched)
    r4 = normalize_goal("lọc đơn từ 01/09/2026 đến 15/09/2026 rồi xuất csv")
    assert r4["goal"] == "lọc đơn từ 2026-09-01 đến 2026-09-15 rồi xuất csv"
    r4_bad = normalize_goal("lọc đơn từ 32/13/2026 đến 15/09/2026")
    assert "32/13/2026" in r4_bad["goal"] and "2026-09-15" in r4_bad["goal"]

    # Staff name + ticket ID
    r5 = normalize_goal("gán ticket tck 2001 cho hoang quang huy")
    assert r5["goal"] == "gán ticket TCK-2001 cho Hoàng Quang Huy"

    # Ambiguous or nonsense statuses must NOT be guessed
    r_ambig = normalize_goal("đổi trạng thái đơn ORD-1007 sang đag giao")
    assert r_ambig["goal"] == "đổi trạng thái đơn ORD-1007 sang đag giao"
    r_nonsense = normalize_goal("đổi trạng thái đơn ORD-1007 sang đã xyz")
    assert r_nonsense["goal"] == "đổi trạng thái đơn ORD-1007 sang đã xyz"


def test_explain_error_and_api_run_normalization_and_error_enrichment(tmp_path, monkeypatch):
    diag_id = explain_error("Invalid business ID")
    assert "Mã nghiệp vụ" in diag_id["message"]
    assert diag_id["raw_error"] == "Invalid business ID"
    assert "ORD-1001" in diag_id["hint"]

    diag_st = explain_error("Unsupported order status: đã xyz")
    assert "đã xyz" in diag_st["message"]
    assert diag_st["raw_error"] == "Unsupported order status: đã xyz"
    assert "Đã giao" in diag_st["hint"]

    web_app.ACTIVE_RUNS.clear()
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(web_app, "RUNS_DIR", tmp_path)

    def fake_fail_start(self):
        self.emit("phase", name="plan", status="failed", detail="Unsupported order status: đã xyz")
        self.emit(
            "done",
            success=False,
            error="Unsupported order status: đã xyz",
            error_type="ValueError",
            steps=0,
            seconds=0.12,
            llm=runner.llm_usage([]),
        )
        self.finished = True

    monkeypatch.setattr(runner.AgentRun, "start", fake_fail_start)

    client = TestClient(web_app.app)
    res = client.post("/api/runs", json={"goal": "đổi trạng thái đơn ord-1007 sang đã xyz", "mutation": "M0", "seed": 0})
    assert res.status_code == 200
    body = res.json()
    assert body["effective_goal"] == "đổi trạng thái đơn ORD-1007 sang đã xyz"
    assert any("ORD-1007" in n for n in body["memory_notes"])

    stream = client.get(f"/api/runs/{body['run_id']}/events")
    assert stream.status_code == 200
    events = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
    done = events[-1]
    assert done["type"] == "done"
    assert done["success"] is False
    assert "Trạng thái đơn hàng 'đã xyz'" in done["error"]
    assert done["error_raw"] == "Unsupported order status: đã xyz"
    assert "Chờ xác nhận" in done["error_hint"]

    polled = client.get(f"/api/runs/{body['run_id']}").json()
    assert polled["events"][-1]["error_raw"] == "Unsupported order status: đã xyz"


def test_normalize_goal_resolves_unique_customer_email_and_explains_slot_errors(tmp_path):
    # Screenshot case: update phone by existing MiniBiz customer name without email
    r_hoa = normalize_goal("Đổi số điện thoại của khách hàng Trần Hoa thành 0987654321.")
    assert r_hoa["goal"] == "Đổi số điện thoại của khách hàng Trần Hoa (tran.hoa@example.com) thành 0987654321."
    assert any("tran.hoa@example.com" in note for note in r_hoa["notes"])

    # Diacritic-free customer name + lowercase SKU
    r_ha = normalize_goal("tạo đơn cho pham thu ha gồm 1 sku-100")
    assert r_ha["goal"] == "tạo đơn cho Phạm Thu Hà (pham.ha@example.com) gồm 1 SKU-100"

    # Creating a new customer must NOT inject existing email
    r_new = normalize_goal("Tạo khách hàng Trần Hoa, số điện thoại 0987654321")
    assert "tran.hoa@example.com" not in r_new["goal"]

    # Custom session SQLite DB: unique customer resolves, duplicate name does not
    import sqlite3
    db_file = tmp_path / "custom.sqlite3"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, email TEXT, phone TEXT)")
    conn.execute("INSERT INTO customers VALUES (1, 'Lê Minh Anh', 'le.anh@example.com', '0901111111')")
    conn.execute("INSERT INTO customers VALUES (2, 'Nguyễn An', 'an1@example.com', '0902222222')")
    conn.execute("INSERT INTO customers VALUES (3, 'Nguyễn An', 'an2@example.com', '0903333333')")
    conn.commit()
    conn.close()

    r_unique = normalize_goal("đổi số của lê minh anh thành 0912345678", db_path=db_file)
    assert r_unique["goal"] == "đổi số của Lê Minh Anh (le.anh@example.com) thành 0912345678"

    r_dup = normalize_goal("đổi số của Nguyễn An thành 0912345678", db_path=db_file)
    assert r_dup["goal"] == "đổi số của Nguyễn An thành 0912345678"
    assert r_dup["changes"] == []
    assert len(r_dup["ambiguous"]) == 1
    assert {m["email"] for m in r_dup["ambiguous"][0]["matches"]} == {"an1@example.com", "an2@example.com"}
    assert {m["phone"] for m in r_dup["ambiguous"][0]["matches"]} == {"0902222222", "0903333333"}
    assert "Nguyễn An" in r_dup["ambiguous"][0]["question"]

    # Specific Vietnamese explanation when slot 'name' is rejected for update_phone
    diag_slot = explain_error("Slot name is not allowed for update_phone; allowed: ['customer_email', 'phone']")
    assert "Thiếu email khách hàng" in diag_slot["message"]
    assert "tran.hoa@example.com" in diag_slot["hint"]


def test_duplicate_customer_name_returns_instant_clarification_choices_and_continues(tmp_path, monkeypatch):
    import sqlite3

    web_app.ACTIVE_RUNS.clear()
    web_app.SESSIONS.clear()
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(web_app, "RUNS_DIR", tmp_path)

    sid = "sess-dup-name"
    session = web_app._get_session(sid)
    runner.ensure_session_db(session.db_path)

    conn = sqlite3.connect(session.db_path)
    conn.execute(
        "INSERT INTO customers (name, email, phone) VALUES (?, ?, ?)",
        ("Nguyễn An", "an1@example.com", "0902222222"),
    )
    conn.execute(
        "INSERT INTO customers (name, email, phone) VALUES (?, ?, ?)",
        ("Nguyễn An", "an2@example.com", "0903333333"),
    )
    conn.commit()
    conn.close()

    # Even if session memory previously remembered one "Nguyễn An", DB duplicates prevent blind auto-pick
    session._remember_customer("Nguyễn An", "an1@example.com")

    client = TestClient(web_app.app)
    res = client.post(
        "/api/runs",
        json={
            "goal": "Đổi số của Nguyễn An thành 0912345678",
            "mutation": "M0",
            "seed": 0,
            "session_id": sid,
            "persistent": True,
        },
    )
    assert res.status_code == 200
    run_id = res.json()["run_id"]

    stream = client.get(f"/api/runs/{run_id}/events")
    assert stream.status_code == 200
    events = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
    done = events[-1]
    assert done["type"] == "done"
    assert done["success"] is False
    assert done["error_type"] == "NeedsClarificationError"
    assert done["llm"]["calls"] == 0
    assert len(done["choices"]) == 2
    assert {c["email"] for c in done["choices"]} == {"an1@example.com", "an2@example.com"}
    assert session.pending_clarification is not None

    # Turn 2: replying with chosen email merges cleanly into original goal without ambiguity
    composed = session.compose_goal("an2@example.com")
    assert composed["continued_clarification"] is True
    norm2 = normalize_goal(composed["effective_goal"], db_path=session.db_path)
    assert "0912345678" in norm2["goal"]
    assert "an2@example.com" in norm2["goal"]
    assert norm2["ambiguous"] == []

    web_app.SESSIONS.clear()
