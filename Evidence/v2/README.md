# v2.0 · Bằng chứng nâng cấp Kiến trúc Guard, LLM Fallback Tiếng Việt, 9/9 Nghiệp vụ, Adversarial & End-to-End Unseen

Thư mục này lưu toàn bộ kết quả thực nghiệm đã niêm phong của phiên bản **`v2.0.0`** trên commit mã nguồn `1bea61103a69095d54a154dcc7bcb53b68bd11e1` (trong khi mốc `v1.0` được lưu giữ nguyên vẹn ở `Evidence/W09`–`W12` để đối chứng trực tiếp trước/sau):

1. **Tách Hard/Soft Target Guard & chuẩn hóa tiếng Việt (`llm/fallback.py`, `w7/target_check.py`, `w9/locator.py`, `w8/agent.py`):**
   - Chuẩn hóa gập `đ → d` + NFKD bỏ dấu tiếng Việt trong `_tokens()` cho Top-K ranking.
   - Bắt buộc Hard Safety Invariants vô điều kiện ở mọi nhánh (`tag_mismatch`, `type_mismatch`, `destructive_mismatch`, `forbidden_negative_context` bất kể điểm lexical, đúng `href`/`form`), đồng thời cho phép `A2` LLM fallback vượt qua lexical mismatch khi đổi nhãn đồng nghĩa tiếng Việt.
2. **Đủ 9/9 nghiệp vụ MiniBiz & runtime binding (`$last_customer`, `$last_order`, `$last_ticket`):**
   - Bổ sung `update_order_status`, `export_orders_csv`, `assign_ticket` vào `planner/`, `w7/planner_adapter.py`, `w8/agent.py` và `web_chat/` (kèm nhớ phiên, kiểm chứng từng nghiệp vụ trung gian và fail-fast).
3. **Bộ kiểm thử đối kháng (`w9/adversarial.py`, 12 ca):**
   - Prompt Injection trong DOM (4 ca), Deleted Target / Safe Abstention (4 ca) và Hard Synonym under `W5_COMBINED` (4 ca).
4. **Đánh giá toàn trình độc lập End-to-End NL → API/CSV (`w9/e2e_eval.py`, 16 ca chưa thấy):**
   - Chạy toàn bộ đường ống `Planner → w8/agent → MiniBiz` trên 16 câu tiếng Việt diễn đạt mới & tổ hợp đa nghiệp vụ mới dưới `W5_COMBINED` (`s29`, `s47`) và chấm độc lập bằng `baseline/checker.py` ([e2e_unseen_v2.json](../../data/e2e_unseen_v2.json)).

## Tệp đối chiếu

- [Bảng đối chứng v1.0 → v2.0](v1-vs-v2.md) · [Dữ liệu JSON đối chứng](v1-vs-v2.json) · [Biểu đồ v1.0 → v2.0](v1-vs-v2.png)
- [Kết quả Adversarial 12 ca](adversarial/table.md) · [Chi tiết JSON](adversarial/results.json) · [Audit API Adversarial](adversarial/llm-calls.jsonl)
- [Kết quả End-to-End Unseen 16 ca](e2e-unseen/table.md) · [Chi tiết JSON](e2e-unseen/results.json) · [Audit API E2E](e2e-unseen/llm-calls.jsonl)
- [Dev live A2 v2.0](dev-live/summary.json) · [Holdout live A2 v2.0](holdout-live/summary.json) · [Stability live A2 v2.0](stability-live/summary.json)

## Trạng thái niêm phong & Xác minh tái lập (`v2.0.0`)

Manifest [benchmark_v2.0.0.json](../../data/benchmark_v2.0.0.json) đã được **niêm phong (`"sealed": true`, `"git_dirty": false`)**, gắn trực tiếp toàn bộ 5 bộ chứng cứ trên với commit mã nguồn sạch `1bea61103a69095d54a154dcc7bcb53b68bd11e1` (commit đóng gói `c0c7fdd`, tag **`v2.0.0`**).

Kiểm chứng toàn bộ mã băm nguồn & metadata chứng cứ:
```powershell
.\.venv\Scripts\python.exe -m w9.manifest --verify data/benchmark_v2.0.0.json
```

Chạy lại toàn bộ 5 phép đo từ đầu (nếu muốn tái tạo trên máy khác):
```powershell
.\.venv\Scripts\python.exe -m w9.run --profile dev --configs a2 --max-requests 80 --output runs/v2-dev-repro
.\.venv\Scripts\python.exe -m w9.run --profile holdout --configs a2 --max-requests 80 --output runs/v2-holdout-repro
.\.venv\Scripts\python.exe -m w9.run --profile stability --configs a2 --max-requests 80 --output runs/v2-stability-repro
.\.venv\Scripts\python.exe -m w9.adversarial --live --output runs/v2-adversarial-repro
.\.venv\Scripts\python.exe -m w9.e2e_eval --output runs/v2-e2e-unseen-repro
```
