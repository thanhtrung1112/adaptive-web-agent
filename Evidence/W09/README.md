# W09 · Ablation trên tập phát triển

Phép đo chạy 40 tác vụ MiniBiz với policy `frozen`, cùng kế hoạch thao tác và bộ chấm API/CSV. Mỗi cấu hình có 200 ca trên M0, ID, TEXT, STRUCTURE và COMBINED. [Giao thức và định nghĩa chỉ số](../../docs/weekly/W9.md)

## Tệp đối chiếu

- [Bảng ablation](table.md), [số liệu theo từng mutation](ablation.json) và [biểu đồ task success](task-success.png).
- [CSV từng ca](dev-local/results.csv), [summary của runner](dev-local/summary.json) và [metadata nguồn đo](dev-local/metadata.json) cho B0-CSS, B0-XPath, B1 và A1.
- [CSV từng ca](dev-live/results.csv), [summary](dev-live/summary.json), [metadata nguồn đo](dev-live/metadata.json) và [audit API đã lược ID phản hồi](dev-live/llm-calls.jsonl) cho A2.
- [Danh mục trace mẫu](trace-samples.json), [môi trường đo](environment.json) và [log kiểm thử](test-results.txt). Trace mẫu giữ nguyên đường dẫn tương đối ghi trong CSV. Hai thư mục chạy gốc `runs/w9-dev-local-20261203/` và `runs/w9-dev-live-20261203/` lưu toàn bộ trace và observation.

## Chạy lại

Từ thư mục gốc repo, cài `requirements-lock.txt`, `requirements-w7.txt` và Chromium của Playwright. Dùng thư mục output mới cho từng lệnh. Nguồn đo được xác định bằng `git_commit` trong metadata. Khi tái lập số liệu, checkout SHA đó trong checkout dùng riêng cho benchmark.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -r requirements-w7.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m w9.run --profile dev --configs b0-css b0-xpath b1 a1 --output runs/w9-dev-local-repro
```

A2 cần OpenAI API và gửi yêu cầu nghiệp vụ cùng đặc trưng ứng viên DOM của dữ liệu mẫu MiniBiz khi kích hoạt fallback. Sau khi có quyền gửi dữ liệu, cấu hình khóa cục bộ bằng `.env` và chạy cùng SHA, Chromium, task, mutation, seed và policy với lượt local.

```powershell
.\.venv\Scripts\python.exe -m w9.run --profile dev --configs a2 --max-requests 80 --output runs/w9-dev-live-repro
```

Từ checkout có `w9/report.py`, chạy lệnh dưới đây để lập bảng và JSON từ dữ liệu đã lưu. Tùy chọn `--figure` cần Matplotlib.

```powershell
.\.venv\Scripts\python.exe -m pip install matplotlib
.\.venv\Scripts\python.exe -m w9.report Evidence/W09/dev-local Evidence/W09/dev-live --output runs/w9-ablation-repro --figure
```
