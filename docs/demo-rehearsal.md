# Kịch bản diễn tập Demo bảo vệ đồ án (8–10 phút)

Tài liệu hướng dẫn trình diễn hệ thống **Adaptive Web Agent (KH1-N5)** trên MiniBiz Web App, đối chứng các cấu hình baseline (`B0-CSS`, `B0-XPath`, `B1`) với Agent phục hồi ngữ nghĩa (`A1`) và kết hợp LLM fallback (`A2`), kèm replay tất định.

---

## Phân vai trình bày

- **Vũ Văn Bình:** Mở bài toán DOM mutation trên MiniBiz, chạy đối chứng `w9.run --smoke`, giải thích kiến trúc oracle/replay và trình bày bảng tổng hợp benchmark (Dev W9–W10, Holdout W11, Stability W12).
- **Nguyễn Thành Trung:** Giải thích cơ chế DOM snapshot, semantic healing, target guard, LLM fallback (`gpt-4.1-mini`), chạy demo end-to-end từ ngôn ngữ tự nhiên (`w8.run --agent w7` / `w7.demo`) và phân tích failure modes + đánh giá website thực.

---

## Checklist chuẩn bị trước giờ demo (5 phút trước khi lên)

1. Kiểm tra đã kích hoạt `.venv` và có khóa API cục bộ trong `.env` (không mở `.env` lên màn hình trình chiếu).
2. Chuẩn bị tên thư mục `--output` mới (vì runner từ chối ghi đè thư mục đã tồn tại), ví dụ gắn hậu tố `-demo1`, `-demo2`.
3. Mở sẵn 1 bản video quay màn hình dự phòng cho các bước gọi OpenAI API đề phòng mạng hội trường chậm.

---

## Trình tự 5 màn trình diễn

### Màn 1 — Cho thấy bài toán DOM Mutation trên MiniBiz (1–2 phút, Bình)
Chạy server cục bộ:
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```
Mở 2 tab Chrome đặt cạnh nhau:
- Tab 1 (DOM gốc `M0`): `http://127.0.0.1:8000/customers`
- Tab 2 (DOM đột biến tổng hợp): `http://127.0.0.1:8000/customers?mutation=W5_COMBINED&seed=18`

**Thông điệp:** Hai trang có cùng nghiệp vụ, nhưng cấu trúc thẻ, thuộc tính `id`/`class` và nhãn nút bên dưới đã thay đổi nên locator CSS/XPath tĩnh viết cho `M0` sẽ gãy ngay. *(Nhấn `Ctrl+C` tắt server sau khi minh họa xong.)*

### Màn 2 — Đối chứng trực tiếp `B0-CSS` vs `B1` vs `A1` (~15 giây chạy thật, Bình)
```powershell
.\.venv\Scripts\python.exe -m w9.run --profile dev --smoke --configs b0-css b1 a1 --output runs/demo-smoke-1
Get-Content runs/demo-smoke-1/summary.json
```
**Kết quả kỳ vọng trên `W5_ID` seed 17 (4 task `T003`, `T004`, `T007`, `T010`):**
- `b0-css`: `0/4` (dừng ngay bước 1 vì `missing_locator`).
- `b1`: `4/4` (Playwright semantic locator vượt qua đổi ID, nhưng sẽ gãy ở `W5_TEXT` và `W5_COMBINED`).
- `a1`: `4/4`, phục hồi `26/26` bước vỡ với `0` chọn nhầm và `0` lượt gọi LLM.

### Màn 3 — Demo Agent W7 từ mục tiêu tự nhiên + Replay tất định 0 LLM (2–3 phút, Trung)
1. **Chạy Agent W7 trên DOM đổi ID:**
   ```powershell
   .\.venv\Scripts\python.exe -m w8.run record --agent w7 --tasks T003 --mutation W5_ID --seed 17 --output runs/demo-w8-agent-1
   ```
   Chỉ nhanh file trace và `verification` trong `runs/demo-w8-agent-1/traces/T003.json`: chấm đúng bằng `GET /api/customers?email=...`, không tin lời tự đánh giá của agent.
2. **Replay lại trace vừa ghi (0 lượt gọi LLM):**
   ```powershell
   .\.venv\Scripts\python.exe -m w8.run replay --trace runs/demo-w8-agent-1/traces/T003.json --output runs/demo-w8-replay-1
   Get-Content runs/demo-w8-replay-1/summary.json
   ```
   Xác nhận `passed: 1` và `replay_matches: true` sau khi reset database về `seed_v1`.

*(Tùy chọn thêm nếu hội đồng hỏi câu tiếng Việt tự do hoặc muốn xem giao diện trực quan trên Web:)*
```powershell
# Cách 1: Giao diện Web Chat Studio trực quan (khuyên dùng khi bảo vệ)
.\.venv\Scripts\python.exe -m web_chat --open

# Cách 2: Dòng lệnh CLI
.\.venv\Scripts\python.exe -m w7.demo --goal "Đổi số điện thoại của hoa@example.com thành 0909998888." --output runs/demo-natural-1
```
Xem thêm [Hướng dẫn Web Chat Studio](web-chat-guide.md).

### Màn 4 — Minh họa kiểm chứng trên website thực và Target Guard (1 phút, Trung)
Mở [Evidence/W07/real-sites/README.md](../Evidence/W07/real-sites/README.md):
- Trình bày kết quả 72 lượt trên tài liệu Python 3.13 & SQLite: khi bật guard theo URL đích (`destination`), tỷ lệ phục hồi nhầm giảm từ `4/8` (`A1`) / `5/8` (`A2`) xuống **`0/8`** và dừng an toàn **`4/4`** khi liên kết bị xóa.

### Màn 5 — Tổng kết số liệu Benchmark W9–W12 & Trả lời RQ1–RQ3 (2 phút, Bình)
Mở [Báo cáo thực nghiệm tổng hợp](final-experimental-report.md) và các biểu đồ trong `Evidence/W09/`, `Evidence/W10/`, `Evidence/W11/`, `Evidence/W12/` để chốt:
- **RQ1:** Baseline tĩnh (`B0-CSS`, `B0-XPath`, `B1`) đạt `0/40` ở `W5_COMBINED` dev và `0/80` trên Holdout.
- **RQ2:** `A1` (không LLM) đạt `98.5%` trên Dev (`380/383` recovery) và `92.5%` trên Holdout (`366/372` recovery) với `0` chọn nhầm.
- **RQ3:** `A2` (`gpt-4.1-mini` fallback + guard) giữ `0` chọn nhầm, chủ động `abstain` ở các ca lệch nhãn/ngữ cảnh (`context_mismatch`) với chi phí dưới `$0.003` cho toàn bộ 80 ca Holdout; chính sách `candidate` + retry giữ độ ổn định qua 3 lần lặp (`W12`).
