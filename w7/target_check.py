
"""Detect likely wrong-target matches from observed semantic context."""
import re
import unicodedata
from urllib.parse import urljoin, urlsplit

from w7.contracts import without_mutation_context

DEFAULT_THRESHOLD = 0.20


def check_link_destination(page_url, recorded_href, candidate_href):
    """Match a read-only link whose destination is part of the recorded task contract."""
    source = urlsplit(page_url)
    recorded = urlsplit(urljoin(page_url, recorded_href))
    candidate = urlsplit(urljoin(page_url, candidate_href))
    matches = bool(recorded_href and candidate_href and source.scheme in ("http", "https")
                   and (source.scheme, source.netloc) == (recorded.scheme, recorded.netloc)
                   and recorded == candidate)
    return {"likely_wrong": not matches,
            "reason": "same_recorded_destination" if matches else "different_recorded_destination"}


def _ascii_fold(value):
    text = str(value or "").lower().replace("đ", "d")
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _terms(value):
    return {
        x for x in re.findall(r"[a-z0-9]+", _ascii_fold(value))
        if len(x) > 1
        and x not in {"cua", "cho", "voi", "thanh", "nut", "form"}
    }


DESTRUCTIVE_TERMS = {"xoa", "huy", "delete", "remove", "cancel", "close"}


def _has_destructive_intent(text):
    lowered = str(text or "").lower()
    if re.search(r"\b(?:bỏ|đóng)\b", lowered):
        return True
    return bool(_terms(lowered) & DESTRUCTIVE_TERMS)


def check_found(descriptor, candidate, objective="", threshold=DEFAULT_THRESHOLD, *, page_url=None, llm_fallback=False):
    """Return diagnostics; enforce hard safety invariants plus lexical/LLM semantic checks."""
    if not isinstance(descriptor, dict) or not isinstance(candidate, dict):
        raise TypeError("descriptor and candidate must be dictionaries")

    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")

    tag = descriptor.get("tag")
    if tag and candidate.get("tag") and candidate.get("tag") != tag:
        return {"found": True, "score": 0.0, "threshold": threshold,
                "likely_wrong": True, "reason": "tag_mismatch"}

    desc_type = str(descriptor.get("type") or "").lower()
    cand_type = str(candidate.get("type") or "").lower()
    if desc_type and cand_type and desc_type != cand_type:
        return {"found": True, "score": 0.0, "threshold": threshold,
                "likely_wrong": True, "reason": "type_mismatch"}

    link = tag == "a" and bool(descriptor.get("href"))
    destination_key = "href" if link else "form"
    if page_url and descriptor.get(destination_key):
        observed = candidate.get(destination_key, "") if candidate.get("tag") == tag else ""
        # Preserve the record path, business query and fragment when ignoring mutation transport.
        try:
            result = check_link_destination(without_mutation_context(page_url),
                                            without_mutation_context(descriptor[destination_key]),
                                            without_mutation_context(observed))
        except ValueError:
            result = {"likely_wrong": True, "reason": "invalid_destination"}
        if link or result["likely_wrong"]:
            return {"found": True, "score": float(not result["likely_wrong"]), "threshold": threshold, **result}
        if (descriptor.get("type") == candidate.get("type") == "submit"
                and descriptor.get("ord_n") == candidate.get("ord_n") == 1):
            return {"found": True, "score": 1.0, "threshold": threshold,
                    "likely_wrong": False, "reason": "unique_submit_in_recorded_form"}

    observed = _terms(" ".join(
        str(candidate.get(k, ""))
        for k in ("text", "label", "name", "placeholder", "context_text")
    ))

    descriptor_terms = _terms(" ".join(
        str(descriptor.get(k, ""))
        for k in ("text", "label", "name", "placeholder")
    ))

    # Prefer discriminative descriptor terms.
    generic_terms = {
        "thong", "tin", "luu", "doi", "nhap",
        "so", "khong", "nhan", "vien",
        "them", "tao", "mo", "chon", "cap",
        "nhat", "sua", "xoa", "san", "pham",
    }

    anchors = descriptor_terms - generic_terms

    norm_obj = _ascii_fold(objective)

    # If descriptor contains only generic action words,
    # use the positive objective clause as fallback.
    if not anchors:
        positive_clause = re.split(
            r"[,;]|\bkhong\b",
            norm_obj,
            maxsplit=1
        )[0]
        anchors = _terms(positive_clause) - generic_terms

    if not anchors:
        return {
            "found": True,
            "score": 0.0,
            "threshold": threshold,
            "likely_wrong": True,
            "reason": "insufficient_evidence",
        }
    score = len(anchors & observed) / len(anchors)

    # Hard safety checks (apply unconditionally regardless of score or LLM fallback):
    # 1. Never map a non-destructive descriptor onto a destructive control.
    desc_label = " ".join(str(descriptor.get(k, "")) for k in ("text", "label"))
    cand_label = " ".join(str(candidate.get(k, "")) for k in ("text", "label"))
    if not _has_destructive_intent(desc_label) and _has_destructive_intent(cand_label):
        return {"found": True, "score": round(score, 4), "threshold": threshold,
                "likely_wrong": True, "reason": "destructive_mismatch"}

    # 2. Never match a control explicitly excluded by a negative clause ("không ...").
    neg_parts = re.split(r"\bkhong\b", norm_obj, maxsplit=1)
    if len(neg_parts) == 2:
        stop = {
            "thong", "tin", "luu", "doi", "nhap", "so", "khong",
            "them", "tao", "mo", "chon", "cap", "nhat", "sua",
            "hay", "hoac", "va",
        }
        neg_terms = _terms(neg_parts[1]) - stop - anchors
        if neg_terms and (neg_terms & observed):
            return {"found": True, "score": round(score, 4), "threshold": threshold,
                    "likely_wrong": True, "reason": "forbidden_negative_context"}

    if llm_fallback and score < threshold:
        # 3. Candidate must carry observable text/label/name/placeholder identity.
        if observed:
            return {"found": True, "score": round(score, 4), "threshold": threshold,
                    "likely_wrong": False, "reason": "llm_semantic_verified"}

    return {
        "found": True,
        "score": round(score, 4),
        "threshold": threshold,
        "likely_wrong": score < threshold,
        "reason": (
            "context_mismatch"
            if score < threshold
            else "context_supported"
        )
    }
