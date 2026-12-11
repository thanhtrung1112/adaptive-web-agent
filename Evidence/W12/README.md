# W12 · Thử nghiệm ổn định lặp lại 3 lần & So sánh Policy (`frozen` vs `candidate`)

Đo độ ổn định qua 3 lần lặp độc lập trên 8 tác vụ đại diện (`T003`, `T004`, `T006`, `T007`, `T010`, `T023`, `T035`, `T037`) × 2 điều kiện (`W5_ID` seed 18, `W5_COMBINED` seed 17) × 2 policy (`frozen`, `candidate`), tổng 96 lượt cho `a1` và 96 lượt cho `a2`. [Báo cáo tuần W12](../../docs/weekly/W12.md)

## Tệp đối chiếu

- [Bảng tổng hợp Stability](table.md), [báo cáo JSON đầy đủ](stability.json) và [biểu đồ ổn định](stability.png).
- [CSV Stability local](stability-local/results.csv), [summary](stability-local/summary.json) và [metadata](stability-local/metadata.json) (`a1`).
- [CSV Stability live](stability-live/results.csv), [summary](stability-live/summary.json), [metadata](stability-live/metadata.json) và [audit API đã lược ID phản hồi](stability-live/llm-calls.jsonl) (`a2`).

## Chạy lại

```powershell
.\.venv\Scripts\python.exe -m w9.run --profile stability --configs a1 --output runs/w12-stability-local-repro
.\.venv\Scripts\python.exe -m w9.run --profile stability --configs a2 --max-requests 120 --output runs/w12-stability-live-repro
.\.venv\Scripts\python.exe -m w9.analysis w12 --runs runs/w12-stability-local-repro runs/w12-stability-live-repro --output runs/w12-package-repro --figure
```
