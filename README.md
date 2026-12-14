# adaptive-web-agent

Đồ án tốt nghiệp (**Nhóm KH1-N5** — Vũ Văn Bình & Nguyễn Thành Trung):
**Nghiên cứu và xây dựng AI Agent thích nghi tự động hóa tác vụ nghiệp vụ trên Web dựa trên mô hình ngôn ngữ lớn và phân tích DOM.**

Hệ thống gồm ứng dụng nghiệp vụ tổng hợp **MiniBiz** (CRM / Order / Support) hỗ trợ 5 trục đột biến DOM (`ID`, `TEXT`, `STRUCTURE`, `ORDER`, `COMBINED`), công cụ chụp DOM runtime, bộ xếp hạng ứng viên ngữ nghĩa & tự phục hồi locator (`A1`), lớp fallback LLM `gpt-4.1-mini` có Hard/Soft Target Guard chống chọn nhầm (`A2`), hệ thống replay tất định chấm điểm qua API/CSV, và giao diện hợp nhất một trang **Adaptive Web Agent Studio (`web_chat/`)** kết hợp MiniBiz với khung chat nổi kiểu Messenger, chuẩn hóa đầu vào `0 token LLM`, hỏi chọn nhanh khi trùng tên khách hàng, bộ nhớ phiên, kiểm chứng từng nghiệp vụ và dừng an toàn fail-fast (phiên bản phát hành **`v2.0.0`**).

---

## Tổng hợp kết quả chính (`v1.0 → v2.0`)

| Cấu hình | Dev (200 ca) | Holdout (80 ca) | Phục hồi đúng (Dev / Holdout) | Chọn nhầm | Chi phí API (Dev + Holdout) |
|---|---:|---:|---:|---:|---:|
| `b0-css` | 120/200 (60.0%) | 0/80 (0.0%) | 0/80 · 0/80 | 0 | $0.00 |
| `b0-xpath` | 80/200 (40.0%) | 0/80 (0.0%) | 0/120 · 0/80 | 0 | $0.00 |
| `b1` (Playwright semantic) | 120/200 (60.0%) | 0/80 (0.0%) | 0/80 · 0/80 | 0 | $0.00 |
| `a1` (Semantic healing, 0 LLM) | **197/200 (98.5%)** | **74/80 (92.5%)** | **380/383 · 366/372** | **0** | $0.00 |
| `a2` v1.0 (Guard bảo thủ) | 197/200 (98.5%) | 74/80 (92.5%) | 380/383 · 366/372 | 0 | $0.0044944 (9 calls) |
| `a2` v2.0 (Hard/Soft Guard + VN) | **200/200 (100.0%)** | **80/80 (100.0%)** | **394/394 · 394/394** | **0** | $0.0049740 (9 calls) |

- **Độ ổn định lặp lại 3 lần (W12, 48 ca/nhánh):** `a1` đạt **87.5% ± 0.0%**, trong khi **`a2` v2.0 đạt 100.0% ± 0.0%** trên cả hai policy `frozen` và `candidate` (`0` chọn nhầm).
- **Kiểm thử đối kháng Adversarial (`12` ca — Prompt Injection, Xóa phần tử, Đồng nghĩa nặng):** `a1` đạt `6/12 (50.0%)`, **`a2` v2.0 đạt `10/12 (83.3%)`** với `4/4` dừng an toàn khi phần tử bị xóa và `0` chọn nhầm ([Evidence v2](Evidence/v2/README.md)).
- **Đánh giá toàn trình độc lập End-to-End NL → API/CSV (`16` ca câu diễn đạt & tổ hợp chưa thấy trên `W5_COMBINED` s29/s47):** **`16/16 (100.0%)`** gồm 6/6 diễn đạt mới, 6/6 tổ hợp đa nghiệp vụ mới và 4/4 dừng an toàn khi thiếu tham số/ngoài phạm vi (`31` calls, tổng chi phí `$0.0126880`, [Evidence E2E](Evidence/v2/e2e-unseen/table.md)).
- **Đánh giá trên website thực (W7, 72 lượt Chrome trên Python/SQLite docs):** bật Target Guard theo URL đích giảm phục hồi nhầm (`wrong_recovery`) về **0/8**, dừng an toàn **4/4** khi liên kết bị xóa, và `a2` mở đúng **3/4** liên kết đổi nhãn ([chi tiết](Evidence/W07/real-sites/README.md)).

---

## Cài đặt & Chạy MiniBiz Web App

Thực hiện từ thư mục gốc repo với Python 3.13:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -r requirements-w7.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe scripts/reset_db.py --yes
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

*(Đã bao gồm `numpy` trong `requirements-lock.txt`; chỉ cần cài thêm `-r requirements-ranking.txt` nếu chạy đánh giá `--encoder sbert` với `sentence-transformers`.)*

Mở `http://127.0.0.1:8000` (các trang chính: `/customers`, `/orders`, `/tickets`; có thể thử đột biến trực tiếp bằng `?mutation=W5_COMBINED&seed=18`). Nhấn `Ctrl+C` để dừng server.

### Giao diện Web Chat điều khiển Agent trực quan (`web_chat/`)

Chạy **Adaptive Web Agent Studio** trên giao diện hợp nhất một trang (**ứng dụng MiniBiz chạy trực tiếp + khung chat nổi kiểu Messenger** + ngăn kéo **Chi tiết kỹ thuật**): giao yêu cầu tiếng Việt cho đủ 9/9 nghiệp vụ MiniBiz, tiền xử lý chuẩn hóa đầu vào `0 token LLM` (`web_chat/normalizer.py`: tự viết hoa mã `ORD`/`TCK`/`SKU`, chuẩn hóa ngày `DD/MM/YYYY`, khôi phục lỗi thiếu nét/không dấu cho 5 trạng thái đơn hàng, tra cứu email theo tên và hỏi chọn nhanh 1-click khi có nhiều khách hàng trùng tên), giải thích lỗi tiếng Việt kèm chi tiết kỹ thuật, tự nhớ ngữ cảnh & giữ DB theo phiên, kiểm chứng trung gian từng nghiệp vụ fail-fast, bật Chromium thật và phát lại `0 token LLM`:

```powershell
.\.venv\Scripts\python.exe -m web_chat --open
```

Mở `http://127.0.0.1:8080`. Xem chi tiết tại [Hướng dẫn Web Chat Studio](docs/web-chat-guide.md).

---

## Chạy kiểm thử và Tái lập Benchmark (W8–v2.0)

### 1. Chạy toàn bộ bộ kiểm thử tự động (`218 passed, 608 subtests passed`)
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe scripts/validate_tasks.py tasks/tasks_w8.json
```

### 2. Demo Agent W7 + Replay tất định (W8)
```powershell
.\.venv\Scripts\python.exe -m w8.run record --agent w7 --tasks T003 --mutation W5_ID --seed 17 --output runs/demo-w8-agent
.\.venv\Scripts\python.exe -m w8.run replay --trace runs/demo-w8-agent/traces/T003.json --output runs/demo-w8-replay
```

### 3. Benchmark Ablation, Holdout, Stability, Adversarial & E2E (W9–v2.0)
```powershell
# Smoke nhanh (~15 giây, không tốn API)
.\.venv\Scripts\python.exe -m w9.run --profile dev --smoke --configs b0-css b1 a1 --output runs/smoke-check

# Tập Dev (W9/W10)
.\.venv\Scripts\python.exe -m w9.run --profile dev --configs b0-css b0-xpath b1 a1 --output runs/w9-dev-local-repro
.\.venv\Scripts\python.exe -m w9.run --profile dev --configs a2 --max-requests 80 --output runs/w9-dev-live-repro
.\.venv\Scripts\python.exe -m w9.report runs/w9-dev-local-repro runs/w9-dev-live-repro --output runs/w9-report-repro --figure
.\.venv\Scripts\python.exe -m w9.analysis w10 --local runs/w9-dev-local-repro --live runs/w9-dev-live-repro --output runs/w10-repro --figure

# Tập Holdout (W11) & Stability (W12)
.\.venv\Scripts\python.exe -m w9.run --profile holdout --configs b0-css b0-xpath b1 a1 --output runs/w11-holdout-local-repro
.\.venv\Scripts\python.exe -m w9.run --profile holdout --configs a2 --max-requests 120 --output runs/w11-holdout-live-repro
.\.venv\Scripts\python.exe -m w9.analysis w11 --runs runs/w11-holdout-local-repro runs/w11-holdout-live-repro --output runs/w11-repro --figure

.\.venv\Scripts\python.exe -m w9.run --profile stability --configs a1 --output runs/w12-stability-local-repro
.\.venv\Scripts\python.exe -m w9.run --profile stability --configs a2 --max-requests 120 --output runs/w12-stability-live-repro
.\.venv\Scripts\python.exe -m w9.analysis w12 --runs runs/w12-stability-local-repro runs/w12-stability-live-repro --output runs/w12-repro --figure

# Kiểm thử đối kháng Adversarial, End-to-End Unseen NL & xác minh manifest v2.0
.\.venv\Scripts\python.exe -m w9.adversarial --live --output runs/v2-adversarial-repro
.\.venv\Scripts\python.exe -m w9.e2e_eval --output runs/v2-e2e-repro
.\.venv\Scripts\python.exe -m w9.manifest --verify data/benchmark_v2.0.0.json
```
*(Tùy chọn `--figure` cần cài thêm `matplotlib` trong `.venv`; cấu hình `a2` và `--agent w7` cần `OPENAI_API_KEY` trong `.env` theo `.env.example`.)*

---

## Cấu trúc dự án & Tài liệu chính

- `app/`, `baseline/`, `dom_snapshot/`, `candidates/`, `ranking/`, `healing/`, `planner/`, `llm/`: Các module lõi của MiniBiz, phân tích DOM, xếp hạng ngữ nghĩa, self-healing và LLM fallback.
- `web_chat/`: Giao diện **Adaptive Web Agent Studio** chạy độc lập (`web_chat/app.py`, `web_chat/preview.py`, `web_chat/normalizer.py`, `web_chat/runner.py`, `web_chat/session.py`), giữ nguyên hoàn toàn mã băm `app/` và `baseline/checker.py`.
- `w4/`, `w5/`, `w6/`, `w7/`, `w8/`, `w9/`: Harness thực nghiệm, đánh giá website thực, replay tất định, benchmark W9–W12 và bộ đánh giá `v2.0` (`w9/run.py`, `w9/report.py`, `w9/analysis.py`, `w9/adversarial.py`, `w9/e2e_eval.py`, `w9/manifest.py`).
- `tasks/` & `data/`: Danh sách tác vụ (`tasks_w8.json`, [e2e_unseen_v2.json](data/e2e_unseen_v2.json)), seed chuẩn (`seed_v1.json`) và các manifest đóng băng [benchmark_v1.0.0.json](data/benchmark_v1.0.0.json), [benchmark_v2.0.0.json](data/benchmark_v2.0.0.json).
- `docs/`:
  - [Báo cáo thực nghiệm tổng hợp (Chương Thực nghiệm)](docs/final-experimental-report.md)
  - [Hướng dẫn Web Chat Studio](docs/web-chat-guide.md) · [Kịch bản diễn tập Demo bảo vệ](docs/demo-rehearsal.md)
  - [Đặc tả benchmark](docs/benchmark-spec.md) · [ADR-0001](docs/adr/0001-app-stack-and-mutation-mechanism.md) · [ADR-0002](docs/adr/0002-agent-configurations.md)
  - Báo cáo tuần: [W1](docs/weekly/W1.md) · [W2](docs/weekly/W2.md) · [W3](docs/weekly/W3.md) · [W4](docs/weekly/W4.md) · [W5](docs/weekly/W5.md) · [W6](docs/weekly/W6.md) · [W7](docs/weekly/W7.md) · [W8](docs/weekly/W8.md) · [W9](docs/weekly/W9.md) · [W10](docs/weekly/W10.md) · [W11](docs/weekly/W11.md) · [W12](docs/weekly/W12.md) · [W13](docs/weekly/W13.md) · [W14](docs/weekly/W14.md)
- `Evidence/`: [Danh mục bằng chứng W05–W14 & v2.0](Evidence/README.md)

---

## Quy ước làm việc & Phạm vi đạo đức
- Mọi công việc gắn Issue/PR, `main` được bảo vệ và review chéo giữa hai thành viên; các mốc tag: `v0.4`, `v0.8`, `v0.11`, `v1.0`, **`v2.0.0`** (đã niêm phong manifest `sealed: true` trên commit mã nguồn `1bea611`).
- Chỉ chạy tự động hóa thao tác ghi dữ liệu trên MiniBiz do nhóm sở hữu và kiểm thử điều hướng chỉ đọc trên tài liệu công khai được cho phép; không tự động hóa website bên thứ ba hay vượt rào bảo mật.
