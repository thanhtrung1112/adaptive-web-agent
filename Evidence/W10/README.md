# W10 · Phân tích độ trễ, chi phí token và failure modes

Tổng hợp và phân tích từ hai lượt chạy đã kiểm chứng của W9 trên tập dev MiniBiz (40 tác vụ × 5 điều kiện = 200 ca / cấu hình, tổng 1.000 lượt). [Báo cáo tuần W10](../../docs/weekly/W10.md)

## Tệp đối chiếu

- [Bảng độ trễ, token/chi phí và lỗi](table.md)
- [Phân tích failure modes theo cấu hình và mutation](failure-modes.md)
- [Báo cáo JSON đầy đủ](w10-analysis.json)
- [Biểu đồ độ trễ và phân bố lỗi](latency-failure.png)

## Chạy lại phân tích

Từ thư mục gốc repo:

```powershell
.\.venv\Scripts\python.exe -m w9.analysis w10 --local Evidence/W09/dev-local --live Evidence/W09/dev-live --output runs/w10-repro --figure
```
