"""Safe input normalization and Vietnamese error diagnostics for Web Chat Studio."""

from collections import defaultdict
from datetime import date
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

from w6.freeze import ROOT

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
BUSINESS_ID_RE = re.compile(r"(?<![\w@])(ord|tck|sku)\s*[-–—_]?\s*(\d{2,6})(?![\w@])", re.IGNORECASE)
ISO_SLASH_DATE_RE = re.compile(r"(?<!\d)(20\d{2})[/.](\d{1,2})[/.](\d{1,2})(?!\d)")
DMY_DATE_RE = re.compile(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](20\d{2})(?!\d)")

CANONICAL_STATUSES = (
    "Chờ xác nhận",
    "Đã xác nhận",
    "Đang giao",
    "Đã giao",
    "Đã hủy",
)

ENGLISH_STATUS_MAP = {
    "pending": "Chờ xác nhận",
    "confirmed": "Đã xác nhận",
    "shipped": "Đang giao",
    "delivered": "Đã giao",
    "cancelled": "Đã hủy",
}

VALID_EXACT_STATUSES = {s.casefold() for s in CANONICAL_STATUSES} | set(ENGLISH_STATUS_MAP)

STATUS_CUE_RE = re.compile(
    r"(?P<prefix>\b(?:sang|thành|thanh|về|ve|là|la|to|rồi|roi)\s+|:\s*)"
    r"(?P<quote>['\"“”]?)"
    r"(?P<val>[^.,;\n'\"“”]+?)"
    r"(?P=quote)"
    r"(?=$|[.,;\n]|\s+(?:rồi|roi|và|va|sau\s+đó|sau\s+do|nhé|nhe|nha|giúp|giup|đi|di|cho|của|cua)\b)",
    re.IGNORECASE,
)

STAFF_NAMES = ("Hoàng Quang Huy", "Nguyễn Mai Lan")
STOP_WORDS = {"cho", "nhan", "vien", "nv", "va", "voi", "ticket", "tck", "gan", "xu", "ly", "nguoi"}


def _strip_diacritics(text: str) -> str:
    collapsed = " ".join(str(text or "").strip().lower().replace("đ", "d").split())
    normalized = unicodedata.normalize("NFKD", collapsed)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, 1):
        curr = [i]
        for j, ch_b in enumerate(b, 1):
            cost = 0 if ch_a == ch_b else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _normalize_business_ids(text: str, changes: list[dict]) -> str:
    def repl(match: re.Match) -> str:
        orig = match.group(0)
        normalized = f"{match.group(1).upper()}-{match.group(2)}"
        if orig != normalized:
            changes.append({"kind": "business_id", "original": orig, "normalized": normalized})
        return normalized

    return BUSINESS_ID_RE.sub(repl, text)


def _normalize_dates(text: str, changes: list[dict]) -> str:
    def repl_ymd(match: re.Match) -> str:
        year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
        try:
            iso = date(year, month, day).isoformat()
        except ValueError:
            return match.group(0)
        orig = match.group(0)
        if orig != iso:
            changes.append({"kind": "date", "original": orig, "normalized": iso})
        return iso

    def repl_dmy(match: re.Match) -> str:
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        try:
            iso = date(year, month, day).isoformat()
        except ValueError:
            return match.group(0)
        orig = match.group(0)
        if orig != iso:
            changes.append({"kind": "date", "original": orig, "normalized": iso})
        return iso

    out = ISO_SLASH_DATE_RE.sub(repl_ymd, text)
    return DMY_DATE_RE.sub(repl_dmy, out)


def _match_order_status(raw_val: str) -> str | None:
    cleaned = raw_val.strip()
    if not cleaned or cleaned.casefold() in VALID_EXACT_STATUSES:
        return None

    stripped = _strip_diacritics(cleaned)
    if len(stripped) < 4:
        return None

    stripped_map = {_strip_diacritics(canon): canon for canon in CANONICAL_STATUSES}
    if stripped in stripped_map:
        return stripped_map[stripped]

    candidates = [(s_key, canon) for s_key, canon in stripped_map.items()]
    candidates.extend((eng, canon) for eng, canon in ENGLISH_STATUS_MAP.items())

    scored = []
    for key, canon in candidates:
        sim = SequenceMatcher(None, stripped, key).ratio()
        dist = _levenshtein(stripped, key)
        scored.append((sim, -dist, key, canon, dist))

    # Deduplicate by canonical status, keeping the strongest match per canonical label.
    best_by_canon = {}
    for sim, neg_dist, key, canon, dist in scored:
        prev = best_by_canon.get(canon)
        if prev is None or (sim, neg_dist) > (prev[0], prev[1]):
            best_by_canon[canon] = (sim, neg_dist, key, canon, dist)

    ranked = sorted(best_by_canon.values(), reverse=True)
    best_sim, _, best_key, best_canon, best_dist = ranked[0]
    second_sim, _, _, _, second_dist = ranked[1]

    acceptable = (best_dist <= 2 and best_sim >= 0.72) or (
        len(best_key) >= 10 and best_dist <= 3 and best_sim >= 0.75
    )
    unambiguous = (best_sim - second_sim) >= 0.08 or best_dist < second_dist
    if acceptable and unambiguous:
        return best_canon
    return None


def _is_order_status_context(text: str) -> bool:
    stripped = _strip_diacritics(text)
    if "trang thai" in stripped or "status" in stripped:
        return True
    has_order = bool(re.search(r"\b(?:don|ord-)", stripped))
    has_transition = bool(re.search(r"\b(?:chuyen|doi|cap nhat|sang|thanh)\b", stripped))
    return has_order and has_transition


def _normalize_order_statuses(text: str, changes: list[dict]) -> str:
    if not _is_order_status_context(text):
        return text

    def repl(match: re.Match) -> str:
        raw_val = match.group("val")
        matched = _match_order_status(raw_val)
        if not matched:
            return match.group(0)
        trimmed = raw_val.strip()
        if trimmed != matched:
            changes.append({"kind": "order_status", "original": trimmed, "normalized": matched})
        quote = match.group("quote")
        return f"{match.group('prefix')}{quote}{matched}{quote}"

    return STATUS_CUE_RE.sub(repl, text)


def _normalize_staff_names(text: str, changes: list[dict]) -> str:
    stripped_goal = _strip_diacritics(text)
    if not any(kw in stripped_goal for kw in ("ticket", "tck", "gan", "nhan vien")):
        return text

    # Match 3 consecutive word tokens in the input and compare against known 3-word staff names.
    token_matches = list(re.finditer(r"\b[^\W\d_]+\b", text, re.UNICODE))
    if len(token_matches) < 3:
        return text

    staff_stripped = [(_strip_diacritics(name), name) for name in STAFF_NAMES]
    replacements = []
    idx = 0
    while idx <= len(token_matches) - 3:
        span_start = token_matches[idx].start()
        span_end = token_matches[idx + 2].end()
        raw_span = text[span_start:span_end]
        raw_tokens = [_strip_diacritics(token_matches[idx + k].group(0)) for k in range(3)]
        if any(tok in STOP_WORDS for tok in raw_tokens):
            idx += 1
            continue
        joined = " ".join(raw_tokens)
        matched_name = None
        for s_name, canon in staff_stripped:
            if joined == s_name:
                matched_name = canon
                break
            sim = SequenceMatcher(None, joined, s_name).ratio()
            dist = _levenshtein(joined, s_name)
            if dist <= 2 and sim >= 0.85:
                matched_name = canon
                break
        if matched_name and raw_span != matched_name:
            replacements.append((span_start, span_end, raw_span, matched_name))
            idx += 3
            continue
        idx += 1

    if not replacements:
        return text

    out = text
    for start, end, orig, canon in reversed(replacements):
        out = out[:start] + canon + out[end:]
        changes.append({"kind": "staff_name", "original": orig, "normalized": canon})
    # Preserve left-to-right change ordering
    return out


def _load_customers(db_path: Path | None = None) -> list[dict]:
    if db_path is not None:
        target = Path(db_path)
        if target.is_file():
            conn = None
            try:
                uri = f"file:{target.resolve()}?mode=ro"
                conn = sqlite3.connect(uri, uri=True)
                rows = conn.execute("SELECT name, email, phone FROM customers").fetchall()
                return [
                    {"name": str(name), "email": str(email), "phone": str(phone or "")}
                    for name, email, phone in rows
                    if name and email
                ]
            except sqlite3.Error:
                pass
            finally:
                if conn is not None:
                    conn.close()

    seed_path = ROOT / "data" / "seed_v1.json"
    if not seed_path.is_file():
        return []
    data = json.loads(seed_path.read_text(encoding="utf-8"))
    return [
        {"name": str(c["name"]), "email": str(c["email"]), "phone": str(c.get("phone") or "")}
        for c in data.get("customers", [])
        if c.get("name") and c.get("email")
    ]


def has_duplicate_customer_name(name: str, db_path: Path | None = None) -> bool:
    """Return True if ``db_path`` has 2 or more customers matching ``name``."""
    target_norm = _strip_diacritics(name)
    if not target_norm or db_path is None or not Path(db_path).is_file():
        return False
    count = sum(1 for row in _load_customers(db_path) if _strip_diacritics(row["name"]) == target_norm)
    return count >= 2


def _resolve_customer_email(
    text: str,
    changes: list[dict],
    ambiguous: list[dict],
    db_path: Path | None = None,
) -> str:
    if EMAIL_RE.search(text):
        return text

    stripped = _strip_diacritics(text)
    if re.search(r"\b(?:tao|them)\s+(?:moi\s+|them\s+)?khach\b", stripped):
        return text
    if not re.search(
        r"\b(?:tim|xem|tra cuu|doi|sua|cap nhat|tao don|them don|dat don|dat hang|so dien thoai|sdt|phone|khach)\b",
        stripped,
    ):
        return text

    by_norm: dict[str, list[dict]] = defaultdict(list)
    for row in _load_customers(db_path):
        norm = _strip_diacritics(row["name"])
        if norm:
            by_norm[norm].append({
                "name": row["name"].strip(),
                "email": row["email"].strip(),
                "phone": row["phone"].strip(),
            })

    if not by_norm:
        return text

    token_matches = list(re.finditer(r"\b[^\W\d_]+\b", text, re.UNICODE))
    if not token_matches:
        return text

    norm_tokens = [_strip_diacritics(m.group(0)) for m in token_matches]
    candidates = sorted(by_norm.items(), key=lambda item: len(item[0]), reverse=True)

    for norm_name, entries in candidates:
        name_parts = norm_name.split()
        span_len = len(name_parts)
        if span_len == 0 or span_len > len(norm_tokens):
            continue
        for idx in range(len(norm_tokens) - span_len + 1):
            if norm_tokens[idx : idx + span_len] == name_parts:
                span_start = token_matches[idx].start()
                span_end = token_matches[idx + span_len - 1].end()
                raw_span = text[span_start:span_end]
                if len(entries) == 1:
                    canon_name = entries[0]["name"]
                    email = entries[0]["email"]
                    replacement = f"{canon_name} ({email})"
                    changes.append(
                        {
                            "kind": "customer_lookup",
                            "original": raw_span,
                            "normalized": replacement,
                            "email": email,
                        }
                    )
                    return text[:span_start] + replacement + text[span_end:]
                ambiguous.append(
                    {
                        "kind": "ambiguous_customer",
                        "query_name": raw_span,
                        "matches": [
                            {"name": e["name"], "email": e["email"], "phone": e["phone"]}
                            for e in entries
                        ],
                        "question": (
                            f"Tìm thấy {len(entries)} khách hàng cùng tên '{raw_span}' trong MiniBiz. "
                            "Bạn muốn thao tác với khách hàng nào?"
                        ),
                    }
                )
                return text

    return text


def normalize_goal(text: str, *, db_path: Path | None = None) -> dict:
    """Safely normalize casing, date format, customer names, and unambiguous typos."""
    raw = str(text or "").strip()
    if not raw:
        return {"goal": raw, "changes": [], "notes": [], "ambiguous": []}

    changes: list[dict] = []
    ambiguous: list[dict] = []
    goal = _normalize_business_ids(raw, changes)
    goal = _normalize_dates(goal, changes)
    goal = _normalize_order_statuses(goal, changes)
    goal = _normalize_staff_names(goal, changes)
    goal = _resolve_customer_email(goal, changes, ambiguous, db_path=db_path)

    notes = []
    other_changes = [c for c in changes if c["kind"] != "customer_lookup"]
    lookup_changes = [c for c in changes if c["kind"] == "customer_lookup"]
    if other_changes:
        summary = " · ".join(f"{c['original']} → {c['normalized']}" for c in other_changes)
        notes.append(f"Tự chuẩn hóa: {summary}")
    for c in lookup_changes:
        notes.append(f"Nhận diện khách hàng MiniBiz: {c['original']} → {c['email']}")
    return {"goal": goal, "changes": changes, "notes": notes, "ambiguous": ambiguous}


def explain_error(error: str, error_type: str | None = None) -> dict:
    """Translate raw validation/planner errors into clear Vietnamese messages and hints."""
    raw = str(error or "").strip()
    if not raw:
        return {"message": "Đã xảy ra lỗi khi xử lý yêu cầu.", "raw_error": "", "hint": None}

    if raw == "Invalid business ID" or "Invalid business ID" in raw:
        return {
            "message": "Mã nghiệp vụ không đúng định dạng.",
            "raw_error": raw,
            "hint": "Mã đơn hàng phải có dạng ORD-1001, mã ticket dạng TCK-2001 và mã sản phẩm dạng SKU-100 (viết hoa có dấu gạch nối).",
        }

    status_match = re.match(r"^Unsupported order status:\s*(.+)$", raw)
    if status_match:
        val = status_match.group(1).strip()
        return {
            "message": f"Trạng thái đơn hàng '{val}' không hợp lệ hoặc bị gõ thiếu/nhầm chữ.",
            "raw_error": raw,
            "hint": "5 trạng thái hợp lệ: Chờ xác nhận, Đã xác nhận, Đang giao, Đã giao, Đã hủy.",
        }

    if "Date must use YYYY-MM-DD" in raw:
        return {
            "message": "Định dạng ngày tháng chưa hợp lệ.",
            "raw_error": raw,
            "hint": "Dùng dạng YYYY-MM-DD (ví dụ: 2026-09-01) hoặc DD/MM/YYYY (ví dụ: 01/09/2026).",
        }

    if "Customer email is invalid" in raw:
        return {
            "message": "Địa chỉ email khách hàng không đúng định dạng.",
            "raw_error": raw,
            "hint": "Kiểm tra lại địa chỉ email đầy đủ (ví dụ: nguyen.dung@example.com).",
        }

    if "Slot value was invented or changed" in raw or "Slot source is not an exact goal span" in raw:
        return {
            "message": "AI không khớp được chính xác giá trị từ câu lệnh bạn nhập (có thể do viết tắt hoặc lỗi chính tả).",
            "raw_error": raw,
            "hint": "Viết rõ tên/mã/trạng thái đầy đủ (ví dụ: ORD-1007, SKU-100, Đã giao, nguyen.dung@example.com).",
        }

    if "Item source must contain exactly its SKU" in raw or "Quantity not supported by item source" in raw:
        return {
            "message": "Thông tin mã sản phẩm (SKU) hoặc số lượng chưa rõ ràng.",
            "raw_error": raw,
            "hint": "Ghi rõ từng sản phẩm theo dạng: SKU-100 số lượng 2.",
        }

    if "Duplicate SKU" in raw:
        return {
            "message": "Mã sản phẩm SKU bị trùng trong cùng đơn hàng.",
            "raw_error": raw,
            "hint": "Gộp số lượng của cùng một mã SKU thành một dòng duy nhất (ví dụ: 3 SKU-100).",
        }

    slot_match = re.match(r"^Slot\s+(\w+)\s+is not allowed for\s+(\w+);\s*allowed:\s*(.+)$", raw)
    if slot_match:
        slot_name, op_name, allowed_raw = slot_match.group(1), slot_match.group(2), slot_match.group(3)
        if slot_name == "name" and "customer_email" in allowed_raw:
            return {
                "message": (
                    "Thiếu email khách hàng — nghiệp vụ này cần email để định danh khách hàng "
                    "thay vì chỉ dùng họ tên (không tìm thấy khách hàng khớp duy nhất trong MiniBiz)."
                ),
                "raw_error": raw,
                "hint": "Hãy bổ sung email khách hàng vào câu lệnh (ví dụ: tran.hoa@example.com) hoặc tạo khách hàng trước.",
            }
        slot_labels = {
            "customer_email": "email khách hàng",
            "name": "tên khách hàng",
            "phone": "số điện thoại",
            "order_id": "mã đơn hàng (ORD-xxxx)",
            "status": "trạng thái đơn",
            "date_from": "từ ngày (YYYY-MM-DD)",
            "date_to": "đến ngày (YYYY-MM-DD)",
            "ticket_id": "mã ticket (TCK-xxxx)",
            "assignee": "nhân viên xử lý",
            "subject": "tiêu đề ticket",
            "note": "ghi chú đóng ticket",
        }
        allowed_keys = re.findall(r"'(\w+)'", allowed_raw)
        allowed_desc = ", ".join(slot_labels.get(k, k) for k in allowed_keys) or allowed_raw
        return {
            "message": f"Tham số '{slot_labels.get(slot_name, slot_name)}' không hợp lệ cho nghiệp vụ '{op_name}'.",
            "raw_error": raw,
            "hint": f"Nghiệp vụ này chỉ nhận: {allowed_desc}.",
        }

    if "Reference must have explicit evidence" in raw:
        return {
            "message": "Không tìm thấy đối tượng tham chiếu ('khách vừa tạo', 'đơn vừa tạo'...) trong ngữ cảnh hiện tại.",
            "raw_error": raw,
            "hint": "Hãy tạo/chỉ định đối tượng trước hoặc ghi rõ email / mã ORD-xxxx / TCK-xxxx.",
        }

    return {"message": raw, "raw_error": raw, "hint": None}
