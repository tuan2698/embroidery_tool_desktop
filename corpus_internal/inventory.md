# Kiểm kê Dữ liệu Nội bộ Xưởng (`corpus_internal/`)

Tài liệu này được tạo tự động bởi `tools/build_internal_manifest.py` (không sao chép file nhị phân bản quyền vào Git).

## 1. Tổng hợp Kho PES / EMB / Artwork Sẵn có

- **Tổng file `.PES` tìm thấy:** `529` (trùng byte SHA-256: `122` → **duy nhất: `407`**; đọc được vùng: **`407`**).
- **Số họ thiết kế độc lập (`group_designs`):** `359`.
- **Phân bổ split chống rò rỉ họ thiết kế (PES xưởng):** `train=267 PES (251 họ)`, `dev=76 PES (54 họ)`, `acceptance=64 PES (54 họ)`.
- **Tổng file `.EMB` tìm thấy:** `105` (chưa có PES cùng tên: `29`).
- **SVG nguồn mở sạch trong `mau_theu_geneva` (`clean-s2-svg` — Noto Apache-2.0 / Fluent MIT):** **`53`** file (dùng được cho cả bản thương mại về sau khi tự số hóa lại!).
- **SVG Twemoji `CC-BY-4.0` trong `mau_theu_geneva`:** `31` file.

### Chi tiết theo từng thư mục

| Thư mục | PES tìm thấy | PES duy nhất | PES đọc được | Nhóm bản quyền (`source_tier`) |
|---|---:|---:|---:|---|
| `mau_theu` | 94 | 94 | 94 | `internal-studio-pes-image` |
| `mau_theu_2` | 25 | 25 | 25 | `internal-studio-pes-brand-quarantined` (chỉ nội bộ) |
| `mau_theu_3` | 326 | 204 | 204 | `internal-studio-pes-image` |
| `mau_theu_geneva` | 84 | 84 | 84 | `geneva-pes-sa` (PES CC-BY-SA) + `clean-s2-svg` (SVG Noto/Fluent) |

### Thống kê theo thẻ nguồn (`source_tier`)

- `geneva-pes-sa`: **84** PES
- `internal-studio-pes-brand-quarantined`: **25** PES
- `internal-studio-pes-image`: **298** PES

## 2. Corpus Synthetic Toán học (`corpus_internal/synthetic/`)

- **Số mẫu SVG synthetic trong `corpus_internal/manifest.json`:** `105` (`train=73`, `dev=16`, `acceptance=16`).
- Các mẫu này có nhãn Ground-Truth 100% ở `nhan.csv` (`RUN`, `SATIN`, `TATAMI` + cột `vai_tro`).

## 3. Danh sách File `.EMB` chưa có `.PES` đối ứng

- `mau_theu_2/BE38.EMB`
- `mau_theu_2/BinhSua.EMB`
- `mau_theu_2/GAU - LONG DEN.EMB`
- `mau_theu_2/GAU - TUI LI XI.EMB`
- `mau_theu_2/banhchung.EMB`
- `mau_theu_2/cannang.EMB`
- `mau_theu_2/caynam.EMB`
- `mau_theu_2/co 4 la.EMB`
- `mau_theu_2/coca.EMB`
- `mau_theu_2/con buom.EMB`
- `mau_theu_2/conho.EMB`
- `mau_theu_2/conngua10.EMB`
- `mau_theu_2/conngua2.EMB`
- `mau_theu_2/conngua8.EMB`
- `mau_theu_2/conran.EMB`
- `mau_theu_2/conrong.EMB`
- `mau_theu_2/de 2027/bede3.EMB`
- `mau_theu_2/de 2027/bede4.EMB`
- `mau_theu_2/doreamon.EMB`
- `mau_theu_2/em be banh bao.EMB`
- `mau_theu_2/em be con ran - con gai.EMB`
- `mau_theu_2/em be con ran - con trai.EMB`
- `mau_theu_2/em be mam cam long den.EMB`
- `mau_theu_2/em be mam.EMB`
- `mau_theu_2/mat em be banh bao.EMB`
- `mau_theu_2/pepsi.EMB`
- `mau_theu_2/rong mat vui.EMB`
- `mau_theu_2/ronghong.EMB`
- `mau_theu_2/unicorn.EMB`
