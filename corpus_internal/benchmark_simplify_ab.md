# Báo cáo Benchmark Phân tích Ảnh & Xuất PES (`benchmark_windows_suite.py`)

- **Số mẫu kiểm thử:** `12` · **Suite:** `corpus_internal/simplify_ab_suite.json` · **Quality Gate:** `corpus_internal/quality-gate-internal.json.gz`
- **Model A:** `models/loai-mui.json.gz`
- **Model B:** `models/loai-mui.json.gz` (`simplify_mode_b=auto`)

## Tổng hợp So sánh A vs B (Tất cả mẫu & Mẫu cùng xuất được)

| Chỉ số | Bản A (All) | Bản B (All) | Bản A (Common OK) | Bản B (Common OK) |
|---|---:|---:|---:|---:|
| Xuất PES thành công | 12/12 | 12/12 | 12 | 12 |
| Số mẫu bị chặn | 0 | 0 | 0 | 0 |
| Số mẫu còn khe mô phỏng | 10 | 10 | 10 | 10 |
| Tổng số khe mô phỏng | 53 | 57 | 53 | 57 |
| Khe lớn nhất (mm²) | 79.816 | 32.625 | 79.816 | 32.625 |
| TRIM Underlay→Cover | 11 | 9 | 11 | 9 |
| Cắt chỉ TB / mẫu | 56.42 | 47.75 | 56.42 | 47.75 |
| Mũi dài nhất (mm) | 6.528 | 6.528 | 6.528 | 6.528 |
| IoU hình bóng trung vị | 0.9835 | 0.981 | 0.9835 | 0.981 |
| Thời gian xử lý TB (ms) | 10219.18 | 8671.09 | 10219.18 | 8671.09 |

- **Cải thiện (3):** eval-deg-s2-bicycle-noto.clipart-0, eval-deg-s2-kick-scooter-noto.clipart-0, eval-deg-s2-racing-car-noto12.clipart-0
- **Thoái lui (2):** BE06, eval-deg-s2-pickup-truck-noto.clipart-0
- **Không đổi (7):** BE01, BE02, BE03, BE04, BE05, BE07, BE08

## Chi tiết từng mẫu (A vs B)

| Mẫu | Khổ | QG Status | B Preprocess | A OK | B OK | A Khe (max) | B Khe (max) | A TRIM | B TRIM | A IoU | B IoU |
|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `BE01.jpg` | 80.0 | READY_FLAT | direct | OK | OK | 2 (0.391) | 2 (0.391) | 28 | 28 | 0.983 | 0.983 |
| `BE02.jpg` | 80.0 | READY_FLAT | direct | OK | OK | 0 (0.0) | 0 (0.0) | 16 | 16 | 0.988 | 0.988 |
| `BE03.jpg` | 80.0 | READY_FLAT | direct | OK | OK | 0 (0.0) | 0 (0.0) | 27 | 27 | 0.988 | 0.988 |
| `BE04.jpg` | 80.0 | READY_FLAT | direct | OK | OK | 4 (1.059) | 4 (1.059) | 73 | 73 | 0.986 | 0.986 |
| `BE05.jpg` | 80.0 | READY_FLAT | direct | OK | OK | 3 (1.914) | 3 (1.914) | 71 | 71 | 0.988 | 0.988 |
| `BE06.jpg` | 80.0 | NEEDS_CLEANUP | flat_simplify | OK | OK | 4 (1.43) | 16 (1.852) | 34 | 49 | 0.985 | 0.980 |
| `BE07.jpg` | 80.0 | READY_FLAT | direct | OK | OK | 1 (0.652) | 1 (0.652) | 33 | 33 | 0.984 | 0.984 |
| `BE08.jpg` | 80.0 | READY_FLAT | direct | OK | OK | 16 (2.551) | 16 (2.551) | 93 | 93 | 0.980 | 0.980 |
| `eval-deg-s2-bicycle-noto.clipart-0.png` | 80.0 | NEEDS_CLEANUP | flat_simplify | OK | OK | 7 (1.293) | 6 (32.625) | 93 | 36 | 0.219 | 0.531 |
| `eval-deg-s2-kick-scooter-noto.clipart-0.png` | 80.0 | NEEDS_CLEANUP | flat_simplify | OK | OK | 7 (3.242) | 4 (0.738) | 131 | 47 | 0.220 | 0.882 |
| `eval-deg-s2-pickup-truck-noto.clipart-0.png` | 80.0 | NEEDS_CLEANUP | flat_simplify | OK | OK | 2 (0.332) | 4 (1.133) | 47 | 70 | 0.631 | 0.966 |
| `eval-deg-s2-racing-car-noto12.clipart-0.png` | 80.0 | NEEDS_CLEANUP | flat_simplify | OK | OK | 7 (79.816) | 1 (0.125) | 31 | 30 | 0.845 | 0.954 |
