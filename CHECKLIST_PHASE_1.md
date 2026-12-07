# Kết quả nghiệm thu thực tế trên Windows (Phase 1 → Phase 4)

**Mốc Track 1 ngày 07/12/2026 trên nhánh `ao/stitch-quality-guard/phase-a-b`.** Sau khi ghi nhận 3 lỗi nghiệm thu thực tế trên Windows (`QA-01`, `QA-02`, `QA-03`), team đã hoàn tất nâng cấp Stitch Engine (Phase A) và cổng cách ly bản quyền Clean-Room (Phase B). Reviewer độc lập xác nhận **`PASS` 100% Track 1** qua đọc lại trực tiếp bằng `pyembroidery` và 145/145 test Python/C# đạt.

**Đợt chạy lại trên `ao/embroidery-formats-2/root`** ghi nhận kết quả Phase A–B–C cùng lỗi đường chéo ở đầu dê, lỗi phủ má và phạm vi còn chờ máy thêu. [Biên bản và quy trình xử lý](docs/NGHIEM_THU_WINDOWS_PHASE_ABC.md).

**Kiểm tra cỡ nhỏ** ghi riêng các ca giữ số màu nhưng mất chi tiết hoặc bị lớp sau che. Ca swatch ở cỡ nhỏ nhất dự kiến sản xuất vẫn mở. [Ma trận kích thước, màu và loại mũi](docs/NGHIEM_THU_CO_NHO_WINDOWS.md).

> [!NOTE]
> **Kết luận Track 1 trước đợt chạy lại**
> - **Track 1 (Kiểm chứng tự động & mô phỏng trên máy dev): `PASS` 100%** — Đạt triệt để `QA-01` (0 `TRIM` Underlay→Cover ở mọi góc `0°..165°`, giảm **91.4%** tổng số `TRIM` từ `198 → 17` trên bộ 5 mẫu benchmark), `QA-02` (khớp đủ 6 preset vải V2 trong sai số `±0.0023 mm`, Double Underlay tự động từ `≥ 25 mm²`, độ phủ lõi sợi `0.35 mm` đạt **100.00%**), `QA-03` (chồng mép tiếp giáp `+0.60..+0.70 mm ≥ 0.40 mm`, rò lỗ `0.0%`, `0` mũi dài 0, `max_stitch ≤ 6.512 mm ≤ 6.8 mm`), cùng Satin cong Medial Axis (`178.1°`) và Staggered Auto-Split (`8.0 mm`). Được phép chuyển tiếp sang các Phase tiếp theo.
> - **Track 2** có trạng thái chi tiết theo từng ca `HW-01..05` ở mục 4.

## 1. Kết quả nghiệm thu thực tế trên Windows (Đợt 1) & Trạng thái khắc phục Track 1

| Mã lỗi | Hạng mục đã test trên Windows | Kết quả đợt 1 (Trước sửa) | Trạng thái Track 1 (Sau sửa) | Bằng chứng đo tự động (`pyembroidery`) |
|---|---|---|---|---|
| **QA-01** | **Mũi lót (Underlay) & thứ tự thêu chính (Cover)** | Phần mũi lót và phần thêu chính cắt chỉ lung tung, không thêu xuyên suốt 1 chiều. | **PASS (Track 1)** · Chờ `HW-01` | **`0` `TRIM`** giữa Underlay→Cover trên mọi góc `0°..165°` (Cotton/Pique/Jersey/Terry); `0` `TRIM` nội bộ trong mảng có lỗ (`direct_o_shape` `5→0`, `square_with_hole` `5→0`, `vi_du.svg` `6→2`, `mau_phang` `27→5`, `nhieu_chi_tiet` `155→10`); tổng `TRIM` 5 mẫu benchmark giảm **`91.4%` (`198 → 17`)**; hàng phủ tiến đơn điệu 1 chiều + Hidden Edge-Travel vòng qua lỗ. |
| **QA-02** | **Độ dày phủ của file thêu gốc (Original density)** | File thêu xuất ra quá mỏng, chưa đủ dày (`0.38–0.50 mm`, tắt lót `< 65 mm²`, lót thưa `2.8 mm`). | **PASS (Track 1)** · Chờ `HW-02` | Đủ 6 preset vải **V2** (`Cotton 0.35/0.36`, `Pique 0.36/0.38`, `Jersey/Fleece/Terry 0.38/0.38`, `Denim 0.36/0.38`) đo thực tế từ PES lệch tối đa **`0.0023 mm`** (`≤ 0.02 mm`); tự động bật **Edge Run + Tatami Underlay (`1.5–2.2 mm`)** từ ngưỡng **`≥ 25 mm²`** (`5.5×5.5 mm`, `6×6 mm` đều có đủ 2 lớp lót & `0` `TRIM`); độ phủ mô phỏng sợi `0.35 mm` đạt **`100.00%`** (`≥ 99.5%`); Satin underlay tự thích ứng theo bề rộng cột & Terry Double Zig-Zag. |
| **QA-03** | **Độ liền kề bố cục giữa các mảng màu (Overlap & Pull Comp)** | Các bố cục/mảng màu chưa liền kề khít nhau (`Pull=0`, chồng mép yếu) gây hở vải. | **PASS (Track 1)** · Chờ `HW-02` | Bật Pull Comp mặc định theo vải (`0.20–0.45 mm`) + chồng mép chủ động (`0.45–0.65 mm`); đo trực tiếp trên cặp hình chữ nhật ghép sát cạnh (`gap = 0 mm`): độ chồng thực đo **`+0.60 mm`** (Cotton) / **`+0.70 mm`** (Pique, Jersey) `≥ 0.40 mm`, chỉ còn `1` `TRIM` đổi màu, tràn biên ngoài nằm trong dung sai `≤ pull + 0.35 mm`, **`0.0%` rò lỗ** kể cả trên Terry `0.45 mm`, `zero_len_stitches = 0`, `max_stitch_mm ≤ 6.8 mm`. |

## 2. Trạng thái chi tiết các hạng mục nền tảng (W01–W10)

| Nhóm kiểm tra | Trạng thái | Ghi chú thực tế |
|---|---|---|
| **Khởi chạy WinForms & phân tích offline trên Windows** (`W01–W06`, `W09–W10`) | **Đạt chức năng cơ bản (Cần nâng cấp UI)** | Mở được `MauTheu.exe`, chọn PNG/SVG, phân tích và xuất PES trên Windows. Tuy nhiên giao diện WinForms hiện tại chưa đủ chỉn chu để phát hành thương mại → xem [THIẾT KẾ GIAO DIỆN & UI ENGINE](THIET_KE_GIAO_DIEN_WINFORMS.md). |
| **Chất lượng đường kim, mũi lót, độ dày và độ khít bố cục** | **PASS Track 1 (`QA-01`, `QA-02`, `QA-03`)** | Đã sửa triệt để trong `pes_export.py`, `native_shapes.py`, `approved_drawing.py`, `ve_theu.py`, và C# `FabricCatalog`/`DrawingService`/`PythonPreviewEngine`; đạt 11/11 test `tests/test_qa_track1.py` (đọc lại trực tiếp qua `pyembroidery`). Chờ chủ dự án kiểm chứng vải thật ở Track 2 (`HW-01`, `HW-02`). |
| **Cổng cách ly bản quyền Clean-Room (Phase B)** | **PASS Track 1** | Đã khóa sổ `corpus_quarantine/legacy_407_sha256.json` (`407` hash duy nhất / `529` file gốc giữ nguyên không xóa), thiết lập `corpus_commercial/manifest.json` sạch, cổng chặn tự động `train_model.py`/`model_bundle.py`/`winforms/package.py` (`8/8` test `tests/test_clean_room_guard.py` PASS), `0` phụ thuộc `GPL/AGPL/NC/SA` (`$0`). |
| **Vẽ 1 nút vào PE-DESIGN 11** | **Đạt `HW-03` trong đợt chạy lại** | Đã thêm mẫu vào một bản sao có nội dung sẵn, lưu và mở lại trên PE-DESIGN 11.4. |
| **Vẽ 1 nút vào Wilcom e2** | **Chưa nghiệm thu (Tách khỏi điều kiện chặn v1)** | Wilcom e2 không còn được hỗ trợ chính thức trên Windows 10/11 và dễ gặp chặn UIPI; xem phương án xử lý đa định dạng file ở [Hỗ trợ đa định dạng file thêu](docs/HO_TRO_DA_DINH_DANG_FILE_THEU.md). |
| **Bộ test tự động macOS/Windows (C# + Python)** | **PASS 100% (`145/145` test)** | `tests/`: **53/53 PASS** (gồm `test_qa_track1.py` 11/11 + `test_clean_room_guard.py` 8/8 + `test_pes_quality.py` + `test_model_pipeline.py` + `test_resize_analysis.py` + regression); `winforms/tests/`: **14/14 PASS**; `dotnet test winforms/MauTheu.slnx`: **78/78 PASS** (`0` warning, `0` skipped). |

## 3. Tiêu chí Kiểm chứng Tự động (Track 1 — **ĐÃ ĐẠT `PASS` 100%**)

Worker & Reviewer đã kiểm chứng định lượng tự động các mốc dưới đây bằng `pyembroidery.read()` trực tiếp (`tests/test_qa_track1.py`) + 3 bộ ảnh so sánh Before/After và **xác nhận đạt chuẩn để chuyển tiếp sang các Phase sau**:

1. **[x] Đạt `QA-01` (Không cắt chỉ lung tung, thêu xuyên suốt):**
   - Trong cùng một vùng phủ liên thông (kể cả có lỗ/hình lõm C-shape), tọa độ hàng phủ tiến đơn điệu theo **1 chiều xuyên suốt**, dùng đường chạy ẩn (edge-travel) đi vòng qua lỗ (`0` `TRIM` nội bộ).
   - **`0` lần cắt chỉ (`TRIM`)** giữa lớp lót (Underlay) và lớp phủ (Cover) của cùng một vùng trên mọi góc `0°..165°` (Cotton/Pique/Jersey/Terry).
   - Tổng số lệnh `TRIM` trên bộ 5 mẫu chuẩn giảm **91.4%** (`198 → 17`: `direct_o_shape 5→0`, `square_with_hole 5→0`, `vi_du.svg 6→2`, `mau_phang 27→5`, `nhieu_chi_tiet 155→10`), vượt xa mốc yêu cầu `60–80%`.
2. **[x] Đạt `QA-02` (Độ dày phủ đạt chuẩn sản xuất):**
   - Mật độ Tatami & Satin thực đo khớp toàn bộ 6 preset vải V2 (`0.35–0.38 mm` / `0.36–0.38 mm`, sai số thực đo `≤ 0.0023 mm` so với giới hạn `±0.02 mm`), kết hợp **Edge Run + Underlay lưới `1.5–2.2 mm`** kích hoạt tự động từ ngưỡng **≥ 25 mm²**.
   - Tỷ lệ độ phủ mô phỏng sợi chỉ thực `0.35 mm` (tại `20 px/mm`) đạt **100.00%** (`≥ 99.5%`) trên toàn bộ lõi mảng phủ cho Cotton/Pique/Jersey V2; Satin underlay tự thích ứng theo bề rộng cột & Terry Double Zig-Zag.
3. **[x] Đạt `QA-03` (Khít bố cục, không hở lòi vải) & Nâng cấp Satin:**
   - Bật **Pull Compensation mặc định theo loại vải** (`0.20–0.45 mm`) + **chồng mép chủ động `0.45–0.65 mm`** tại ranh giới tiếp giáp màu.
   - Đo hình học trên cặp mảng ghép sát cạnh (`gap = 0 mm` trên ảnh gốc): độ chồng thực đo đạt **`+0.60 mm`** (Cotton) và **`+0.70 mm`** (Pique/Jersey) `≥ 0.40 mm`, tràn biên ngoài đạt dung sai, **`0.0%` rò lỗ** (kể cả Terry `0.45 mm`), `0` mũi dài 0, `max_stitch_mm ≤ 6.8 mm`.
   - Satin nâng cấp: Staggered Auto-Split trên cột `8.0 mm` (`max_stitch = 5.508 mm`, chia so le đa vị trí) & Curved Satin Medial Axis trên hình chữ C cong (góc xoay **`178.1° > 120°`**, `0` `TRIM`).

## 4. Danh mục Chủ dự án tự nghiệm thu riêng trên máy thật (Track 2 — KHÔNG chặn tiến độ code)

Danh mục dưới đây được tách riêng để **Chủ dự án chủ động kiểm tra trên máy Windows & máy thêu thật theo lịch riêng** (team dev/AI không cần chờ danh mục này mới làm tiếp các tính năng khác):

- [ ] **HW-01 · Soi Stitch Simulator trên PE-DESIGN 11 / TrueSizer (Windows).** Đã chạy hết mẫu SVG có lỗ trên PE-DESIGN 11.4 và giữ lỗ trống. Ca đường chéo qua đầu dê đã rà soát lệnh PES và còn chờ đối chiếu trên vải. [Ca `2.png`](docs/NGHIEM_THU_WINDOWS_PHASE_ABC.md#ca-tái-hiện-đường-chéo-ở-đầu-dê).
- [ ] **HW-02 · Thêu thật Swatch Cotton (`SW-01`), Polo (`SW-02`), Jersey (`SW-03`):** Kiểm tra mặt vải thật sau tháo khung về độ dày kín (`QA-02`), độ khít giữa các mảng màu không lòi vải (`QA-03`), độ phẳng không nhăn và không đứt chỉ.
- [x] **HW-03 · Vẽ một nút trên PE-DESIGN 11 (Windows).** Đã thêm mẫu vào bản sao có nội dung sẵn, sau đó lưu và mở lại thành công với 18.468 mũi. [Biên bản Windows](docs/NGHIEM_THU_WINDOWS_PHASE_ABC.md#phần-nghiệm-thu-máy-thật).
- [ ] **HW-04 · Thử file đa định dạng trên máy thêu xưởng (`.DST`+`.EDR`, `.PES`, `.JEF`, `.U01`):** Nạp USB trực tiếp vào máy thêu thật xem đúng khung, đúng thứ tự dừng đổi chỉ và phiếu thêu PDF.
- [ ] **HW-05 · Thử bộ cài `MauTheu-Setup-x64.exe` trên Windows 10/11 sạch (ngắt mạng):** Cài 1-click, kích hoạt key Ed25519 offline, kiểm tra DPI 100%/125%/150% và nâng cấp Delta Velopack.

## 5. Liên kết tài liệu xử lý

- Chi tiết kỹ thuật & dẫn chứng cách sửa `QA-01`, `QA-02`, `QA-03`: [docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md](docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md)
- Cập nhật bảng thông số vải và mật độ mới: [HUONG_DAN_VAI_VA_MUI.md](HUONG_DAN_VAI_VA_MUI.md)
- Lộ trình tổng thể đã làm sạch: [KE_HOACH_WINFORMS.md](KE_HOACH_WINFORMS.md)
- Quy trình kiểm duyệt: [REVIEWER.md](REVIEWER.md)
