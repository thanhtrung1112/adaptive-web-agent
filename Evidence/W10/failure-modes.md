# W10 · Phân tích Failure Modes (tập dev 200 ca / cấu hình)

## Tổng hợp theo cấu hình và mutation

| Cấu hình | Tổng lỗi | Chi tiết theo mutation |
|---|---:|---|
| b0-css | 80 | W5_ID: missing_locator=40; W5_COMBINED: missing_locator=40 |
| b0-xpath | 120 | W5_TEXT: missing_locator=40; W5_STRUCTURE: missing_locator=40; W5_COMBINED: missing_locator=40 |
| b1 | 80 | W5_TEXT: missing_locator=40; W5_COMBINED: missing_locator=40 |
| a1 | 3 | W5_COMBINED: guard_rejected=3 |
| a2 | 3 | W5_COMBINED: guard_rejected=3 |

## Chi tiết các ca lỗi ở A1 / A2

- **a1 · T004 (order, W5_COMBINED s18)** — bước 5: `guard_rejected`; semantic score=0.692 (margin=0.166), guard=context_mismatch (score=0.0); LLM fallback=không gọi.
- **a1 · T024 (order, W5_COMBINED s18)** — bước 5: `guard_rejected`; semantic score=0.692 (margin=0.166), guard=context_mismatch (score=0.0); LLM fallback=không gọi.
- **a1 · T035 (order, W5_COMBINED s18)** — bước 5: `guard_rejected`; semantic score=0.692 (margin=0.166), guard=context_mismatch (score=0.0); LLM fallback=không gọi.
- **a2 · T004 (order, W5_COMBINED s18)** — bước 5: `guard_rejected`; semantic score=0.692 (margin=0.166), guard=context_mismatch (score=0.0); LLM fallback=abstain.
- **a2 · T024 (order, W5_COMBINED s18)** — bước 5: `guard_rejected`; semantic score=0.692 (margin=0.166), guard=context_mismatch (score=0.0); LLM fallback=abstain.
- **a2 · T035 (order, W5_COMBINED s18)** — bước 5: `guard_rejected`; semantic score=0.692 (margin=0.166), guard=context_mismatch (score=0.0); LLM fallback=abstain.
