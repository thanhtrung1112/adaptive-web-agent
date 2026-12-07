"""Run one natural-language request with the W7/W8 agent and stream every decision as events.

The runner reuses the frozen agent components unchanged:
planner (``w7.plan``) -> DOM snapshot + semantic ranking + target guard + LLM fallback
(``w8.agent._resolve_target``) -> recorded browser actions (``w8.harness.TraceSession``).
Each run starts its own MiniBiz server on a temporary database reset to ``seed_v1``.
"""

import base64
from collections import Counter
from contextlib import contextmanager
import csv
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

from app.mutations import COOKIE
from app.routes.orders import ORDER_STATUSES
from w6.freeze import ROOT, digest
from w8.harness import TARGET, TraceSession

MUTATIONS = ("M0", "W5_ID", "W5_TEXT", "W5_STRUCTURE", "W5_COMBINED")
RUNS_DIR = ROOT / "runs" / "web-chat"
MAX_EVENTS = 2000
_DB_INIT_LOCK = threading.Lock()

# GPT-4.1 mini standard prices (USD per million tokens), same rate card as w9.run.
PRICE_INPUT, PRICE_CACHED, PRICE_OUTPUT = 0.40, 0.10, 1.60

EXAMPLES = (
    {"id": "T003", "module": "CRM", "title": "Cập nhật số điện thoại", "start_url": "/customers",
     "goal": "Đổi số điện thoại của khách hàng Nguyễn Văn Dũng (nguyen.dung@example.com) thành 0987654321."},
    {"id": "T004", "module": "Order", "title": "Tạo đơn nhiều sản phẩm", "start_url": "/orders",
     "goal": "Tạo đơn hàng cho khách hàng Phạm Thu Hà (pham.ha@example.com) gồm 2 sản phẩm SKU-100 số lượng 1 và SKU-205 số lượng 3."},
    {"id": "T005", "module": "Order", "title": "Cập nhật trạng thái đơn", "start_url": "/orders",
     "goal": "Chuyển trạng thái đơn hàng ORD-1003 sang 'Đã giao'."},
    {"id": "T006", "module": "Order", "title": "Lọc & xuất CSV đơn hàng", "start_url": "/orders",
     "goal": "Lọc các đơn hàng từ ngày 2026-09-01 đến 2026-09-15 rồi xuất danh sách ra file CSV."},
    {"id": "T008", "module": "Support", "title": "Gán nhân viên ticket", "start_url": "/tickets",
     "goal": "Gán ticket TCK-2001 cho nhân viên Hoàng Quang Huy."},
    {"id": "T009", "module": "Support", "title": "Đóng ticket kèm ghi chú", "start_url": "/tickets",
     "goal": "Đóng ticket TCK-2002 và ghi chú 'Đã hoàn tiền cho khách'."},
    {"id": "T039", "module": "Chuỗi", "title": "Khách mới → Đơn → Ticket", "start_url": "/customers",
     "goal": "Tạo khách hàng Trần Minh Tú, email minh.tu.w8@example.com, số điện thoại 0911300039. Tạo cho khách vừa tạo 1 đơn gồm 2 SKU-205 rồi mở ticket Xác nhận đơn đầu tiên cho đơn vừa tạo."},
)

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
ORDER_ID = re.compile(r"\bORD-\d+\b")
TICKET_ID = re.compile(r"\bTCK-\d+\b")


def start_url_for(goal):
    """Pick the module page a human would open first; the planner still decides every step."""
    text = goal.casefold()
    if re.search(r"(khách|email|@)", text) and not re.match(r"\s*(tạo (đơn|ticket)|chuyển|cập nhật trạng|lọc|xuất|đóng|gán)", text):
        return "/customers"
    if "ticket" in text or "tck-" in text or "gán" in text:
        return "/tickets"
    if "đơn" in text or "ord-" in text or "sku" in text or "csv" in text or "lọc" in text:
        return "/orders"
    return "/customers"


def api_paths(goal, final_path=""):
    """Business records the request is about, read back from MiniBiz's own API (the oracle)."""
    paths = []
    for email in dict.fromkeys(EMAIL.findall(goal)):
        email = email.rstrip(".")
        paths += [f"/api/customers?email={quote(email)}", f"/api/orders?customer_email={quote(email)}",
                  f"/api/tickets?customer_email={quote(email)}"]
    for order in dict.fromkeys(ORDER_ID.findall(goal)):
        paths += [f"/api/orders/{order}", f"/api/tickets?order_id={order}"]
    for ticket in dict.fromkeys(TICKET_ID.findall(goal)):
        paths.append(f"/api/tickets/{ticket}")
    match = re.fullmatch(r"/(orders|tickets)/((?:ORD|TCK)-\d+)", final_path or "")
    if match:
        paths.append(f"/api/{match.group(1)}/{match.group(2)}")
        if match.group(1) == "orders":
            paths.append(f"/api/tickets?order_id={match.group(2)}")
    return list(dict.fromkeys(paths))


def fetch_api(base, paths):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    result = {}
    for path in paths:
        try:
            with opener.open(base + path, timeout=5) as response:
                result[path] = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            result[path] = {"_status": exc.code}
        except Exception as exc:  # pragma: no cover - diagnostic only
            result[path] = {"_error": type(exc).__name__}
    return result


def _normalize_order_status(value):
    text = str(value or "").strip()
    lowered = text.casefold()
    for code, label in ORDER_STATUSES.items():
        if lowered in (code.casefold(), label.casefold()):
            return code
    return lowered


def _resolve_verification_specs(raw_specs, bindings=None):
    bindings = bindings or {}
    specs = []
    for item in raw_specs or ():
        if isinstance(item, dict) and "kind" in item and isinstance(item.get("expected"), dict):
            kind = item["kind"]
            raw_expected = item["expected"]
        else:
            kind = item.get("target")
            raw_expected = item.get("expected", "{}")
        expected = json.loads(raw_expected) if isinstance(raw_expected, str) else dict(raw_expected or {})
        resolved = {}
        for key, value in expected.items():
            if isinstance(value, str) and value in bindings:
                resolved[key] = bindings[value]
            else:
                resolved[key] = value
        specs.append({"kind": kind, "expected": resolved})
    return specs


def api_paths_for_verification(specs):
    paths = []
    for spec in specs or ():
        exp = spec.get("expected") or {}
        email = str(exp.get("customer_email") or "").strip().lower()
        if email and not email.startswith("$"):
            paths.extend([
                f"/api/customers?email={quote(email)}",
                f"/api/orders?customer_email={quote(email)}",
                f"/api/tickets?customer_email={quote(email)}",
            ])
        order_id = str(exp.get("order_id") or "").strip()
        if order_id and not order_id.startswith("$"):
            paths.extend([f"/api/orders/{order_id}", f"/api/tickets?order_id={order_id}"])
        ticket_id = str(exp.get("ticket_id") or "").strip()
        if ticket_id and not ticket_id.startswith("$"):
            paths.append(f"/api/tickets/{ticket_id}")
        date_from = str(exp.get("date_from") or "").strip()
        date_to = str(exp.get("date_to") or "").strip()
        if date_from and date_to and not date_from.startswith("$") and not date_to.startswith("$"):
            paths.append(f"/api/orders?from={quote(date_from)}&to={quote(date_to)}")
    return list(dict.fromkeys(paths))


def _page_error_text(page):
    try:
        texts = page.locator(".error, [role='alert']").all_inner_texts()
        return " | ".join(t.strip() for t in texts if t and t.strip())
    except Exception:
        return ""


def _attach_http_error_tracker(page, base):
    http_errors = []

    def on_response(response):
        url = response.url
        if not url.startswith(base + "/") or response.status < 400:
            return
        path = urlsplit(url).path
        if path.startswith("/static/") or path == "/favicon.ico":
            return
        http_errors.append({"status": response.status, "method": response.request.method, "path": path})

    page.on("response", on_response)
    return http_errors


def _make_context_get(context, base):
    def fetch_get(path):
        response = context.request.get(base + path, max_redirects=0)
        if not response.ok:
            raise ValueError(f"API {path}: HTTP {response.status}")
        return response.json()

    return fetch_get


def _check_single_spec(spec, *, before, fetch_get, download_path, bindings):
    kind = spec.get("kind")
    exp = spec.get("expected") or {}

    if kind == "find_customer":
        email = str(exp.get("customer_email") or "").strip().lower()
        session_info = fetch_get("/api/session/last_viewed_customer")
        viewed_email = str(session_info.get("email") or "").strip().lower()
        ok = bool(session_info.get("viewed")) and viewed_email == email
        return {"kind": kind, "ok": ok,
                "detail": f"Đã mở đúng hồ sơ khách {email}" if ok
                else f"Phiên chưa ghi nhận mở khách {email} (hiện tại: {viewed_email or 'chưa xem'})"}, None

    if kind == "create_customer":
        email = str(exp.get("customer_email") or "").strip().lower()
        path = f"/api/customers?email={quote(email)}"
        prior_count = (before.get(path) or {}).get("count", 0)
        if prior_count > 0:
            return {"kind": kind, "ok": False,
                    "detail": f"Email {email} đã tồn tại trước khi chạy — không tạo được khách mới."}, None
        data = fetch_get(path)
        rows = data.get("customers", [])
        if data.get("count") != 1 or len(rows) != 1:
            return {"kind": kind, "ok": False, "detail": f"Không tìm thấy khách hàng mới {email} trong API."}, None
        row = rows[0]
        ok = (row.get("name") == str(exp.get("name") or "").strip()
              and str(row.get("email") or "").lower() == email
              and row.get("phone") == str(exp.get("phone") or "").strip())
        return {"kind": kind, "ok": ok,
                "detail": f"Đã tạo mới khách {email}" if ok
                else f"Dữ liệu khách {email} không khớp yêu cầu."}, None

    if kind == "update_phone":
        email = str(exp.get("customer_email") or "").strip().lower()
        want_phone = str(exp.get("phone") or "").strip()
        data = fetch_get(f"/api/customers?email={quote(email)}")
        rows = data.get("customers", [])
        got_phone = rows[0].get("phone") if len(rows) == 1 else None
        ok = data.get("count") == 1 and got_phone == want_phone
        return {"kind": kind, "ok": ok,
                "detail": f"Đã đổi SĐT {email} → {want_phone}" if ok
                else f"SĐT hiện tại của {email} là {got_phone!r} (cần {want_phone!r})."}, None

    if kind == "create_order":
        email = str(exp.get("customer_email") or "").strip().lower()
        if email.startswith("$"):
            return {"kind": kind, "ok": False, "detail": f"Chưa resolve được khách hàng ({email})."}, None
        path = f"/api/orders?customer_email={quote(email)}"
        before_ids = {o["id"] for o in (before.get(path) or {}).get("orders", [])}
        data = fetch_get(path)
        new_orders = [o for o in data.get("orders", []) if o["id"] not in before_ids]
        bound_order = (bindings or {}).get("$last_order")
        if bound_order:
            prioritized = [o for o in new_orders if o["id"] == bound_order]
            if prioritized:
                new_orders = prioritized
        want_items = Counter((i["sku"], int(i["quantity"])) for i in exp.get("items", []))
        matched = next((o for o in new_orders
                        if Counter((i["sku"], int(i["qty"])) for i in o.get("items", [])) == want_items), None)
        ok = matched is not None
        return {"kind": kind, "ok": ok,
                "detail": f"Đã tạo đơn mới {matched['id']} cho {email}" if ok
                else f"Không thấy đơn mới khớp sản phẩm cho {email}."}, None

    if kind == "update_order_status":
        order_id = str(exp.get("order_id") or "").strip()
        want_status = _normalize_order_status(exp.get("status"))
        data = fetch_get(f"/api/orders/{order_id}")
        got_status = data.get("status")
        ok = got_status == want_status
        return {"kind": kind, "ok": ok,
                "detail": f"Trạng thái {order_id} đã chuyển sang {got_status}" if ok
                else f"Trạng thái {order_id} là {got_status!r} (cần {want_status!r})."}, None

    if kind == "export_orders_csv":
        if not download_path or not Path(download_path).is_file():
            return {"kind": kind, "ok": False, "detail": "Không có file CSV được tải về."}, None
        path = Path(download_path)
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames or not ({"id", "order_id"} & set(reader.fieldnames)):
                return {"kind": kind, "ok": False, "detail": "File CSV thiếu cột mã đơn hàng."}, None
            rows = list(reader)
        got = Counter(r.get("id") or r.get("order_id") for r in rows)
        api = fetch_get(f"/api/orders?from={quote(str(exp.get('date_from') or ''))}&to={quote(str(exp.get('date_to') or ''))}")
        want = Counter(o["id"] for o in api.get("orders", []))
        ok = got == want
        csv_summary = {
            "filename": path.name,
            "row_count": len(rows),
            "order_ids": sorted(got.elements()),
            "sha256_lf": digest(path),
            "matched": ok,
        }
        return {"kind": kind, "ok": ok,
                "detail": f"CSV {path.name} khớp {len(rows)} đơn ({', '.join(sorted(got)) or 'rỗng'})" if ok
                else f"CSV có đơn {sorted(got.elements())} nhưng API trả {sorted(want.elements())}."}, csv_summary

    if kind == "create_ticket":
        order_id = str(exp.get("order_id") or "").strip()
        if order_id.startswith("$"):
            return {"kind": kind, "ok": False, "detail": f"Chưa resolve được đơn hàng ({order_id})."}, None
        want_subject = str(exp.get("subject") or "").strip()
        path = f"/api/tickets?order_id={order_id}"
        before_ids = {t["id"] for t in (before.get(path) or {}).get("tickets", [])}
        data = fetch_get(path)
        new_tickets = [t for t in data.get("tickets", []) if t["id"] not in before_ids]
        matched = next((t for t in new_tickets if t.get("order_id") == order_id and t.get("subject") == want_subject), None)
        ok = matched is not None
        return {"kind": kind, "ok": ok,
                "detail": f"Đã tạo ticket {matched['id']} gắn {order_id}" if ok
                else f"Không thấy ticket mới cho {order_id} khớp tiêu đề yêu cầu."}, None

    if kind == "assign_ticket":
        ticket_id = str(exp.get("ticket_id") or "").strip()
        want_assignee = str(exp.get("assignee") or "").strip()
        data = fetch_get(f"/api/tickets/{ticket_id}")
        ok = data.get("assignee_name") == want_assignee and data.get("status") in ("in_progress", "closed")
        return {"kind": kind, "ok": ok,
                "detail": f"Ticket {ticket_id} đã gán cho {want_assignee}" if ok
                else f"Ticket {ticket_id} chưa được gán đúng cho {want_assignee} (hiện tại: {data.get('assignee_name')!r}, status={data.get('status')!r})."}, None

    if kind == "close_ticket":
        ticket_id = str(exp.get("ticket_id") or "").strip()
        want_note = str(exp.get("note") or "").strip()
        data = fetch_get(f"/api/tickets/{ticket_id}")
        ok = data.get("status") == "closed" and data.get("note") == want_note
        return {"kind": kind, "ok": ok,
                "detail": f"Ticket {ticket_id} đã đóng kèm ghi chú" if ok
                else f"Ticket {ticket_id} chưa đóng đúng (status={data.get('status')!r}, note={data.get('note')!r})."}, None

    return {"kind": str(kind), "ok": False, "detail": f"Không hỗ trợ kiểm chứng nghiệp vụ: {kind}."}, None


def _verify_operation_step(spec, *, op_index, op_before, context_get, download_path, bindings):
    """Evaluate one planned operation immediately after its final step completes."""
    try:
        check, maybe_csv = _check_single_spec(
            spec,
            before=op_before,
            fetch_get=context_get,
            download_path=download_path,
            bindings=bindings,
        )
    except Exception as exc:
        check = {"kind": str(spec.get("kind") or "unknown"), "ok": False, "detail": str(exc)}
        maybe_csv = None
    return {**check, "operation_index": op_index}, maybe_csv


def verify_business_outcome(specs, *, before, fetch_get, download_path=None,
                            http_errors=None, page_error="", bindings=None,
                            precomputed_checks=None, precomputed_csv=None):
    """Verify HTTP responses, MiniBiz business API state, and optional CSV download."""
    checks = []
    errors = list(http_errors or [])
    if errors:
        formatted = "; ".join(f"HTTP {e['status']} tại {e['method']} {e['path']}" for e in errors)
        if page_error:
            formatted = f"{formatted} — {page_error}"
        checks.append({"kind": "http_status", "ok": False, "detail": formatted})

    if precomputed_checks:
        checks.extend(precomputed_checks)

    csv_summary = precomputed_csv
    for spec in specs or ():
        try:
            check, maybe_csv = _check_single_spec(
                spec, before=before, fetch_get=fetch_get, download_path=download_path, bindings=bindings
            )
        except Exception as exc:
            check = {"kind": str(spec.get("kind") or "unknown"), "ok": False, "detail": str(exc)}
            maybe_csv = None
        checks.append(check)
        if maybe_csv is not None:
            csv_summary = maybe_csv

    if not checks:
        checks.append({"kind": "http_status", "ok": True, "detail": "Không phát hiện lỗi HTTP (>= 400)."})

    failed = [c["detail"] for c in checks if not c["ok"]]
    passed = not errors and all(c["ok"] for c in checks)
    message = "; ".join(failed) if failed else "Đạt kiểm chứng nghiệp vụ & API Oracle"
    return {
        "passed": passed,
        "checks": checks,
        "http_errors": errors,
        "page_error": page_error or None,
        "csv": csv_summary,
        "message": message,
    }


def llm_usage(calls):
    totals = {"calls": len(calls), "errors": 0, "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0,
              "usd": 0.0, "seconds": 0.0, "model": None}
    for call in calls:
        totals["errors"] += call.get("status") != "completed"
        totals["seconds"] += call.get("seconds") or 0.0
        totals["model"] = call.get("returned_model") or totals["model"]
        usage = call.get("usage") or {}
        inp, out = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
        totals["input_tokens"] += inp
        totals["cached_tokens"] += cached
        totals["output_tokens"] += out
        totals["usd"] += ((inp - cached) * PRICE_INPUT + cached * PRICE_CACHED + out * PRICE_OUTPUT) / 1_000_000
    totals["usd"] = round(totals["usd"], 7)
    totals["seconds"] = round(totals["seconds"], 3)
    return totals


SUPPORTED_SCOPE = (
    "tìm/tạo/sửa khách hàng, tạo đơn, cập nhật trạng thái đơn, lọc & xuất CSV, tạo/gán/đóng ticket"
)

GUARD_REASON_VI = {
    "destructive_mismatch": "chặn thao tác nhầm vào nút phá hủy/xóa/đóng ngoài ý muốn",
    "forbidden_negative_context": "vi phạm mệnh đề loại trừ ('không ...') trong yêu cầu",
    "tag_mismatch": "sai loại thẻ HTML điều khiển",
    "type_mismatch": "sai kiểu nút/ô nhập (ví dụ button vs submit)",
    "context_mismatch": "ngữ cảnh phần tử không khớp yêu cầu",
    "different_recorded_destination": "đích liên kết/form không khớp bản ghi mục tiêu",
    "insufficient_evidence": "thiếu thông tin định danh ngữ nghĩa cho phần tử",
    "no_candidates": "không tìm thấy phần tử phù hợp trên trang",
    "low_score": "độ tin cậy ngữ nghĩa quá thấp",
    "low_margin": "có nhiều phần tử gần giống nhau, không đủ phân biệt",
}


def friendly_error(exc):
    text = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    if "missing_api_key" in text:
        return "Chưa cấu hình OPENAI_API_KEY trong tệp .env nên Planner không thể phân tích yêu cầu."
    if "clarification" in text or "does not support" in text:
        return f"Planner chưa hỗ trợ hoặc cần làm rõ yêu cầu này (phạm vi 9 nghiệp vụ: {SUPPORTED_SCOPE})."
    if "abstained" in text or "guard_rejected" in text:
        reason = text.split(":", 1)[-1].strip()
        detail = GUARD_REASON_VI.get(reason, reason)
        return f"Agent dừng an toàn bởi Target Guard ({reason}: {detail})."
    return text


def explain_planner_stop(planned):
    """Build a specific, human-readable explanation when the planner stops before execution."""
    plan = (planned or {}).get("plan") or {}
    status = plan.get("status")
    questions = [str(q).strip() for q in (plan.get("questions") or []) if str(q).strip()]
    entities = plan.get("entities") or []
    extracted = [
        f"{item['name']} = {item['value']}"
        for item in entities
        if isinstance(item, dict) and item.get("name") and item.get("value") is not None
    ]
    if status == "needs_clarification" or questions:
        detail_q = "; ".join(questions) if questions else "Cần bổ sung thêm tham số còn thiếu."
        return {
            "error_type": "NeedsClarificationError",
            "stop_reason": "needs_clarification",
            "summary": "Thiếu thông tin bắt buộc",
            "message": f"Agent dừng an toàn vì thiếu thông tin bắt buộc (không tự bịa dữ liệu): {detail_q}",
            "questions": questions,
            "extracted": extracted,
        }
    if status == "unsupported":
        return {
            "error_type": "UnsupportedRequestError",
            "stop_reason": "unsupported",
            "summary": "Yêu cầu ngoài phạm vi MiniBiz",
            "message": f"Yêu cầu nằm ngoài 9 nghiệp vụ MiniBiz được hỗ trợ ({SUPPORTED_SCOPE}).",
            "questions": [],
            "extracted": extracted,
        }
    return {
        "error_type": "PlannerStopError",
        "stop_reason": str(status or "empty_plan"),
        "summary": "Không lập được kế hoạch thực thi",
        "message": f"Planner chưa lập được bước thực thi hợp lệ (trạng thái: {status}).",
        "questions": questions,
        "extracted": extracted,
    }


def ensure_session_db(db_path):
    """Initialize a persistent session SQLite file with seed_v1 if it does not exist yet."""
    target = Path(db_path)
    if target.exists():
        return target
    from app import db as app_db
    from app.seed import reset_database

    with _DB_INIT_LOCK:
        if target.exists():
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        original = app_db.DB_PATH
        try:
            app_db.DB_PATH = target
            reset_database()
        finally:
            app_db.DB_PATH = original
    return target


@contextmanager
def app_with_db(out, db_path=None):
    """Run MiniBiz either against an isolated reset DB or a persistent session SQLite file."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if db_path is None:
        from dom_snapshot.run import isolated_app

        with isolated_app(out) as base:
            yield base
        return

    ensure_session_db(db_path)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with (out / "server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT,
            env={**os.environ, "MINIBIZ_DB_PATH": str(db_path)},
            stdout=log,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Server failed; see server.log")
                try:
                    with opener.open(base + "/health", timeout=0.5) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Server startup timeout")
            yield base
        finally:
            if os.name == "nt" and server.poll() is None:
                subprocess.run(
                    ["taskkill", "/PID", str(server.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            if server.poll() is None:
                server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


class AgentRun:
    """A single agent execution whose events are consumed by the SSE endpoint."""

    def __init__(
        self,
        goal,
        mutation="M0",
        seed=0,
        headed=False,
        slow_mo=0,
        start_url=None,
        *,
        display_goal=None,
        session=None,
        memory_notes=None,
        db_path=None,
    ):
        if mutation not in MUTATIONS:
            raise ValueError("Unsupported mutation")
        self.id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.goal = goal.strip()
        self.display_goal = (display_goal or goal).strip()
        self.mutation = mutation
        self.seed = int(seed) if mutation != "M0" else 0
        self.headed = bool(headed)
        self.slow_mo = int(slow_mo)
        self.start_url = start_url or start_url_for(self.goal)
        self.output = RUNS_DIR / self.id
        self.events = []
        self.finished = False
        self.condition = threading.Condition()
        self.client = None
        self.page = None
        self.session = session
        self.memory_notes = list(memory_notes or [])
        self.db_path = Path(db_path) if db_path else None
        self.is_replay = False
        self._last_verification_ctx = {}

    # ---------------------------------------------------------------- events
    def emit(self, kind, **data):
        event = {"seq": len(self.events), "type": kind, "t": round(time.time(), 3), **data}
        with self.condition:
            if len(self.events) < MAX_EVENTS:
                self.events.append(event)
            self.condition.notify_all()
        return event

    def screenshot(self):
        try:
            data = self.page.screenshot(type="jpeg", quality=62, full_page=False)
            return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
        except Exception:
            return None

    def location(self):
        try:
            parts = urlsplit(self.page.url)
            return parts.path + (("?" + parts.query) if parts.query else "")
        except Exception:
            return ""

    def usage(self):
        return llm_usage(self.client.calls) if self.client else llm_usage([])

    # ------------------------------------------------------------- execution
    def start(self):
        thread = threading.Thread(target=self.run, name=f"agent-run-{self.id}", daemon=True)
        thread.start()
        return thread

    def run(self):
        from playwright.sync_api import sync_playwright

        started = time.perf_counter()
        result = {"success": False}
        self.output.mkdir(parents=True, exist_ok=True)
        active_db = self.db_path
        if self.is_replay:
            snapshot_db = getattr(self, "source_dir", self.output) / "db_before.sqlite3"
            if snapshot_db.is_file():
                active_db = self.output / "replay_db.sqlite3"
                shutil.copy2(snapshot_db, active_db)
        elif active_db is not None:
            ensure_session_db(active_db)
            shutil.copy2(active_db, self.output / "db_before.sqlite3")

        self.emit(
            "run_started",
            goal=self.goal,
            display_goal=self.display_goal,
            memory_notes=self.memory_notes,
            persistent=bool(active_db),
            mutation=self.mutation,
            seed=self.seed,
            headed=self.headed,
            start_url=self.start_url,
        )
        try:
            boot_detail = (
                "Dùng DB phiên liên tục (đang giữ dữ liệu)"
                if active_db and not self.is_replay
                else (
                    "Khởi động MiniBiz từ snapshot tiền lượt chạy"
                    if active_db and self.is_replay
                    else "Khởi động MiniBiz riêng, reset database về seed_v1"
                )
            )
            self.emit("phase", name="boot", status="active", detail=boot_detail)
            with app_with_db(self.output, active_db) as base, sync_playwright() as pw:
                browser = pw.chromium.launch(headless=not self.headed,
                                             slow_mo=self.slow_mo if self.headed else 0)
                try:
                    self.emit("phase", name="boot", status="done", detail=f"Chromium {browser.version}")
                    before = fetch_api(base, api_paths(self.goal))
                    result = self.execute(browser, base, before)
                finally:
                    browser.close()
        except Exception as exc:
            result.update(success=False, error=friendly_error(exc), error_type=type(exc).__name__)
            (self.output / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        finally:
            if self.client is not None:
                self.client.close()
            if self.session is not None and not self.is_replay:
                self.session.record_outcome(
                    raw_goal=self.display_goal,
                    effective_goal=self.goal,
                    result=result,
                    **self._last_verification_ctx,
                )
                result["session_memory"] = self.session.summary()
            result.update(seconds=round(time.perf_counter() - started, 3), llm=self.usage(), run_id=self.id)
            self.emit("done", **result)
            with self.condition:
                self.finished = True
                self.condition.notify_all()

    def execute(self, browser, base, before):
        from llm.client import Config, StructuredClient
        from planner.core import make_request
        from w7.plan import plan_with_client
        from w7.planner_adapter import bind_step
        from w8.agent import _capture_order_binding, _capture_ticket_binding, _resolve_target

        run = self
        case = {"task_id": "WEB", "mutation": self.mutation, "mutation_seed": self.seed}

        class LiveSession(TraceSession):
            """TraceSession that also streams screenshots and decisions to the console."""

            def act(self, request, *, decision=None, expected=None):
                index = len(self.steps)
                run.emit("step_start", index=index, request=request, decision=decision)
                if request["action"] != "navigate":
                    run.focus(request, index)
                try:
                    step = super().act(request, decision=decision, expected=expected)
                except Exception as exc:
                    run.emit("step_error", index=index, error=friendly_error(exc),
                             screenshot=run.screenshot(), url=run.location())
                    raise
                if request["action"] != "navigate":
                    try:
                        self.page.wait_for_load_state("load", timeout=3000)
                    except Exception:
                        pass
                run.emit("step_done", index=index, request=request, decision=decision, target=step.get("target"),
                         seconds=step.get("seconds"), url=run.location(), screenshot=run.screenshot(),
                         llm=run.usage())
                return step

        context = browser.new_context(accept_downloads=True, viewport={"width": 1280, "height": 800})
        try:
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/")
                          else route.abort())
            context.add_cookies([{"name": COOKIE, "value": f"{self.mutation}:{self.seed}", "url": base}])
            self.page = context.new_page()
            self.page.set_default_timeout(7000)
            http_errors = _attach_http_error_tracker(self.page, base)
            session = LiveSession(self.page, base, self.output, case, 40)

            # 1. Planner -------------------------------------------------------
            self.emit("phase", name="plan", status="active", detail="GPT-4.1 mini phân tích yêu cầu thành kế hoạch")
            self.client = StructuredClient(
                Config.from_env(max_requests=40, max_output_tokens=1024, max_reserved_output_tokens=40960),
                audit_path=self.output / "llm-calls.jsonl")
            request = make_request(self.goal, self.start_url, 40)
            planned = plan_with_client(request, self.client)
            steps = planned["semantic_steps"]
            raw_verification = planned["plan"].get("verification", [])
            extra_before_paths = [p for p in api_paths_for_verification(_resolve_verification_specs(raw_verification))
                                  if p not in before]
            if extra_before_paths:
                before.update(fetch_api(base, extra_before_paths))
            self.emit("plan", status=planned["plan"]["status"], intent=planned.get("intent"),
                      workflow=planned.get("workflow", {}).get("name") if isinstance(planned.get("workflow"), dict) else None,
                      questions=planned["plan"].get("questions", []),
                      entities=planned["plan"].get("entities", []),
                      steps=[{"index": s["index"], "action": s["action"], "target": s["target"], "value": s["value"],
                              "url": s["url"], "control": s["context"].get("control"),
                              "binding": s.get("requires_binding", [])} for s in steps],
                      llm=self.usage())
            if planned["plan"]["status"] != "ready" or not steps:
                info = explain_planner_stop(planned)
                self.emit("phase", name="plan", status="failed", detail=info["summary"])
                return {
                    "success": False,
                    "error": info["message"],
                    "error_type": info["error_type"],
                    "stop_reason": info["stop_reason"],
                    "questions": info["questions"],
                    "extracted": info["extracted"],
                    "steps": 0,
                    "final_url": self.location(),
                    "can_replay": False,
                }
            self.emit("phase", name="plan", status="done", detail=f"{len(steps)} bước ngữ nghĩa")

            # 2. Execute every semantic step ---------------------------------
            self.emit("phase", name="execute", status="active", detail="Định vị phần tử trên DOM hiện tại và thao tác")
            context_get = _make_context_get(context, base)
            op_before = dict(before)
            op_checks = []
            op_csv = None
            verified_ops = set()
            halted_after_op = None
            bindings = {}
            pending_customer_email = None
            for index, raw_step in enumerate(steps):
                step = bind_step(raw_step, bindings) if raw_step.get("requires_binding") else raw_step
                op_idx = step.get("context", {}).get("operation_index")
                next_op = steps[index + 1].get("context", {}).get("operation_index") if index + 1 < len(steps) else None
                if step["action"] == "navigate":
                    session.act({"action": "navigate", "url": step["url"]},
                                decision={"source": "planner", "control": "navigate", "operation_index": op_idx})
                    op_csv, op_failed = self._checkpoint_op_if_boundary(
                        base, session, raw_verification, op_idx, next_op,
                        context_get, op_before, op_checks, op_csv, verified_ops, bindings, http_errors,
                    )
                    if op_failed:
                        halted_after_op = op_idx
                        break
                    continue
                self.emit("resolving", index=len(session.steps), plan_index=index, target=step["target"],
                          control=step.get("context", {}).get("control"), action=step["action"])
                try:
                    xpath, decision = _resolve_target(session.page, session.base, step, self.client, index)
                except Exception as exc:
                    self.emit("step_error", index=len(session.steps), error=friendly_error(exc),
                              screenshot=self.screenshot(), url=self.location(), llm=self.usage())
                    raise
                action = step["action"]
                action_request = {"action": action, "locator": {"strategy": "xpath", "value": xpath}}
                if action == "fill":
                    action_request["value"] = str(step["value"])
                    if step.get("context", {}).get("control") == "new_email":
                        pending_customer_email = str(step["value"])
                elif action == "select":
                    option = session.page.locator("xpath=" + xpath).evaluate(
                        """(control, target) => {
                            const t = String(target).toLowerCase();
                            const matches = [...control.options].filter(option =>
                                !option.matches(':disabled') &&
                                (option.value === target || option.label === target ||
                                 option.label.toLowerCase() === t ||
                                 option.label.split(' — ').includes(target)));
                            return matches.length === 1 ? matches[0].label : null;
                        }""", str(step["value"]))
                    if not option:
                        raise ValueError("The requested select option must be unique")
                    action_request["label"] = option
                elif action not in ("click", "download"):
                    raise ValueError("Unsupported agent action: " + str(action))
                control = step.get("context", {}).get("control")
                decision.update(control=control, target_text=step["target"], operation_index=op_idx)
                session.act(action_request, decision=decision)
                if control == "save_customer" and pending_customer_email:
                    if urlsplit(session.page.url).path != "/customers/new":
                        bindings["$last_customer"] = pending_customer_email
                        self.emit("binding", name="$last_customer", value=bindings["$last_customer"])
                    elif any("$last_customer" in s.get("requires_binding", []) for s in steps[index + 1:]):
                        err = _page_error_text(session.page)
                        raise ValueError("Không tạo được khách hàng mới" + (f": {err}" if err else ""))
                    pending_customer_email = None
                elif control == "save_order":
                    bindings["$last_order"] = _capture_order_binding(session.page)
                    self.emit("binding", name="$last_order", value=bindings["$last_order"])
                elif control == "save_ticket":
                    if re.fullmatch(r"/tickets/(TCK-\d+)", urlsplit(session.page.url).path):
                        bindings["$last_ticket"] = _capture_ticket_binding(session.page)
                        self.emit("binding", name="$last_ticket", value=bindings["$last_ticket"])
                    elif any("$last_ticket" in s.get("requires_binding", []) for s in steps[index + 1:]):
                        _capture_ticket_binding(session.page)
                op_csv, op_failed = self._checkpoint_op_if_boundary(
                    base, session, raw_verification, op_idx, next_op,
                    context_get, op_before, op_checks, op_csv, verified_ops, bindings, http_errors,
                )
                if op_failed:
                    halted_after_op = op_idx
                    break
            if halted_after_op is not None:
                self.emit("phase", name="execute", status="failed",
                          detail=f"Dừng sớm sau nghiệp vụ #{halted_after_op + 1} do kiểm chứng thất bại ({len(session.steps)} thao tác)")
            else:
                self.emit("phase", name="execute", status="done", detail=f"{len(session.steps)} thao tác đã thực thi")

            # 3. Verify through MiniBiz API, HTTP status & CSV ---------------
            self.emit("phase", name="verify", status="active", detail="Đối chiếu trạng thái nghiệp vụ qua API & HTTP")
            resolved_specs = _resolve_verification_specs(raw_verification, bindings)
            return self._complete_verification(
                context, base, session, before, raw_verification, resolved_specs,
                http_errors, bindings, replay=False,
                precomputed_checks=op_checks, precomputed_csv=op_csv, verified_ops=verified_ops,
                halted_after_op=halted_after_op,
            )
        finally:
            context.close()

    def _checkpoint_op_if_boundary(
        self, base, session, raw_specs, op_idx, next_op,
        context_get, op_before, op_checks, op_csv, verified_ops, bindings, http_errors=None,
    ):
        if (
            op_idx is None
            or next_op == op_idx
            or not raw_specs
            or not 0 <= op_idx < len(raw_specs)
            or op_idx in verified_ops
        ):
            return op_csv, False
        spec_k = _resolve_verification_specs([raw_specs[op_idx]], bindings)[0]
        check_k, maybe_csv = _verify_operation_step(
            spec_k,
            op_index=op_idx,
            op_before=op_before,
            context_get=context_get,
            download_path=session.download,
            bindings=bindings,
        )
        op_checks.append(check_k)
        verified_ops.add(op_idx)
        refresh_paths = api_paths_for_verification([spec_k])
        if refresh_paths:
            op_before.update(fetch_api(base, refresh_paths))
        op_failed = (not check_k["ok"]) or bool(http_errors)
        return (maybe_csv or op_csv), op_failed

    def _complete_verification(self, context, base, session, before, raw_verification, resolved_specs,
                               http_errors, bindings, *, replay=False,
                               precomputed_checks=None, precomputed_csv=None, verified_ops=None,
                               halted_after_op=None):
        final_path = urlsplit(self.page.url).path
        after_paths = list(dict.fromkeys(
            api_paths(self.goal, final_path) + api_paths_for_verification(resolved_specs)
        ))
        after = fetch_api(base, after_paths)
        context_get = _make_context_get(context, base)
        if any(spec.get("kind") == "find_customer" for spec in resolved_specs):
            try:
                after["/api/session/last_viewed_customer"] = context_get("/api/session/last_viewed_customer")
            except Exception:
                pass
        extra_checks = list(precomputed_checks or [])
        if halted_after_op is not None:
            for i, spec in enumerate(resolved_specs):
                if i not in (verified_ops or set()):
                    extra_checks.append({
                        "kind": str(spec.get("kind") or "unknown"),
                        "operation_index": i,
                        "ok": True,
                        "skipped": True,
                        "detail": f"Bỏ qua chưa thực thi do nghiệp vụ #{halted_after_op + 1} đã thất bại.",
                    })
            remaining_specs = []
        else:
            remaining_specs = [
                spec for i, spec in enumerate(resolved_specs)
                if i not in (verified_ops or set())
            ]
        verification = verify_business_outcome(
            remaining_specs,
            before=before,
            fetch_get=context_get,
            download_path=session.download,
            http_errors=http_errors,
            page_error=_page_error_text(self.page),
            bindings=bindings,
            precomputed_checks=extra_checks,
            precomputed_csv=precomputed_csv,
        )
        self._last_verification_ctx = {
            "resolved_specs": resolved_specs,
            "bindings": dict(bindings or {}),
            "after": after,
        }
        self.emit("verify", before=before, after=after, final_url=self.location(), verification=verification)
        if not replay:
            (self.output / "trace.json").write_text(json.dumps(
                {"goal": self.goal, "effective_goal": self.goal, "display_goal": self.display_goal,
                 "mutation": self.mutation, "seed": self.seed,
                 "start_url": self.start_url, "verified": verification["passed"],
                 "has_db_snapshot": (self.output / "db_before.sqlite3").is_file(),
                 "raw_verification": raw_verification, "verification": resolved_specs,
                 "steps": session.steps},
                ensure_ascii=False, indent=2), encoding="utf-8")
        if verification["passed"]:
            detail = "Replay đạt kiểm chứng nghiệp vụ (0 token LLM)" if replay else verification["message"]
            self.emit("phase", name="verify", status="done", detail=detail)
            result = {"success": True, "steps": len(session.steps), "final_url": self.location(),
                      "screenshot": self.screenshot(), "verification": verification, "can_replay": not replay}
        else:
            self.emit("phase", name="verify", status="failed", detail=verification["message"])
            result = {"success": False, "error": verification["message"], "error_type": "BusinessVerificationError",
                      "steps": len(session.steps), "final_url": self.location(),
                      "screenshot": self.screenshot(), "verification": verification, "can_replay": False}
        if replay:
            result["replay"] = True
        return result

    def focus(self, request, index):
        """Outline the element the agent is about to use, capture it, then remove the outline."""
        try:
            locator = self.page.locator("xpath=" + request["locator"]["value"])
            if locator.count() != 1:
                return
            locator.scroll_into_view_if_needed(timeout=2000)
            locator.evaluate("""el => { el.dataset.agentOutline = el.style.outline || '';
                el.dataset.agentShadow = el.style.boxShadow || '';
                el.style.outline = '3px solid #8b5cf6'; el.style.outlineOffset = '3px';
                el.style.boxShadow = '0 0 0 6px rgba(139,92,246,.25)'; }""")
            target = locator.evaluate(TARGET)
            self.emit("step_focus", index=index, target=target, screenshot=self.screenshot(), url=self.location())
            locator.evaluate("""el => { el.style.outline = el.dataset.agentOutline; el.style.outlineOffset = '';
                el.style.boxShadow = el.dataset.agentShadow; delete el.dataset.agentOutline;
                delete el.dataset.agentShadow; }""")
        except Exception:
            pass


class ReplayRun(AgentRun):
    """Deterministically replay a recorded web_chat trace on a fresh seed_v1 DB with 0 LLM calls."""

    def __init__(self, source_trace_path, headed=False, slow_mo=0):
        trace_file = Path(source_trace_path)
        saved = json.loads(trace_file.read_text(encoding="utf-8"))
        super().__init__(
            goal=saved.get("effective_goal") or saved["goal"],
            mutation=saved["mutation"],
            seed=saved["seed"],
            headed=headed,
            slow_mo=slow_mo,
            start_url=saved.get("start_url"),
            display_goal=saved.get("display_goal") or saved["goal"],
        )
        self.source_dir = trace_file.parent
        self.recorded_steps = saved["steps"]
        self.raw_verification = saved.get("raw_verification")
        self.saved_verification = saved.get("verification", [])
        self.is_replay = True

    def execute(self, browser, base, before):
        from w8.agent import _capture_order_binding, _capture_ticket_binding

        run = self
        case = {"task_id": "REPLAY", "mutation": self.mutation, "mutation_seed": self.seed}

        class LiveReplaySession(TraceSession):
            def act(self, request, *, decision=None, expected=None):
                index = len(self.steps)
                run.emit("step_start", index=index, request=request, decision=decision)
                if request["action"] != "navigate":
                    run.focus(request, index)
                try:
                    step = super().act(request, decision=decision, expected=expected)
                except Exception as exc:
                    run.emit("step_error", index=index, error=friendly_error(exc),
                             screenshot=run.screenshot(), url=run.location())
                    raise
                if request["action"] != "navigate":
                    try:
                        self.page.wait_for_load_state("load", timeout=3000)
                    except Exception:
                        pass
                run.emit("step_done", index=index, request=request, decision=decision, target=step.get("target"),
                         seconds=step.get("seconds"), url=run.location(), screenshot=run.screenshot(),
                         llm=run.usage())
                return step

        context = browser.new_context(accept_downloads=True, viewport={"width": 1280, "height": 800})
        try:
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/")
                          else route.abort())
            context.add_cookies([{"name": COOKIE, "value": f"{self.mutation}:{self.seed}", "url": base}])
            self.page = context.new_page()
            self.page.set_default_timeout(7000)
            http_errors = _attach_http_error_tracker(self.page, base)
            session = LiveReplaySession(self.page, base, self.output, case, max(40, len(self.recorded_steps) + 1))

            seed_specs = _resolve_verification_specs(
                self.raw_verification if self.raw_verification is not None else self.saved_verification
            )
            extra_before_paths = [p for p in api_paths_for_verification(seed_specs) if p not in before]
            if extra_before_paths:
                before.update(fetch_api(base, extra_before_paths))

            self.emit("phase", name="plan", status="done", detail="Replay tất định (0 gọi LLM)")
            self.emit("plan", status="replay", intent=None, workflow="deterministic_replay",
                      steps=[{"index": s["index"], "action": s["request"]["action"],
                              "target": (s.get("decision") or {}).get("target_text") or s["request"].get("url", ""),
                              "value": s["request"].get("value") or s["request"].get("label", ""),
                              "url": s["request"].get("url", ""),
                              "control": (s.get("decision") or {}).get("control"), "binding": []}
                             for s in self.recorded_steps],
                      llm=self.usage())

            self.emit("phase", name="execute", status="active",
                      detail=f"Phát lại {len(self.recorded_steps)} thao tác đã ghi và kiểm tra checkpoint")
            source_specs = self.raw_verification if self.raw_verification is not None else self.saved_verification
            context_get = _make_context_get(context, base)
            op_before = dict(before)
            op_checks = []
            op_csv = None
            verified_ops = set()
            halted_after_op = None
            bindings = {}
            pending_customer_email = None
            for step_i, recorded in enumerate(self.recorded_steps):
                decision = {**(recorded.get("decision") or {}), "source": "replay"}
                control = decision.get("control")
                op_idx = decision.get("operation_index")
                next_op = (
                    (self.recorded_steps[step_i + 1].get("decision") or {}).get("operation_index")
                    if step_i + 1 < len(self.recorded_steps)
                    else None
                )
                if recorded["request"]["action"] == "fill" and control == "new_email":
                    pending_customer_email = recorded["request"].get("value")
                session.act(
                    recorded["request"],
                    decision=decision,
                    expected=recorded if ("before_url" in recorded and "target" in recorded) else None,
                )
                if control == "save_customer" and pending_customer_email:
                    if urlsplit(session.page.url).path != "/customers/new":
                        bindings["$last_customer"] = pending_customer_email
                    pending_customer_email = None
                elif control == "save_order" and re.fullmatch(r"/orders/(ORD-\d+)", urlsplit(session.page.url).path):
                    bindings["$last_order"] = _capture_order_binding(session.page)
                elif control == "save_ticket" and re.fullmatch(r"/tickets/(TCK-\d+)", urlsplit(session.page.url).path):
                    bindings["$last_ticket"] = _capture_ticket_binding(session.page)
                op_csv, op_failed = self._checkpoint_op_if_boundary(
                    base, session, source_specs, op_idx, next_op,
                    context_get, op_before, op_checks, op_csv, verified_ops, bindings, http_errors,
                )
                if op_failed:
                    halted_after_op = op_idx
                    break
            if halted_after_op is not None:
                self.emit("phase", name="execute", status="failed",
                          detail=f"Dừng sớm sau nghiệp vụ #{halted_after_op + 1} do kiểm chứng thất bại ({len(session.steps)} thao tác)")
            else:
                self.emit("phase", name="execute", status="done", detail=f"{len(session.steps)} thao tác khớp 100%")

            self.emit("phase", name="verify", status="active", detail="Đối chiếu lại trạng thái nghiệp vụ qua API & HTTP")
            resolved_specs = _resolve_verification_specs(source_specs, bindings)
            return self._complete_verification(
                context, base, session, before, source_specs, resolved_specs,
                http_errors, bindings, replay=True,
                precomputed_checks=op_checks, precomputed_csv=op_csv, verified_ops=verified_ops,
                halted_after_op=halted_after_op,
            )
        finally:
            context.close()
