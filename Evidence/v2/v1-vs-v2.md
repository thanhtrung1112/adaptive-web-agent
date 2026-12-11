# Đối chứng hiệu năng v1.0 → v2.0 (Hard/Soft Guard + Vietnamese Fallback + Unseen E2E)

- **Commit mã nguồn kiểm chứng:** `1bea61103a69095d54a154dcc7bcb53b68bd11e1` (`git_dirty: false`)

| Tập đánh giá | A1 (không LLM) | A2 v1.0 | A2 v2.0 | Chênh lệch A2 v2.0 vs A1 | Chọn nhầm | Chi phí A2 v2.0 |
|---|---:|---:|---:|---:|---:|---:|
| Dev (W9/W10 · 200 ca) | 197/200 (98.5%) | 197/200 (98.5%) | **200/200 (100.0%)** | +1.5 điểm % | 0 | $0.0016732 (3 calls) |
| Holdout (W11 · 80 ca) | 74/80 (92.5%) | 74/80 (92.5%) | **80/80 (100.0%)** | +7.5 điểm % | 0 | $0.0033008 (6 calls) |
| Stability frozen (W12 · 48 ca) | 42/48 (87.5%) | 42/48 (87.5%) | **48/48 (100.0%)** | +12.5 điểm % | 0 | $0.0030780 (6 calls) |
| Adversarial (12 ca · PI/Del/Syn) | 6/12 (50.0%) | — | **10/12 (83.3%)** | +33.3 điểm % | 0 | — |
| E2E Unseen NL → API/CSV (16 ca · s29/s47) | — | — | **16/16 (100.0%)** | — | — | $0.0126880 (31 calls) |
