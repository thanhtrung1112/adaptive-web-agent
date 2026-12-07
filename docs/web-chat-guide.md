# Hướng dẫn sử dụng Giao diện Web Chat — Adaptive Web Agent Studio

Ứng dụng **`web_chat/`** cung cấp giao diện điều khiển trực quan trên trình duyệt để giao việc bằng tiếng Việt tự nhiên cho AI Agent và theo dõi trực tiếp từng bước thực thi.

> **Thiết kế cô lập an toàn:** `web_chat/` chạy hoàn toàn tách biệt khỏi thư mục `app/` của MiniBiz và các tệp benchmark đóng băng (`w8/`, `w9/`, `tasks/`), đảm bảo giữ nguyên 100% mã băm Feature Freeze của W8–W12.

---

## 1. Khởi chạy Studio

Tại thư mục gốc repository (cần có `OPENAI_API_KEY` trong `.env` theo `.env.example`):

```powershell
.\.venv\Scripts\python.exe -m web_chat --open
```

Mặc định ứng dụng mở tại **`http://127.0.0.1:8080`** (có thể đổi cổng bằng `--port 8090`).

---

## 2. Các tính năng nổi bật khi trình diễn trước Hội đồng

1. **Khung Chat Tiếng Việt & Kịch bản mẫu 1-Click (Đủ 9/9 nghiệp vụ MiniBiz):**
   - Nhập tự do câu yêu cầu nghiệp vụ tiếng Việt cho bất kỳ nghiệp vụ nào trên MiniBiz (tìm/tạo/sửa SĐT khách hàng, tạo đơn nhiều dòng, đổi trạng thái đơn, lọc & xuất CSV, tạo/gán nhân viên/đóng ticket, chuỗi liên hoàn dùng `$last_customer`, `$last_order`, `$last_ticket`) hoặc bấm vào các chip kịch bản mẫu (`T003`, `T004`, `T005`, `T006`, `T008`, `T009`, `T039`).
2. **Tùy chọn Đột biến DOM trực tiếp (`M0` → `W5_COMBINED`):**
   - Chọn ngay chế độ đột biến (`M0`, `W5_ID`, `W5_TEXT`, `W5_STRUCTURE`, `W5_COMBINED`) và `seed` bất kỳ. Mỗi lượt chạy tự khởi tạo một server MiniBiz riêng với CSDL sạch (`seed_v1`).
3. **Xem trực tiếp trên Web hoặc mở cửa sổ Chromium thật (`Headed Mode`):**
   - Khung bên phải truyền trực tiếp ảnh chụp trình duyệt ở từng bước, kèm **viền sáng tím (`#8b5cf6`)** khoanh đúng phần tử mục tiêu ngay trước khi Agent click/nhập liệu.
   - Bật công tắc **"Mở Chromium thật"** + chọn tốc độ **Chậm (650ms)** nếu muốn cửa sổ trình duyệt bật lên màn hình máy chiếu để hội đồng quan sát từng thao tác chuột/phím.
4. **Thanh tiến trình 4 giai đoạn & 3 Tab Telemetry:**
   - Theo dõi trực tiếp: `Khởi tạo MiniBiz` → `LLM Planner` → `DOM Healing & Guard` (`A1 Semantic` vs `A2 LLM Fallback`) → `API Oracle` (so sánh JSON REST API trước và sau khi thực thi).
   - Bấm vào bất kỳ bước nào trên thanh **Filmstrip** hoặc **Nhật ký thao tác** để xem lại ảnh chụp màn hình và XPath của bước đó.
5. **Nút "⚡ Replay tất định (0 Token LLM)":**
   - Sau mỗi lượt chạy thành công, bấm nút Replay ngay trên thẻ kết quả để phát lại toàn bộ `trace.json` trên một CSDL `seed_v1` mới tinh với **0 lượt gọi LLM**, chứng minh tính tái lập tất định của W8.
6. **Bảng tổng hợp Benchmark `v1.0` tích hợp sẵn:**
   - Nút **Benchmark v1.0** trên thanh tiêu đề mở ngay bảng đối chứng chính thức Dev (200 ca), Holdout (80 ca) và Stability (3 lần lặp) đọc trực tiếp từ `Evidence/`.
