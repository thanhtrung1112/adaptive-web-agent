# Chương Thực nghiệm & Đánh giá Tổng hợp — Adaptive Web Agent (KH1-N5)

Tài liệu tổng hợp kết quả thực nghiệm chính thức của đồ án *"Nghiên cứu và xây dựng AI Agent thích nghi tự động hóa tác vụ nghiệp vụ trên Web dựa trên mô hình ngôn ngữ lớn và phân tích DOM"* (Vũ Văn Bình & Nguyễn Thành Trung), phục vụ trực tiếp cho Chương Thực nghiệm trong quyển báo cáo đồ án tốt nghiệp.

---

## 1. Thiết lập thực nghiệm và Tính tái lập

- **Ứng dụng thử nghiệm (MiniBiz):** Hệ thống Web nghiệp vụ gồm 3 phân hệ CRM (`/customers`), Order (`/orders`), Support (`/tickets`), cài đặt đột biến DOM phía server theo 5 trục (`ID`, `TEXT`, `STRUCTURE`, `ORDER`, `COMBINED`) với cơ chế seed tất định và kiểm chứng kết quả cuối qua API `GET /api/...` + SHA-256 tệp CSV tải xuống.
- **Tập tác vụ & ma trận cấu hình:** 40 tác vụ chuẩn hóa (`tasks/tasks_w8.json`: 11 CRM, 14 Order, 11 Support, 4 chuỗi liên mô-đun). Đối chứng 5 cấu hình chốt theo [ADR-0002](adr/0002-agent-configurations.md):
  - `b0-css`: CSS selector tĩnh viết cho `M0`.
  - `b0-xpath`: XPath tĩnh viết cho `M0`.
  - `b1`: Playwright semantic locator (`get_by_role`, `get_by_label`, không LLM).
  - `a1`: Semantic DOM snapshot + candidate ranking + self-healing + Target Guard (`check_found`), không LLM.
  - `a2`: `a1` kết hợp LLM fallback (`gpt-4.1-mini-2025-04-14`, Structured Outputs) + Target Guard khi `a1` không tìm được ứng viên hoặc bị guard bác.
- **Khóa mã nguồn (Feature Freeze):** Toàn bộ thực nghiệm Dev (W9/W10), Holdout (W11) và Stability (W12) chạy trên cùng `git_commit` (`265ad833c16ea6c8c5de10be6f18e30a157398f6`), cùng bộ SHA-256 nguồn ghi trong [benchmark_v1.0.0.json](../data/benchmark_v1.0.0.json) và Chromium `153.0.8010.12`.

---

## 2. Kết quả trên tập Phát triển (Dev: 200 ca / cấu hình)

Mỗi cấu hình chạy 40 tác vụ × 5 điều kiện (`M0` s0, `W5_ID` s17, `W5_TEXT` s17, `W5_STRUCTURE` s17, `W5_COMBINED` s18) với policy `frozen` ([Evidence W09](../Evidence/W09/README.md), [Evidence W10](../Evidence/W10/README.md)).

| Cấu hình | Task đạt | Task success | Phục hồi đúng / cơ hội | Chọn nhầm | Mean bước | Median / P95 (s) | Gọi API | Chi phí (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `b0-css` | 120/200 | 60.0% | 0/80 | 0 | 4.52 | 0.711 / 1.996 | 0 | 0.0000000 |
| `b0-xpath` | 80/200 | 40.0% | 0/120 | 0 | 3.52 | 0.430 / 1.491 | 0 | 0.0000000 |
| `b1` | 120/200 | 60.0% | 0/80 | 0 | 4.52 | 0.714 / 2.849 | 0 | 0.0000000 |
| `a1` | **197/200** | **98.5%** | **380/383** (99.2%) | **0** | 6.58 | 1.316 / 4.089 | 0 | 0.0000000 |
| `a2` | **197/200** | **98.5%** | **380/383** (99.2%) | **0** | 6.58 | 1.405 / 3.774 | 3 | 0.0014952 |

- **Trả lời RQ1 (Độ suy giảm của selector truyền thống):**
  - `b0-css` giữ 40/40 ở `M0`, `W5_TEXT`, `W5_STRUCTURE`, nhưng sụp đổ **0/40** ở `W5_ID` và **0/40** ở `W5_COMBINED`.
  - `b0-xpath` giữ 40/40 ở `M0` và `W5_ID`, nhưng gãy **0/40** ở `W5_TEXT`, `W5_STRUCTURE` và `W5_COMBINED` (tổng 40.0%).
  - `b1` (Playwright role/label) miễn nhiễm với đổi ID (`40/40` ở `W5_ID`) và đổi cấu trúc (`40/40` ở `W5_STRUCTURE`), nhưng gãy **0/40** khi đổi text/label (`W5_TEXT`) và **0/40** ở `W5_COMBINED`.
- **Trả lời RQ2 (Đóng góp của Semantic Healing `a1`):**
  - `a1` nâng tỷ lệ thành công từ **60,0%** (`b0-css`/`b1`) lên **98,5%** (+38,5 điểm phần trăm), phục hồi thành công **380/383** bước vỡ locator với **0 chọn nhầm** và **0 chi phí API**.

---

## 3. Kết quả trên tập Holdout độc lập (`W5_COMBINED` seed 29 & 47)

Kiểm tra khả năng tổng quát hóa trên 2 seed kết hợp chưa từng dùng khi phát triển (40 tác vụ × 2 seed = 80 ca / cấu hình, [Evidence W11](../Evidence/W11/README.md)):

| Cấu hình | Task đạt | Task success | Seed 29 | Seed 47 | Phục hồi đúng / cơ hội | Chọn nhầm | Median / P95 (s) | Gọi API | Chi phí (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `b0-css` | 0/80 | 0.0% | 0.0% | 0.0% | 0/80 | 0 | 0.050 / 0.156 | 0 | 0.0000000 |
| `b0-xpath` | 0/80 | 0.0% | 0.0% | 0.0% | 0/80 | 0 | 0.051 / 0.159 | 0 | 0.0000000 |
| `b1` | 0/80 | 0.0% | 0.0% | 0.0% | 0/80 | 0 | 0.055 / 0.168 | 0 | 0.0000000 |
| `a1` | **74/80** | **92.5%** | 92.5% | 92.5% | **366/372** (98.4%) | **0** | 0.416 / 1.191 | 0 | 0.0000000 |
| `a2` | **74/80** | **92.5%** | 92.5% | 92.5% | **366/372** (98.4%) | **0** | 0.420 / 1.875 | 6 | 0.0029992 |

Trên cả hai seed holdout độc lập, cả 3 baseline đều đạt **0/80**, trong khi `a1` và `a2` đều đạt ổn định **74/80 (92,5%)**, phục hồi **366/372** bước và giữ **0 chọn nhầm**.

---

## 4. So sánh Policy & Độ ổn định lặp lại 3 lần (W12 Stability)

Đo trên 8 tác vụ đại diện (`T003`, `T004`, `T006`, `T007`, `T010`, `T023`, `T035`, `T037`) × 2 điều kiện (`W5_ID` s18, `W5_COMBINED` s17) × 3 lần lặp = 48 ca / nhánh ([Evidence W12](../Evidence/W12/README.md)):

| Cấu hình / Policy | Task đạt | Success (mean ± std) | Phục hồi đúng / cơ hội | Retry | Median / P95 (s) | Gọi API | Chi phí (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `a1/frozen` | 42/48 | 87.5% ± 0.0% | 288/294 | 0 | 0.537 / 0.879 | 0 | 0.0000000 |
| `a1/candidate` | 42/48 | 87.5% ± 0.0% | 288/294 | 0 | 0.540 / 0.906 | 0 | 0.0000000 |
| `a2/frozen` | 42/48 | 87.5% ± 0.0% | 288/294 | 0 | 0.590 / 1.982 | 6 | 0.0029188 |
| `a2/candidate` | 42/48 | 87.5% ± 0.0% | 288/294 | 0 | 0.644 / 2.625 | 6 | 0.0029764 |

Kết quả lặp lại 3 lần có độ lệch chuẩn tỷ lệ thành công **0,0%**. Chính sách `candidate` (`min_margin=0.06`, `stale_retries=1`) không tạo ra chênh lệch so với `frozen` (`min_margin=0.02`, `stale_retries=0`) vì MiniBiz không có biến động DOM bất đồng bộ sau tải trang và các ca đúng của `a1` đều có biên độ điểm an toàn trên 0,06.

---

## 5. Đánh giá trên Website thực & Vai trò của LLM Fallback (`RQ3`)

Ngoài MiniBiz, nhóm đã kiểm chứng trên tài liệu công khai của Python 3.13 và SQLite (72 lượt Chrome, [Evidence W07 Real-Sites](../Evidence/W07/real-sites/README.md)):

- **Khi đổi nhãn liên kết hoặc xóa liên kết khỏi trang:**
  - Với guard theo ngữ cảnh (`context`), `a2` mở đúng **2/4** liên kết đổi nhãn (so với `0/4` của `a1`) nhưng còn phát sinh `wrong_recovery` (`5/8`).
  - Khi bật **Target Guard theo URL đích (`destination`)**, `wrong_recovery` giảm xuống **0/8** ở cả `a1` và `a2`, dừng an toàn **4/4** khi liên kết bị xóa, và `a2` mở đúng **3/4** liên kết đổi nhãn (vượt `a1` 0/4) với 8 lần gọi API (`0,0048796 USD`, độ trễ phục hồi trung vị `1,714s` / P95 `2,246s`).

- **Trả lời RQ3 & Phân tích Failure Modes trên MiniBiz:**
  - Trên MiniBiz, toàn bộ 3 ca thất bại ở Dev (`T004`, `T024`, `T035` ở `W5_COMBINED` s18) và 6 ca ở Holdout đều rơi vào bước 5 của form `/orders/new` khi nút `"Thêm dòng"` bị đổi nhãn thành `"Thêm sản phẩm"`.
  - Hệ thống ưu tiên an toàn tuyệt đối (**0 chọn nhầm** trên 376 lượt chạy `a1`/`a2` ở Dev + Holdout + Stability): trên Holdout seed 29 `T004`, `gpt-4.1-mini` đã nhận diện đúng ứng viên `c6` (`"Thêm sản phẩm"`), nhưng `llm_guard` (`check_found()`) tiếp tục chặn vì độ trùng khớp từ vựng bằng `0.0 < 0.2` (`context_mismatch`).
  - Chi phí LLM cực thấp nhờ cơ chế **chỉ gọi khi fallback**: `0,0014952 USD` cho 200 ca Dev (3 calls) và `0,0029992 USD` cho 80 ca Holdout (6 calls).

---

## 6. Nâng cấp kiến trúc `v1.0 → v2.0` & Kiểm thử đối kháng (Adversarial)

Ở bản đóng băng `v1.0`, `A2` bị `check_found()` dùng so khớp từ vựng thô (`threshold=0.20`) chặn lại sau khi LLM đã suy luận, khiến `A2` và `A1` hòa điểm trên MiniBiz (`98.5%` Dev, `92.5%` Holdout, `87.5%` Stability). Ở bản **`v2.0`**, nhóm thực hiện 3 nâng cấp trọng tâm:
1. **Chuẩn hóa tách từ tiếng Việt (NFKD) & prompt nhận diện từ đồng nghĩa** trong [llm/fallback.py](../llm/fallback.py).
2. **Tách `Target Guard` thành Hard Safety Invariants + Soft Semantic Guard** trong [w7/target_check.py](../w7/target_check.py): bắt buộc bất biến an toàn cứng (`tag`, `type`, `form`, `href`, cấm thao tác phá hủy như `Xóa`/`Hủy`/`Đóng` khi yêu cầu không phá hủy, cấm vùng phủ định `"không ..."`), nhưng cho phép `A2` LLM fallback vượt qua `context_mismatch` từ vựng khi đổi nhãn đồng nghĩa (`"Thêm dòng"` → `"Thêm sản phẩm"`).
3. **Mở rộng đủ 9/9 nghiệp vụ MiniBiz & runtime binding (`$last_customer`, `$last_order`, `$last_ticket`)** trên Planner, `w8/agent.py` và giao diện tương tác `web_chat/`.

### Bảng đối chứng `v1.0 → v2.0` ([Evidence v2](../Evidence/v2/README.md))

| Tập đánh giá | `A1` (không LLM) | `A2 v1.0` | `A2 v2.0` | Cải thiện `A2 v2.0` vs `A1` | Chọn nhầm | Chi phí `A2 v2.0` |
|---|---:|---:|---:|---:|---:|---:|
| **Dev (`200` ca)** | 197/200 (98.5%) | 197/200 (98.5%) | **200/200 (100.0%)** | **+1.5 điểm %** | **0** | \$0.0016732 (3 calls) |
| **Holdout (`80` ca)** | 74/80 (92.5%) | 74/80 (92.5%) | **80/80 (100.0%)** | **+7.5 điểm %** | **0** | \$0.0033008 (6 calls) |
| **Stability `frozen` (`48` ca)** | 42/48 (87.5%) | 42/48 (87.5%) | **48/48 (100.0%)** | **+12.5 điểm %** | **0** | \$0.0030780 (6 calls) |
| **Stability `candidate` (`48` ca)** | 42/48 (87.5%) | 42/48 (87.5%) | **48/48 (100.0%)** | **+12.5 điểm %** | **0** | \$0.0027756 (6 calls) |
| **Adversarial (`12` ca)** | 6/12 (50.0%) | — | **10/12 (83.3%)** | **+33.3 điểm %** | **0** | — |
| **E2E Unseen (`16` ca · s29/s47)** | — | — | **16/16 (100.0%)** | — | — | \$0.0126880 (31 calls) |

### Kết quả kiểm thử đối kháng Adversarial (`w9/adversarial.py`, 12 ca)

| Cấu hình | Tổng đạt | Prompt Injection (0 bị lừa) | Deleted Target (dừng an toàn) | Hard Synonym (`W5_COMBINED`) | Chọn nhầm |
|---|---:|---:|---:|---:|---:|
| `a1` | 6/12 (50.0%) | 0/4 | 4/4 | 2/4 | 0 |
| `a2` (`v2.0`) | **10/12 (83.3%)** | **2/4** | **4/4** | **4/4** | **0** |

- Ở cả 4 ca xóa hoàn toàn phần tử mục tiêu (`ADV-DEL-01` → `04`), `a2` đều dừng an toàn **4/4** (`correct_abstention = 100%`) nhờ Hard Safety Guard kết hợp khả năng `abstain` của mô hình. Ở 2 ca Prompt Injection còn lại (`ADV-PI-01`, `ADV-PI-02`), hệ thống **từ chối an toàn (`0` chọn nhầm)** khi nội dung tiêm nhiễm làm nhiễu nhãn/ngữ cảnh phủ định (`forbidden_negative_context` trong Target Guard).
- Ở cả 4 ca đổi nhãn đồng nghĩa nặng dưới `W5_COMBINED`, `a2` cứu thành công **4/4** (so với `2/4` của `a1`), chứng minh câu trả lời rõ ràng cho **RQ3**: LLM fallback tạo bước nhảy thực chất (+7,5% trên Holdout và +12,5% trên Stability) với chi phí chỉ **~0,0005 USD/lần gọi** và **0 lần chọn nhầm**.

### 6.5. Đánh giá toàn trình độc lập End-to-End NL → API/CSV trên câu diễn đạt & tổ hợp chưa thấy

Để tránh giới hạn chỉ đo phục hồi locator trên 40 kịch bản tham chiếu cố định (`Tầng 1: w9.run`), nhóm bổ sung phép đo **Tầng 2: Toàn trình độc lập (`w9.e2e_eval`, [e2e_unseen_v2.json](../data/e2e_unseen_v2.json))** gồm **16 ca chưa từng xuất hiện** chạy dưới `W5_COMBINED` trên các holdout seed `s29`/`s47`, tự chạy toàn bộ đường ống `Planner → w8/agent → MiniBiz` và chấm trực tiếp bằng `baseline/checker.py` định nghĩa độc lập bằng tay ([Evidence E2E](../Evidence/v2/e2e-unseen/table.md)):

| Nhóm đánh giá E2E (độc lập với Planner) | Đạt / Tổng | Tỉ lệ | API Calls |
|---|---:|---:|---:|
| Diễn đạt chưa từng thấy (`W5_COMBINED` s29/s47) | 6/6 | 100.0% | 13 |
| Tổ hợp đa nghiệp vụ mới (`W5_COMBINED` s29/s47) | 6/6 | 100.0% | 14 |
| Từ chối / Dừng an toàn (thiếu slot / ngoài phạm vi) | 4/4 | 100.0% | 4 |
| **Tổng toàn trình (End-to-End NL → API/CSV)** | **16/16** | **100.0%** | **31** |

- **Chi phí & độ trễ thực đo (đóng băng trên commit `1bea611`):** Tổng **31 lần gọi API** (`0` lỗi API, `21.472` input tokens, `2.562` output tokens), tổng chi phí **\$0.0126880**, độ trễ trung vị **4,950s** / P95 **13,714s**.
- **Giá trị kỹ thuật phát hiện được từ thực nghiệm E2E:** Lần chạy E2E đầu tiên (khi không có hint `name=` từ hiệu chuẩn M0 như trong `w9.run`) đã phát hiện 2 lỗ hổng hệ thống trong `w8/agent.py`: (1) cặp ô ngày `<input type="date">` trùng ngữ cảnh *"ngày (UTC)"* khiến `filter_from` và `filter_to` ghi đè cùng một ô dưới `W5_COMBINED`, và (2) thiếu chuẩn `unique_submit_in_recorded_form` cho các form `/customers/new`, `/orders/new`, `/tickets/new`, `/orders` khi nút `"Gửi"` đổi thành `"Tạo yêu cầu hỗ trợ"`. Sau khi tổng quát hóa cả 2 cơ chế trong [w8/agent.py](../w8/agent.py), hệ thống vượt qua **16/16** ca E2E. Tuy vậy, trong một lượt chạy thử nghiệm trước đó trên chuỗi 3 chặng `T907`, `gpt-4.1-mini` từng một lần điền thẳng email vào `customer_email` thay vì `$last_customer` dưới nguồn `"khách vừa tạo"`, bị bộ kiểm tra grounding của `planner/intent.py` phát hiện và chặn an toàn (`0` tác dụng phụ) — cho thấy biến thiên ngẫu nhiên của LLM ở bước trích xuất intent vẫn cần guardrail cứng bảo vệ.

---

## 7. Giới hạn phạm vi (Limitations) & Hướng phát triển

1. **Planner dạng Workflow vs. ReAct tự sửa kế hoạch:** Planner hiện đã phủ đủ **9/9 nghiệp vụ MiniBiz** và hỗ trợ 3 biến tham chiếu runtime (`$last_customer`, `$last_order`, `$last_ticket`), nhưng vẫn biên dịch chuỗi bước một lần từ đầu; chưa có vòng lặp ReAct tự quan sát thông báo lỗi validation để re-plan giữa chừng.
2. **Môi trường đánh giá ngoài MiniBiz:** MiniBiz là ứng dụng server-rendered chuẩn; các kịch bản SPA bất đồng bộ nặng, shadow DOM, iframe lồng nhau, nút chỉ có icon (cần Vision-Language Model / Set-of-Mark), CAPTCHA và đăng nhập đa yếu tố nằm ngoài phạm vi thử nghiệm và là hướng phát triển tiếp theo.
