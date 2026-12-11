# Báo cáo Benchmark Phân tích Ảnh & Xuất PES (`benchmark_windows_suite.py`)

- **Số mẫu kiểm thử:** `18` · **Suite:** `corpus_internal/windows_benchmark_suite.json` · **Quality Gate:** `/Users/thanhtuan/Documents/embroidery_tool/corpus_internal/quality-gate-internal.json.gz`
- **Model A:** `models/loai-mui.json.gz`
- **Model B:** `runs/internal-v2-cand1/loai-mui.json.gz` (`simplify_mode_b=none`)

## Tổng hợp So sánh A vs B (Tất cả mẫu & Mẫu cùng xuất được)

| Chỉ số | Bản A (All) | Bản B (All) | Bản A (Common OK) | Bản B (Common OK) |
|---|---:|---:|---:|---:|
| Xuất PES thành công | 18/18 | 18/18 | 18 | 18 |
| Số mẫu bị chặn | 0 | 0 | 0 | 0 |
| Số mẫu còn khe mô phỏng | 13 | 13 | 13 | 13 |
| Tổng số khe mô phỏng | 421 | 345 | 421 | 345 |
| Khe lớn nhất (mm²) | 10.176 | 10.176 | 10.176 | 10.176 |
| TRIM Underlay→Cover | 10 | 13 | 10 | 13 |
| Cắt chỉ TB / mẫu | 65.06 | 66.28 | 65.06 | 66.28 |
| Mũi dài nhất (mm) | 6.519 | 6.519 | 6.519 | 6.519 |
| IoU hình bóng trung vị | 0.9656 | 0.9654 | 0.9656 | 0.9654 |
| Thời gian xử lý TB (ms) | 14800.79 | 12462.55 | 14800.79 | 12462.55 |

- **Cải thiện (6):** C05, CUTE133, Design3, BE04_80mm, eval-deg-s2-bicycle-noto.clipart-0, eval-deg-s2-pickup-truck-noto.clipart-0
- **Thoái lui (0):** Không có
- **Không đổi (12):** EPN1214, EPN1217, BE01_80mm, BE02_80mm, BE03_80mm, BE05_22mm, phoenix-noto, honeybee-noto, black-bird-noto, dodo-fluent, eval-deg-s2-kick-scooter-noto.clipart-0, eval-deg-s2-racing-car-noto12.clipart-0

## Chi tiết từng mẫu (A vs B)

| Mẫu | Khổ | QG Status | B Preprocess | A OK | B OK | A Khe (max) | B Khe (max) | A TRIM | B TRIM | A IoU | B IoU |
|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `C05.PNG` | 80.0 | NEEDS_CLEANUP | none | OK | OK | 92 (6.805) | 90 (6.805) | 206 | 206 | 0.942 | 0.943 |
| `CUTE133.PNG` | 65.0 | NEEDS_CLEANUP | none | OK | OK | 53 (10.176) | 49 (10.176) | 174 | 190 | 0.939 | 0.946 |
| `Design3.PNG` | 80.0 | NEEDS_CLEANUP | none | OK | OK | 219 (4.773) | 154 (5.035) | 86 | 87 | 0.861 | 0.873 |
| `EPN1214.PNG` | 65.0 | NEEDS_CLEANUP | none | OK | OK | 1 (0.227) | 1 (0.227) | 92 | 97 | 0.954 | 0.954 |
| `EPN1217.PNG` | 80.0 | NEEDS_CLEANUP | none | OK | OK | 1 (1.91) | 1 (1.91) | 20 | 20 | 0.968 | 0.968 |
| `BE01.jpg` | 80.0 | READY_FLAT | none | OK | OK | 2 (0.391) | 2 (0.391) | 28 | 28 | 0.983 | 0.983 |
| `BE02.jpg` | 80.0 | READY_FLAT | none | OK | OK | 0 (0.0) | 0 (0.0) | 16 | 16 | 0.988 | 0.988 |
| `BE03.jpg` | 80.0 | READY_FLAT | none | OK | OK | 0 (0.0) | 0 (0.0) | 23 | 23 | 0.985 | 0.985 |
| `BE04.jpg` | 80.0 | READY_FLAT | none | OK | OK | 4 (1.059) | 3 (0.656) | 73 | 66 | 0.986 | 0.988 |
| `BE05.jpg` | 22.0 | READY_FLAT | none | OK | OK | 0 (0.0) | 0 (0.0) | 18 | 18 | 0.942 | 0.942 |
| `phoenix-noto.clipart.svg` | 80.0 | NEEDS_CLEANUP | none | OK | OK | 6 (2.188) | 6 (2.188) | 78 | 78 | 0.966 | 0.965 |
| `honeybee-noto.clipart.svg` | 80.0 | READY_FLAT | none | OK | OK | 16 (8.684) | 16 (8.684) | 23 | 23 | 0.917 | 0.917 |
| `black-bird-noto.clipart.svg` | 80.0 | READY_FLAT | none | OK | OK | 0 (0.0) | 0 (0.0) | 13 | 13 | 0.966 | 0.966 |
| `dodo-fluent.clipart.svg` | 80.0 | READY_FLAT | none | OK | OK | 0 (0.0) | 0 (0.0) | 19 | 19 | 0.958 | 0.958 |
| `eval-deg-s2-bicycle-noto.clipart-0.png` | 80.0 | NEEDS_CLEANUP | none | OK | OK | 14 (1.508) | 11 (1.5) | 93 | 100 | 0.987 | 0.986 |
| `eval-deg-s2-kick-scooter-noto.clipart-0.png` | 80.0 | NEEDS_CLEANUP | none | OK | OK | 10 (3.242) | 10 (3.242) | 131 | 131 | 0.987 | 0.987 |
| `eval-deg-s2-pickup-truck-noto.clipart-0.png` | 80.0 | NEEDS_CLEANUP | none | OK | OK | 2 (0.332) | 1 (0.332) | 47 | 47 | 0.987 | 0.987 |
| `eval-deg-s2-racing-car-noto12.clipart-0.png` | 80.0 | NEEDS_CLEANUP | none | OK | OK | 1 (0.152) | 1 (0.152) | 31 | 31 | 0.950 | 0.950 |
