# Hướng dẫn sử dụng Giao diện Web Chat — Adaptive Web Agent Studio

Ứng dụng **`web_chat/`** cung cấp giao diện điều khiển trực quan trên trình duyệt để giao việc bằng tiếng Việt tự nhiên cho AI Agent (đủ 9/9 nghiệp vụ MiniBiz), theo dõi từng bước thực thi trên DOM bị đột biến và kiểm chứng kết quả cuối qua REST API/CSV Oracle.

> **Thiết kế cô lập an toàn:** `web_chat/` chạy hoàn toàn tách biệt khỏi thư mục `app/` của MiniBiz và `baseline/checker.py`, giữ nguyên 100% mã băm `app_and_checker_sha256` của bộ benchmark.

---

## 1. Khởi chạy Studio

Tại thư mục gốc repository (cần có `OPENAI_API_KEY` trong `.env` theo `.env.example`):

```powershell
.\.venv\Scripts\python.exe -m web_chat --open
```

Mặc định ứng dụng mở tại **`http://127.0.0.1:8080`** (có thể đổi cổng bằng `--port 8090`). Khi dùng Studio, bạn **không cần** phải bật riêng server MiniBiz ở cổng `8000` vì Studio tự khởi tạo bản MiniBiz cho từng phiên/lượt chạy.

---

## 2. Các tính năng nổi bật khi trình diễn trước Hội đồng

1. **Khung Chat Tiếng Việt & Kịch bản mẫu 1-Click (Đủ 9/9 nghiệp vụ MiniBiz):**
   - Nhập tự do câu yêu cầu tiếng Việt cho toàn bộ 9 nghiệp vụ (tìm/tạo/sửa SĐT khách hàng, tạo đơn nhiều dòng, đổi trạng thái đơn, lọc & xuất CSV, tạo/gán nhân viên/đóng ticket, chuỗi liên hoàn dùng `$last_customer`, `$last_order`, `$last_ticket`) hoặc bấm chip kịch bản mẫu (`T003`, `T004`, `T005`, `T006`, `T008`, `T009`, `T039`).
2. **Nhớ phiên & Giữ dữ liệu MiniBiz liên tục (`Nhớ phiên & DB` + `Reset phiên`):**
   - **Mặc định công tắc `Nhớ phiên & DB` được bật:** Toàn bộ các lượt chat trong cùng phiên dùng chung một CSDL SQLite khởi tạo từ `seed_v1`, tự ghi nhớ khách hàng/đơn/ticket đã tạo hoặc xem (ví dụ tạo *Vũ Văn Bình* ở lượt 1 → lượt 2 chỉ cần nói *"đổi số của Vũ Văn Bình thành 0365913608"* là Agent tự nạp email).
   - **Tự nối tiếp câu trả lời bổ sung:** Khi Agent dừng ở trạng thái `⚠ Cần bổ sung thông tin`, bạn chỉ cần gõ giá trị còn thiếu ở tin nhắn kế tiếp để thực thi tiếp.
   - Bấm **`Reset phiên`** trên thanh tiêu đề để xóa hội thoại, xóa bộ nhớ thực thể và đưa CSDL của phiên về lại `seed_v1` (hoặc tắt công tắc **`Nhớ phiên & DB`** nếu muốn mỗi lệnh chạy cô lập trên `seed_v1`).
3. **Tùy chọn Đột biến DOM trực tiếp (`M0` → `W5_COMBINED`):**
   - Chọn chế độ đột biến (`M0`, `W5_ID`, `W5_TEXT`, `W5_STRUCTURE`, `W5_COMBINED`) và `Seed` bất kỳ để kiểm chứng khả năng thích nghi trên các phiên bản DOM khác nhau.
4. **Kiểm chứng từng nghiệp vụ trung gian, HTTP/CSV Oracle & Fail-Fast:**
   - Sau mỗi nghiệp vụ (`operation_index`), Agent kiểm tra ngay trạng thái API thật, phản hồi HTTP `>= 400` và nội dung + SHA-256 của tệp CSV tải về (`export_orders_csv`).
   - Nếu một nghiệp vụ trong chuỗi thất bại (ví dụ HTTP 400 do trùng email hoặc chuyển trạng thái sai), Agent **dừng ngay (fail-fast)** không cho ghi dữ liệu tiếp ở các nghiệp vụ phía sau; tab **API Oracle** đánh dấu rõ nghiệp vụ đạt (`✓`), lỗi (`✕`) và bị bỏ qua (`⏭`).
5. **Giải thích rõ lý do dừng an toàn (Explainable Abstention):**
   - Tách rõ **`⚠ Cần bổ sung thông tin`** (liệt kê đúng trường thiếu + các thực thể đã nhận diện), **`✕ Ngoài phạm vi hỗ trợ`**, **`✕ Nghiệp vụ thất bại`**, và các mã chặn của Target Guard dịch sang tiếng Việt dễ hiểu.
6. **Xem trực tiếp trên Web hoặc mở cửa sổ Chromium thật (`Mở Chromium thật`) & `⚡ Replay tất định`:**
   - Khung bên phải truyền trực tiếp ảnh chụp từng bước kèm viền tím khoanh đúng phần tử mục tiêu; bật **Mở Chromium thật** (`300ms` hoặc `650ms`) để trình chiếu trực tiếp trên máy chiếu.
   - Với mọi lượt chạy đạt kiểm chứng, bấm **⚡ Replay tất định (0 Token LLM)** để phát lại chính xác từ snapshot `db_before.sqlite3` trước lượt chạy với **0 lượt gọi LLM** (các trace thất bại bị chặn Replay với HTTP 400).
7. **Bảng tổng hợp `Benchmark v1 → v2` tích hợp sẵn:**
   - Bấm **`Benchmark v1 → v2`** trên thanh tiêu đề để xem trực tiếp số liệu Dev (200 ca), Holdout (80 ca), Stability (3 lần lặp), `A2 v2.0` và Adversarial (12 ca) từ thư mục `Evidence/`.

---

## 3. Gợi ý chế độ DOM & 4 kịch bản kiểm thử nhanh

| Mục đích kiểm tra | Chế độ DOM | `Seed` | Câu mẫu gợi ý |
|---|---|---:|---|
| **Khoe `A2 LLM Fallback` + Replay 0-LLM** | `W5_COMBINED` | `18` | Bấm chip **`T004`** (*Tạo đơn 2 sản phẩm Phạm Thu Hà*) → xem bước thêm dòng hiện nhãn vàng `A2 LLM Fallback`, sau đó bấm **⚡ Replay tất định**. |
| **Test hội thoại nhớ phiên 2 lượt liên tiếp** | `W5_COMBINED` | `18` | Lượt 1: `Tạo thêm khách hàng tên Vũ Văn Bình, email binhvuvan2004@gmail.com, số điện thoại 0912345678.` → Lượt 2: `Đổi số của Vũ Văn Bình thành 0365913608.` |
| **Test chuỗi liên hoàn & lọc/xuất CSV** | `W5_ID` | `17` | Bấm chip **`T039`** hoặc **`T006`**, mở tab **API Oracle** xem kiểm chứng file CSV + mã SHA-256. |
| **Test lỗi HTTP 400 & Fail-Fast** | `M0` | `0` | `Tạo khách hàng mới tên Nguyễn Văn Dũng, email nguyen.dung@example.com, số điện thoại 0987654321.` → Studio báo **✕ Nghiệp vụ thất bại (HTTP 400)** và không cho Replay. |
