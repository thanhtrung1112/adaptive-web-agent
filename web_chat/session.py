"""Multi-turn conversation memory and persistent session DB state for Web Chat Studio."""

from pathlib import Path
import re
import unicodedata

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
ORDER_RE = re.compile(r"\bORD-\d+\b")
TICKET_RE = re.compile(r"\bTCK-\d+\b")

ACTION_START_RE = re.compile(
    r"^\s*(?:tạo|thêm|tìm|xem|đổi|sửa|cập\s+nhật|chuyển|lọc|xuất|gán|đóng)\b",
    re.IGNORECASE,
)

CUSTOMER_REF_RE = re.compile(
    r"\b(?:khách(?:\s+hàng)?\s+(?:vừa\s+tạo|này|đó|trên)|người\s+vừa\s+tạo)\b",
    re.IGNORECASE,
)
ORDER_REF_RE = re.compile(
    r"\bđơn(?:\s+hàng)?\s+(?:vừa\s+tạo|này|đó|trên)\b",
    re.IGNORECASE,
)
TICKET_REF_RE = re.compile(
    r"\bticket\s+(?:vừa\s+tạo|này|đó|trên)\b",
    re.IGNORECASE,
)


def _norm_name(text):
    collapsed = " ".join(str(text or "").strip().lower().split()).replace("đ", "d")
    normalized = unicodedata.normalize("NFKD", collapsed)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _looks_like_new_command(text):
    stripped = str(text or "").strip()
    return bool(ACTION_START_RE.match(stripped) and len(stripped.split()) >= 4)


class ChatSession:
    """Tracks multi-turn dialogue state, remembered entities, and persistent MiniBiz SQLite path."""

    def __init__(self, session_id, sessions_dir):
        self.session_id = session_id
        self.db_path = Path(sessions_dir) / f"{session_id}.sqlite3"
        self.history = []
        self.customers_by_name = {}
        self.last_customer = None
        self.last_order = None
        self.last_ticket = None
        self.pending_clarification = None

    def compose_goal(self, user_message, *, force_new=False):
        raw = str(user_message or "").strip()
        notes = []
        continued = False

        if self.pending_clarification and not force_new and not _looks_like_new_command(raw):
            goal = f"{self.pending_clarification['goal']}. Thông tin bổ sung: {raw}"
            continued = True
            notes.append("Nối tiếp yêu cầu đang chờ bổ sung thông tin")
        else:
            goal = raw

        if (
            self.last_customer
            and not EMAIL_RE.search(goal)
            and not re.search(r"\b(?:tạo|thêm)\s+(?:mới\s+)?khách", goal, re.IGNORECASE)
            and CUSTOMER_REF_RE.search(goal)
        ):
            goal = CUSTOMER_REF_RE.sub(f"khách hàng {self.last_customer['email']}", goal, count=1)
            notes.append(f"Nhớ từ phiên: khách trước → {self.last_customer['email']}")

        if (
            self.last_order
            and not ORDER_RE.search(goal)
            and not re.search(r"\b(?:tạo|thêm)\s+(?:mới\s+)?đơn", goal, re.IGNORECASE)
            and ORDER_REF_RE.search(goal)
        ):
            goal = ORDER_REF_RE.sub(f"đơn hàng {self.last_order}", goal, count=1)
            notes.append(f"Nhớ từ phiên: đơn trước → {self.last_order}")

        if (
            self.last_ticket
            and not TICKET_RE.search(goal)
            and not re.search(r"\b(?:tạo|mở|thêm)\s+(?:mới\s+)?ticket", goal, re.IGNORECASE)
            and TICKET_REF_RE.search(goal)
        ):
            goal = TICKET_REF_RE.sub(f"ticket {self.last_ticket}", goal, count=1)
            notes.append(f"Nhớ từ phiên: ticket trước → {self.last_ticket}")

        if not EMAIL_RE.search(goal) and self.customers_by_name:
            from web_chat.normalizer import has_duplicate_customer_name

            norm_goal = _norm_name(goal)
            for norm_name in sorted(self.customers_by_name, key=len, reverse=True):
                if re.search(r"(?:^|\W)" + re.escape(norm_name) + r"(?:$|\W)", norm_goal):
                    entry = self.customers_by_name[norm_name]
                    if self.db_path.is_file() and has_duplicate_customer_name(entry["name"], self.db_path):
                        continue
                    goal = f"{goal} ({entry['email']})"
                    notes.append(f"Nhớ từ phiên: {entry['name']} → {entry['email']}")
                    break

        return {"effective_goal": goal, "notes": notes, "continued_clarification": continued}

    def record_outcome(
        self,
        *,
        raw_goal,
        effective_goal,
        result,
        resolved_specs=None,
        bindings=None,
        after=None,
    ):
        if result.get("error_type") == "NeedsClarificationError":
            self.pending_clarification = {
                "goal": effective_goal,
                "questions": list(result.get("questions") or []),
            }
            return

        self.pending_clarification = None
        if not result.get("success"):
            return

        bindings = bindings or {}
        after = after or {}

        for spec in resolved_specs or ():
            exp = spec.get("expected") or {}
            email = str(exp.get("customer_email") or "").strip().lower()
            name = str(exp.get("name") or "").strip()
            if email and not email.startswith("$"):
                if name:
                    self._remember_customer(name, email)
                else:
                    self.last_customer = {"name": (self.last_customer or {}).get("name") or email, "email": email}
            order_id = str(exp.get("order_id") or "").strip()
            if order_id and not order_id.startswith("$"):
                self.last_order = order_id
            ticket_id = str(exp.get("ticket_id") or "").strip()
            if ticket_id and not ticket_id.startswith("$"):
                self.last_ticket = ticket_id

        if "$last_customer" in bindings:
            email = str(bindings["$last_customer"]).strip().lower()
            if email:
                current_name = (self.last_customer or {}).get("name") or email
                self.last_customer = {"name": current_name, "email": email}
        if "$last_order" in bindings:
            self.last_order = str(bindings["$last_order"]).strip()
        if "$last_ticket" in bindings:
            self.last_ticket = str(bindings["$last_ticket"]).strip()

        for path, payload in after.items():
            if not isinstance(payload, dict):
                continue
            if path.startswith("/api/customers") and payload.get("customers"):
                row = payload["customers"][0]
                self._remember_customer(row.get("name"), row.get("email"))
            elif path.startswith("/api/orders/") and str(payload.get("id", "")).startswith("ORD-"):
                self.last_order = payload["id"]
            elif path.startswith("/api/tickets/") and str(payload.get("id", "")).startswith("TCK-"):
                self.last_ticket = payload["id"]

        self.history.append({
            "raw_goal": raw_goal,
            "effective_goal": effective_goal,
            "final_url": result.get("final_url"),
            "steps": result.get("steps", 0),
        })

    def _remember_customer(self, name, email):
        clean_email = str(email or "").strip().lower()
        clean_name = str(name or "").strip()
        if not clean_email:
            return
        display_name = clean_name or clean_email
        if clean_name:
            self.customers_by_name[_norm_name(clean_name)] = {"name": clean_name, "email": clean_email}
        self.last_customer = {"name": display_name, "email": clean_email}

    def reset(self):
        self.history.clear()
        self.customers_by_name.clear()
        self.last_customer = None
        self.last_order = None
        self.last_ticket = None
        self.pending_clarification = None
        for suffix in ("", "-wal", "-shm"):
            target = Path(str(self.db_path) + suffix)
            if target.exists():
                target.unlink()

    def summary(self):
        return {
            "session_id": self.session_id,
            "turns": len(self.history),
            "customers": list(self.customers_by_name.values()),
            "last_customer": self.last_customer,
            "last_order": self.last_order,
            "last_ticket": self.last_ticket,
            "has_pending_clarification": self.pending_clarification is not None,
            "db_initialized": self.db_path.exists(),
        }
