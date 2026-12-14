# Hướng dẫn sử dụng Giao diện Web Chat — Adaptive Web Agent Studio

Ứng dụng **`web_chat/`** cung cấp giao diện hợp nhất trên một trang duy nhất: **ứng dụng MiniBiz chạy trực tiếp toàn màn hình** kết hợp với **khung chat nổi kiểu Messenger ở góc phải dưới** để giao việc bằng tiếng Việt tự nhiên cho AI Agent (đủ 9/9 nghiệp vụ MiniBiz), kèm ngăn kéo **Chi tiết kỹ thuật** để theo dõi từng bước thực thi trên DOM bị đột biến và kiểm chứng kết quả cuối qua REST API/CSV Oracle.

> **Thiết kế cô lập an toàn:** `web_chat/` chạy hoàn toàn tách biệt khỏi thư mục `app/` của MiniBiz và `baseline/checker.py`, giữ nguyên 100% mã băm `app_and_checker_sha256` của bộ benchmark. Khung chat nổi nằm ở lớp vỏ ngoài `<iframe>` nên không bao giờ làm nhiễu DOM của MiniBiz hay bị `MutationMiddleware` ảnh hưởng.

---

## 1. Khởi chạy Studio

Tại thư mục gốc repository (cần có `OPENAI_API_KEY` trong `.env` theo `.env.example`):

```powershell
.\.venv\Scripts\python.exe -m web_chat --open
```

Mặc định ứng dụng mở tại **`http://127.0.0.1:8080`** (có thể đổi cổng bằng `--port 8090`). Khi dùng Studio, bạn **không cần** phải bật riêng server MiniBiz ở cổng `8000` vì Studio tự khởi tạo bản MiniBiz cho từng phiên/lượt chạy.

---

## 2. Trải nghiệm hợp nhất MiniBiz + Khung Chat Messenger

Khi truy cập Studio, bạn thao tác trực tiếp với MiniBiz ngay trên màn hình chính (chuyển nhanh giữa `Trang chủ`, `Khách hàng`, `Đơn hàng`, `Hỗ trợ` trên thanh điều hướng) và dùng **khung chat nổi ở góc phải dưới** để nhờ AI làm hộ bất kỳ lúc nào (có thể bấm `−` để thu gọn thành bong bóng tròn hoặc bấm vào bong bóng để mở lại).

Nhập yêu cầu tiếng Việt hoặc bấm mục **Yêu cầu mẫu** để điền nội dung, sau đó bấm nút gửi. Khi hoàn tất (ở chế độ giữ dữ liệu phiên), trang MiniBiz trên màn hình chính sẽ tự động cập nhật tới đúng kết quả vừa tạo/sửa; bạn cũng có thể bấm **Xem trên MiniBiz** trong thẻ kết quả. Nếu Studio yêu cầu bổ sung thông tin, hãy trả lời trực tiếp ở ô nhập.

Mở **Chi tiết kỹ thuật** (ở thanh trên cùng hoặc biểu tượng bánh răng trên tiêu đề khung chat) để chọn biến thể DOM, xem ảnh trình duyệt từng bước, kế hoạch ngữ nghĩa, nhật ký thao tác, kiểm chứng qua API Oracle và bảng benchmark. Mặc định Studio dùng DOM gốc (`M0`, seed `0`).

1. **Khung Chat Tiếng Việt & Kịch bản mẫu 1-Click (Đủ 9/9 nghiệp vụ MiniBiz):**
   - Nhập tự do câu yêu cầu tiếng Việt cho toàn bộ 9 nghiệp vụ (tìm/tạo/sửa SĐT khách hàng, tạo đơn nhiều dòng, đổi trạng thái đơn, lọc & xuất CSV, tạo/gán nhân viên/đóng ticket, chuỗi liên hoàn dùng `$last_customer`, `$last_order`, `$last_ticket`). Mục **Thêm ví dụ** có thêm các yêu cầu mẫu về trạng thái đơn, hỗ trợ và chuỗi liên nghiệp vụ.
2. **Nhớ phiên và giữ dữ liệu MiniBiz:**
   - **Mặc định công tắc `Nhớ phiên & DB` được bật:** Toàn bộ các lượt chat trong cùng phiên dùng chung một CSDL SQLite khởi tạo từ `seed_v1`, tự ghi nhớ khách hàng/đơn/ticket đã tạo hoặc xem (ví dụ tạo *Vũ Văn Bình* ở lượt 1 → lượt 2 chỉ cần nói *"đổi số của Vũ Văn Bình thành 0365913608"* là Agent tự nạp email).
   - **Tự nối tiếp câu trả lời bổ sung:** Khi Agent dừng ở trạng thái `⚠ Cần bổ sung thông tin`, bạn chỉ cần gõ giá trị còn thiếu ở tin nhắn kế tiếp để thực thi tiếp.
   - Bấm **Phiên mới** và xác nhận để xóa hội thoại, xóa bộ nhớ thực thể và đưa CSDL của phiên về lại `seed_v1`. Tắt công tắc **Nhớ phiên & DB** trong **Chi tiết kỹ thuật** để mỗi lệnh chạy cô lập trên `seed_v1`.
3. **Tùy chọn Đột biến DOM trực tiếp (`M0` → `W5_COMBINED`):**
   - Chọn chế độ đột biến (`M0`, `W5_ID`, `W5_TEXT`, `W5_STRUCTURE`, `W5_COMBINED`) và `Seed` bất kỳ để kiểm chứng khả năng thích nghi trên các phiên bản DOM khác nhau.
4. **Kiểm chứng từng nghiệp vụ trung gian, HTTP/CSV Oracle & Fail-Fast:**
   - Sau mỗi nghiệp vụ (`operation_index`), Agent kiểm tra ngay trạng thái API thật, phản hồi HTTP `>= 400` và nội dung + SHA-256 của tệp CSV tải về (`export_orders_csv`).
   - Nếu một nghiệp vụ trong chuỗi thất bại (ví dụ HTTP 400 do trùng email hoặc chuyển trạng thái sai), Agent **dừng ngay (fail-fast)** không cho ghi dữ liệu tiếp ở các nghiệp vụ phía sau; tab **API Oracle** đánh dấu rõ nghiệp vụ đạt (`✓`), lỗi (`✕`) và bị bỏ qua (`⏭`).
5. **Giải thích rõ lý do dừng an toàn (Explainable Abstention):**
   - Hội thoại phân biệt **Cần bổ sung thông tin**, **Ngoài phạm vi hỗ trợ** và **Yêu cầu chưa hoàn tất**. Các lý do chặn của Target Guard có giải thích tiếng Việt.
6. **Chuẩn hóa đầu vào & hỏi chọn khi trùng tên khách hàng (`0 token LLM`):**
   - Tự động viết hoa mã `ORD`/`TCK`/`SKU`, chuẩn hóa ngày `DD/MM/YYYY` → `YYYY-MM-DD`, khôi phục lỗi thiếu nét/không dấu cho 5 trạng thái đơn hàng (ví dụ `đã iao` → `Đã giao`).
   - Tự tra cứu email khi người dùng chỉ gõ họ tên khách hàng; nếu CSDL phiên có nhiều khách hàng cùng tên, khung chat tự hỏi lại tức thì (`0 token LLM`) kèm các nút chọn 1-click hiển thị tên, email và SĐT.
   - Khi phát sinh lỗi dữ liệu hoặc tham số, thẻ **Yêu cầu chưa hoàn tất** hiển thị rõ giải thích tiếng Việt, gợi ý khắc phục và dòng `Chi tiết lỗi`.
7. **Xem trực tiếp trên Web hoặc mở cửa sổ Chromium thật (`Mở Chromium thật`) & `⚡ Replay tất định`:**
   - Khung bên phải truyền trực tiếp ảnh chụp từng bước kèm viền tím khoanh đúng phần tử mục tiêu; bật **Mở Chromium thật** (`300ms` hoặc `650ms`) để trình chiếu trực tiếp trên máy chiếu.
   - Sau khi lượt chạy đạt kiểm chứng, mở **Chi tiết lượt chạy** trong tin nhắn kết quả và chọn **Phát lại (0 token LLM)**. Studio phát lại từ snapshot `db_before.sqlite3` trước lượt chạy.
8. **Bảng tổng hợp `Benchmark v1 → v2` tích hợp sẵn:**
   - Mở **Chi tiết kỹ thuật** rồi bấm **Benchmark v1 → v2** để xem trực tiếp số liệu Dev (200 ca), Holdout (80 ca), Stability (3 lần lặp), `A2 v2.0` và Adversarial (12 ca) từ thư mục `Evidence/`.

---

## 3. Gợi ý chế độ DOM & 5 kịch bản kiểm thử nhanh

| Mục đích kiểm tra | Chế độ DOM | `Seed` | Câu mẫu gợi ý |
|---|---|---:|---|
| **Minh họa `A2 LLM Fallback` và phát lại** | `W5_COMBINED` | `18` | Chọn **Tạo đơn nhiều sản phẩm**, gửi yêu cầu rồi xem bước thêm dòng có nhãn `A2 LLM Fallback`. Mở **Chi tiết lượt chạy** để phát lại. |
| **Test hội thoại nhớ phiên 2 lượt liên tiếp** | `W5_COMBINED` | `18` | Lượt 1: `Tạo thêm khách hàng tên Vũ Văn Bình, email binhvuvan2004@gmail.com, số điện thoại 0912345678.` → Lượt 2: `Đổi số của Vũ Văn Bình thành 0365913608.` |
| **Test chuẩn hóa đầu vào & trùng tên (`0 token LLM`)** | `M0` | `0` | Nhập `đổi trạng thái đơn ord-1003 sang đã iao` (tự sửa `ORD-1003` và `Đã giao`), hoặc tạo thêm 1 khách tên `Trần Hoa` rồi gõ `Đổi số điện thoại của Trần Hoa thành 0987654321` để kiểm tra nút chọn 1-click. |
| **Test chuỗi liên hoàn & lọc/xuất CSV** | `W5_ID` | `17` | Chọn **Khách mới → Đơn → Ticket** trong **Thêm ví dụ** hoặc chọn **Lọc & xuất CSV đơn hàng**. Mở tab **Đối chứng API Oracle** để xem kiểm chứng, gồm mã SHA-256 với yêu cầu xuất CSV. |
| **Test lỗi HTTP 400 & Fail-Fast** | `M0` | `0` | `Tạo khách hàng mới tên Nguyễn Văn Dũng, email nguyen.dung@example.com, số điện thoại 0987654321.` → Studio báo **Yêu cầu chưa hoàn tất** và hiển thị lý do trùng email. |
