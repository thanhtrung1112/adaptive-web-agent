# v2.0 · Bằng chứng nâng cấp Kiến trúc Guard, LLM Fallback Tiếng Việt, 9/9 Nghiệp vụ & Adversarial

Thư mục này lưu kết quả thực nghiệm sau khi nâng cấp kiến trúc từ mốc `v1.0` (lưu giữ nguyên vẹn ở `Evidence/W09`–`W12` để đối chứng trực tiếp trước/sau):

1. **Tách Hard/Soft Target Guard & chuẩn hóa tiếng Việt (`llm/fallback.py`, `w7/target_check.py`, `w9/locator.py`, `w8/agent.py`):**
   - Chuẩn hóa NFKD bỏ dấu tiếng Việt trong `_tokens()` cho Top-K ranking.
   - Bắt buộc Hard Safety Invariants (`tag_mismatch`, `type_mismatch`, `destructive_mismatch`, `forbidden_negative_context`, đúng `href`/`form`), đồng thời cho phép `A2` LLM fallback vượt qua lexical mismatch khi đổi nhãn đồng nghĩa tiếng Việt.
2. **Đủ 9/9 nghiệp vụ MiniBiz & runtime binding (`$last_customer`, `$last_order`, `$last_ticket`):**
   - Bổ sung `update_order_status`, `export_orders_csv`, `assign_ticket` vào `planner/`, `w7/planner_adapter.py`, `w8/agent.py` và `web_chat/`.
3. **Bộ kiểm thử đối kháng (`w9/adversarial.py`, 12 ca):**
   - Prompt Injection trong DOM (4 ca), Deleted Target / Safe Abstention (4 ca) và Hard Synonym under `W5_COMBINED` (4 ca).

## Tệp đối chiếu

- [Bảng đối chứng v1.0 → v2.0](v1-vs-v2.md) · [Dữ liệu JSON đối chứng](v1-vs-v2.json) · [Biểu đồ v1.0 → v2.0](v1-vs-v2.png)
- [Kết quả Adversarial 12 ca](adversarial/table.md) · [Chi tiết JSON](adversarial/results.json) · [Audit API Adversarial](adversarial/llm-calls.jsonl)
- [Kết quả End-to-End Unseen 16 ca](e2e-unseen/table.md) · [Chi tiết JSON](e2e-unseen/results.json) · [Audit API E2E](e2e-unseen/llm-calls.jsonl)
- [Dev live A2 v2.0](dev-live/summary.json) · [Holdout live A2 v2.0](holdout-live/summary.json) · [Stability live A2 v2.0](stability-live/summary.json)

## Chạy lại & Đóng băng phiên bản tái lập (`v2.0.0`)

Hiện tại manifest [benchmark_v2.0.0.json](../../data/benchmark_v2.0.0.json) ghi nhận trung thực trạng thái **pre-freeze** (`"sealed": false`, `"git_dirty": true`) trong khi chờ chốt commit cuối. Khi sẵn sàng nộp/bảo vệ, thực hiện đúng 4 bước sau để đóng băng chứng cứ gắn với commit & tag sạch:

```powershell
# 1. Commit toàn bộ mã nguồn v2.0 (sạch working tree)
git add -A
git commit -m "Finalize v2.0 architecture, Studio oracle, and Target Guard fixes"

# 2. Chạy lại bộ benchmark v2.0 gắn với commit v2.0 (metadata.json sẽ ghi đúng commit mới, git_dirty=false)
.\.venv\Scripts\python.exe -m w9.run --profile dev --configs a2 --max-requests 80 --output runs/v2-dev-sealed
.\.venv\Scripts\python.exe -m w9.run --profile holdout --configs a2 --max-requests 80 --output runs/v2-holdout-sealed
.\.venv\Scripts\python.exe -m w9.run --profile stability --configs a2 --max-requests 80 --output runs/v2-stability-sealed
.\.venv\Scripts\python.exe -m w9.adversarial --live --output runs/v2-adversarial-sealed
.\.venv\Scripts\python.exe -m w9.e2e_eval --output runs/v2-e2e-unseen-sealed

# 3. Sinh & kiểm chứng manifest đóng băng (gắn với commit code sạch ở Bước 1)
.\.venv\Scripts\python.exe -m w9.manifest --version 2.0.0 --output data/benchmark_v2.0.0.json --code-commit (git rev-parse HEAD)
.\.venv\Scripts\python.exe -m w9.manifest --verify data/benchmark_v2.0.0.json

# 4. Gắn tag phát hành cuối
git tag -a v2.0.0 -m "v2.0.0 sealed release"
```
