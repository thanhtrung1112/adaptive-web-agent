# W11 · Đánh giá độ bền trên tập Holdout (`W5_COMBINED` seed 29 & 47)

Kiểm chứng tính tổng quát sau khi Feature Freeze (cùng `git_commit` và `source_sha256_lf` với W9) trên 40 tác vụ MiniBiz × 2 seed chưa từng dùng khi phát triển (`W5_COMBINED` seed 29 và 47 = 80 ca / cấu hình). [Báo cáo tuần W11](../../docs/weekly/W11.md)

## Tệp đối chiếu

- [Bảng tổng hợp Holdout](table.md), [báo cáo JSON đầy đủ](holdout.json) và [biểu đồ task success](holdout-success.png).
- [CSV Holdout local](holdout-local/results.csv), [summary](holdout-local/summary.json) và [metadata](holdout-local/metadata.json) (`b0-css`, `b0-xpath`, `b1`, `a1`).
- [CSV Holdout live](holdout-live/results.csv), [summary](holdout-live/summary.json), [metadata](holdout-live/metadata.json) và [audit API đã lược ID phản hồi](holdout-live/llm-calls.jsonl) (`a2`).

## Chạy lại

```powershell
.\.venv\Scripts\python.exe -m w9.run --profile holdout --configs b0-css b0-xpath b1 a1 --output runs/w11-holdout-local-repro
.\.venv\Scripts\python.exe -m w9.run --profile holdout --configs a2 --max-requests 120 --output runs/w11-holdout-live-repro
.\.venv\Scripts\python.exe -m w9.analysis w11 --runs runs/w11-holdout-local-repro runs/w11-holdout-live-repro --output runs/w11-package-repro --figure
```
