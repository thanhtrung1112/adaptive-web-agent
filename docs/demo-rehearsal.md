# Kịch bản diễn tập Demo bảo vệ đồ án (8–10 phút)

Tài liệu hướng dẫn trình diễn hệ thống **Adaptive Web Agent (KH1-N5 · `v2.0.0`)** trên MiniBiz Web App và **Adaptive Web Agent Studio (`web_chat/`)**, đối chứng các cấu hình baseline (`B0-CSS`, `B0-XPath`, `B1`) với Agent phục hồi ngữ nghĩa (`A1`) và kết hợp LLM fallback + Hard/Soft Target Guard (`A2` v2.0), kèm replay tất định và kiểm chứng End-to-End.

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

### Màn 3 — Demo trực quan trên Web Chat Studio + Replay tất định 0 LLM (2–3 phút, Trung)
1. **Chạy Giao diện Web Chat Studio (khuyên dùng khi bảo vệ):**
   ```powershell
   .\.venv\Scripts\python.exe -m web_chat --open
   ```
   - Mở **Chi tiết kỹ thuật**, chọn **`W5_COMBINED` · `Seed = 18`**. Chọn mẫu **Tạo đơn nhiều sản phẩm** (`T004`) rồi bấm **Gửi yêu cầu**. Chỉ rõ bước *"Thêm dòng"* bị đổi thành *"Thêm sản phẩm"* được nhãn vàng **`A2 LLM Fallback`** cứu đúng mục tiêu. Trong tin nhắn kết quả, mở **Chi tiết lượt chạy** và chọn **Phát lại (0 token LLM)** để minh họa tái lập từ snapshot.
   - Giữ công tắc **Nhớ phiên & DB** để minh họa hội thoại hai lượt nối tiếp hoặc ca cần bổ sung thông tin. Với ca trùng email HTTP 400, chỉ rõ trong chat nghiệp vụ thất bại và các nghiệp vụ sau chưa chạy. Bấm **Phiên mới** và xác nhận khi cần trở về dữ liệu mẫu ban đầu.
   Xem thêm [Hướng dẫn Web Chat Studio](web-chat-guide.md).
2. **Demo CLI W8 Record + Replay tất định:**
   ```powershell
   .\.venv\Scripts\python.exe -m w8.run record --agent w7 --tasks T003 --mutation W5_ID --seed 17 --output runs/demo-w8-agent-1
   .\.venv\Scripts\python.exe -m w8.run replay --trace runs/demo-w8-agent-1/traces/T003.json --output runs/demo-w8-replay-1
   Get-Content runs/demo-w8-replay-1/summary.json
   ```
   Xác nhận `passed: 1` và `replay_matches: true` sau khi reset database về `seed_v1`.

*(Hoặc chạy nhanh một câu tiếng Việt qua CLI:)*
```powershell
.\.venv\Scripts\python.exe -m w7.demo --goal "Đổi số điện thoại của tran.hoa@example.com thành 0909998888." --output runs/demo-natural-1
```

### Màn 4 — Minh họa kiểm chứng trên website thực và Target Guard (1 phút, Trung)
Mở [Evidence/W07/real-sites/README.md](../Evidence/W07/real-sites/README.md):
- Trình bày kết quả 72 lượt trên tài liệu Python 3.13 & SQLite: khi bật guard theo URL đích (`destination`), tỷ lệ phục hồi nhầm giảm từ `4/8` (`A1`) / `5/8` (`A2`) xuống **`0/8`** và dừng an toàn **`4/4`** khi liên kết bị xóa.

### Màn 5 — Tổng kết số liệu Benchmark `v1.0 → v2.0` & Kiểm chứng Niêm phong (2 phút, Bình)
Mở [Báo cáo thực nghiệm tổng hợp](final-experimental-report.md), [Đối chứng v1.0 → v2.0](../Evidence/v2/v1-vs-v2.md) và chạy kiểm chứng manifest niêm phong `v2.0.0`:
```powershell
.\.venv\Scripts\python.exe -m w9.manifest --verify data/benchmark_v2.0.0.json
```
Chốt 3 câu hỏi nghiên cứu & mức độ hoàn thiện:
- **RQ1:** Baseline tĩnh (`B0-CSS`, `B0-XPath`, `B1`) đạt `0/40` ở `W5_COMBINED` dev và `0/80` trên Holdout.
- **RQ2:** `A1` (không LLM) đạt `98.5%` trên Dev (`380/383` recovery), `92.5%` trên Holdout (`366/372` recovery) và `87.5% ± 0.0%` trên Stability (`0` chọn nhầm).
- **RQ3 (`v2.0.0`):** Nâng cấp Hard/Soft Target Guard + chuẩn hóa tiếng Việt đưa **`A2 v2.0` lên `200/200 (100.0%)` Dev, `80/80 (100.0%)` Holdout (+7.5 pp), `48/48 (100.0% ± 0.0%)` Stability (+12.5 pp)** với chi phí `$0.0049740` (Dev+Holdout, 9 calls) và **`0` chọn nhầm**; đạt **`10/12 (83.3%)` Adversarial** (`0` chọn nhầm) và **`16/16 (100.0%)` End-to-End Unseen NL → API/CSV** trên `W5_COMBINED` (`s29`/`s47`). Manifest trả về `"ok": true, "sealed": true`.
