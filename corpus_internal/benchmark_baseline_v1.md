# Báo cáo Benchmark Phân tích Ảnh & Xuất PES (`benchmark_windows_suite.py`)

- **Số mẫu kiểm thử:** `18` · **Suite:** `corpus_internal/windows_benchmark_suite.json` · **Quality Gate:** `/Users/thanhtuan/Documents/embroidery_tool/corpus_internal/quality-gate-internal.json.gz`
- **Model A:** `models/loai-mui.json.gz`

## Tổng hợp Baseline

| Chỉ số | Giá trị |
|---|---:|
| Xuất PES thành công | 16/18 |
| Số mẫu bị chặn | 2 |
| Số mẫu còn khe mô phỏng | 13 |
| Tổng số khe mô phỏng | 421 |
| Khe lớn nhất (mm²) | 10.176 |
| TRIM Underlay→Cover | 9 |
| Cắt chỉ TB / mẫu | 71.19 |
| Mũi dài nhất (mm) | 6.519 |
| IoU hình bóng trung vị | 0.9669 |
| Thời gian xử lý TB (ms) | 9982.04 |
| Peak traced RAM (MB) | 189.21 |

## Chi tiết từng mẫu

| Mẫu | Khổ | Vải | QG Status | Trạng thái | Vùng | Màu | Số mũi | TRIM (U2C) | Khe (max mm²) | IoU | Thời gian (ms) |
|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `C05.PNG` | 80.0 | Cotton | NEEDS_CLEANUP | OK | 149 | 12 | 23640 | 206 (1) | 92 (6.805) | 0.942 | 25774.6 |
| `CUTE133.PNG` | 65.0 | Pique | NEEDS_CLEANUP | OK | 150 | 12 | 37842 | 174 (0) | 53 (10.176) | 0.939 | 30178.7 |
| `Design3.PNG` | 80.0 | Cotton | NEEDS_CLEANUP | OK | 12 | 7 | 30005 | 86 (0) | 219 (4.773) | 0.861 | 23910.1 |
| `EPN1214.PNG` | 65.0 | Pique | NEEDS_CLEANUP | OK | 10 | 4 | 7536 | 92 (2) | 1 (0.227) | 0.954 | 8406.9 |
| `EPN1217.PNG` | 80.0 | Cotton | NEEDS_CLEANUP | OK | 5 | 4 | 7149 | 20 (3) | 1 (1.91) | 0.968 | 7058.3 |
| `BE01.jpg` | 80.0 | Cotton | READY_FLAT | OK | 14 | 5 | 6350 | 28 (0) | 2 (0.391) | 0.983 | 6724.2 |
| `BE02.jpg` | 80.0 | Cotton | READY_FLAT | OK | 27 | 6 | 9046 | 16 (0) | 0 (0.0) | 0.988 | 5852.2 |
| `BE03.jpg` | 80.0 | Jersey | READY_FLAT | OK | 17 | 6 | 10795 | 23 (0) | 0 (0.0) | 0.985 | 4166.5 |
| `BE04.jpg` | 80.0 | Cotton | READY_FLAT | OK | 45 | 5 | 17866 | 73 (0) | 4 (1.059) | 0.986 | 7722.5 |
| `BE05.jpg` | 22.0 | Cotton | READY_FLAT | OK | 18 | 5 | 3178 | 18 (0) | 0 (0.0) | 0.942 | 1694.5 |
| `phoenix-noto.clipart.svg` | 80.0 | Cotton | NEEDS_CLEANUP | OK | 63 | 12 | 13636 | 78 (0) | 6 (2.188) | 0.966 | 7667.4 |
| `honeybee-noto.clipart.svg` | 80.0 | Cotton | READY_FLAT | OK | 23 | 11 | 7574 | 23 (0) | 16 (8.684) | 0.917 | 4271.8 |
| `black-bird-noto.clipart.svg` | 80.0 | Cotton | READY_FLAT | BLOCK: No module named 'pathops' | 0 | 0 | 0 | 0 (0) | 0 (0.0) | 0.000 | 143.9 |
| `dodo-fluent.clipart.svg` | 80.0 | Cotton | READY_FLAT | BLOCK: No module named 'pathops' | 0 | 0 | 0 | 0 (0) | 0 (0.0) | 0.000 | 135.7 |
| `eval-deg-s2-bicycle-noto.clipart-0.png` | 80.0 | Cotton | NEEDS_CLEANUP | OK | 14 | 5 | 19217 | 93 (0) | 14 (1.508) | 0.987 | 16074.4 |
| `eval-deg-s2-kick-scooter-noto.clipart-0.png` | 80.0 | Cotton | NEEDS_CLEANUP | OK | 17 | 7 | 17611 | 131 (1) | 10 (3.242) | 0.987 | 17776.6 |
| `eval-deg-s2-pickup-truck-noto.clipart-0.png` | 80.0 | Cotton | NEEDS_CLEANUP | OK | 13 | 8 | 10829 | 47 (2) | 2 (0.332) | 0.987 | 8104.0 |
| `eval-deg-s2-racing-car-noto12.clipart-0.png` | 80.0 | Cotton | NEEDS_CLEANUP | OK | 11 | 6 | 5287 | 31 (0) | 1 (0.152) | 0.950 | 4014.4 |
