# Biên bản Kiểm duyệt Plan 1 (Agent 1): Nâng cấp Lõi Model Phân loại Mũi v2 & Pipeline Training

> **Ngày lập:** `2026-12-11` · **Commit mốc:** `98dc809408d8bd2a146211c71e6fa92331a978e2` (`develop`) · **Môi trường kiểm chứng:** `macOS 26.6.2 arm64 (Apple M3)` · `Python 3.13.5` · `NumPy 2.5.5` · `OpenCV 5.1.0` · `scikit-learn 1.9.1` · *(tùy chọn `LightGBM 4.6.0` trong `dist/plan-1-review/deps`)*
> **Tài liệu đối chiếu:** [REVIEWER.md](file:///Users/thanhtuan/Documents/embroidery_tool/REVIEWER.md) · [Hồ sơ bàn giao REVIEW.md](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/REVIEW.md) · [plan-1.patch](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/plan-1.patch) · [Kế hoạch gốc Plan 1](file:///Users/thanhtuan/.gemini/antigravity/brain/9fdde6ed-df7f-46e0-ba1d-1d1c190d0572/plan_agent_1_model_v2_core.md)

> [!NOTE]
> **Kết luận kiểm duyệt tổng hợp (cập nhật sau khi đóng F1, F3, F4):**
> 1. **Hạ tầng kỹ thuật Plan 1 (merge code lõi để ghép với Plan 2):** **PASS** — Đã khắc phục dứt điểm **F1** (`extract_regions` vượt ngưỡng `< 10 ms/ảnh`), **F3** (`--satin-thin-weight` default cho v1), và **F4** (`holed_regions.macro_f1`). Ranh giới 7 file, tương thích ngược `v1`, khóa `84/84 SHA256SUMS`, bộ suy luận GBDT thuần NumPy (`2.220e-16`), `137/137` test Python và `19/19` test WinForms Python đều đạt.
> 2. **Model v2 thay thế Model v1 ([models/loai-mui.json.gz](file:///Users/thanhtuan/Documents/embroidery_tool/models/loai-mui.json.gz)):** **VẪN GIỮ `BLOCKED` (F2)** — Chưa ghi đè model mặc định cho tới khi hoàn tất duyệt nhãn tay tập acceptance xưởng và nghiệm thu A/B + thêu swatch trên **Windows x64 thật**. *(Khi ghép chạy thử với corpus 512 mẫu của Plan 2 trên macOS tại `runs/internal-v2-cand1`, `dev` Macro F1 đạt `96.52%` vs `95.11%`, `holed_regions` đạt `96.56%` vs `93.16%`, benchmark 18 ca giảm khe `421 → 345`, nhưng vẫn đang dựa trên nhãn `dev` heuristic và chưa đo trên Windows x64.)*

---

## 1. Kiểm toán Phạm vi, Ranh giới File & Toàn vẹn Hồ sơ (Integrity & Scope Audit)

Kiểm toán độc lập xác nhận Plan 1 tuân thủ **100% ranh giới sở hữu file** với Plan 2 ([REVIEW_PLAN_2_DATA_QUALITY_BENCHMARK.md](file:///Users/thanhtuan/Documents/embroidery_tool/docs/REVIEW_PLAN_2_DATA_QUALITY_BENCHMARK.md)) và giữ nguyên hiện trạng các tài sản đóng băng:

- **Phạm vi [plan-1.patch](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/plan-1.patch) (`94,887 bytes`):** Chỉ tác động đúng **7 file** theo kế hoạch (`5` file mã nguồn chỉnh sửa + `2` file mới):
  - Chỉnh sửa: [mau_theu.py](file:///Users/thanhtuan/Documents/embroidery_tool/mau_theu.py), [model_bundle.py](file:///Users/thanhtuan/Documents/embroidery_tool/model_bundle.py), [stitch_engine.py](file:///Users/thanhtuan/Documents/embroidery_tool/stitch_engine.py), [train_model.py](file:///Users/thanhtuan/Documents/embroidery_tool/train_model.py), [train_pes.py](file:///Users/thanhtuan/Documents/embroidery_tool/train_pes.py).
  - Tạo mới: [requirements-train.txt](file:///Users/thanhtuan/Documents/embroidery_tool/requirements-train.txt), [tests/test_model_v2_upgrade.py](file:///Users/thanhtuan/Documents/embroidery_tool/tests/test_model_v2_upgrade.py).
  - **Không chạm** tới `pes_export.py`, `native_shapes.py`, `artwork_import.py`, `python_worker.py`, `winforms/**`, `tools/**`, `corpus_internal/**`, `image_quality_gate.py`, `image_simplifier.py`.
- **Khớp toàn vẹn dữ liệu & SHA-256:**
  - `shasum -a 256 -c SHA256SUMS` trong `dist/plan-1-review/` đạt **84/84 OK** (`git apply --check` khớp sạch trên `98dc809408d8bd2a146211c71e6fa92331a978e2`).
  - Diff trên working tree hiện tại (`74,094 bytes` cho 5 file lõi) là tiền tố chính xác của `plan-1.patch`.
  - [models/loai-mui.json.gz](file:///Users/thanhtuan/Documents/embroidery_tool/models/loai-mui.json.gz) (`sha256: a50a12c98e565653feb3c720d80e481227a9bd3041dfa05d8599328709660c3f`) và [winforms/requirements-windows-x64.txt](file:///Users/thanhtuan/Documents/embroidery_tool/winforms/requirements-windows-x64.txt) khớp từng byte với commit `98dc809408d8bd2a146211c71e6fa92331a978e2`.
- **Sạch bản quyền & Clean-Room:**
  - Không thêm bất kỳ dependency `GPL`/`AGPL`/`Non-Commercial` nào; gói tùy chọn trong `requirements-train.txt` chỉ có `lightgbm>=4.6,<5` (`MIT`) cho môi trường train.
  - `train_model.load_manifest(..., commercial=True)` chỉ cho phép `provenance.kind == "synthetic"` trong `split == "train"`, tiếp tục chặn cứng ở `dev` và `acceptance`.

### Bảng SHA-256 5 File Lõi đã Kiểm chứng (khớp `evidence/hgb-v2-run/run.json`)

| Tệp mã nguồn | SHA-256 thực đo | Khớp `run.json` |
|---|---|---|
| [mau_theu.py](file:///Users/thanhtuan/Documents/embroidery_tool/mau_theu.py) | `865665e75375c3d715b32fd90d7cc3d0db8967ea74a6ddc042df4086b8e013e3` | Khớp |
| [model_bundle.py](file:///Users/thanhtuan/Documents/embroidery_tool/model_bundle.py) | `fbd426e91fd5628c2f408604014045479afb4086e54eca0b9c94710025dcb6ae` | Khớp |
| [stitch_engine.py](file:///Users/thanhtuan/Documents/embroidery_tool/stitch_engine.py) | `c7986e15a5edaafa5cd944ee9d06198825e050685e1dadd96ba7f0a762b9ead1` | Khớp |
| [train_model.py](file:///Users/thanhtuan/Documents/embroidery_tool/train_model.py) | `bd8288de3e0a95a3bc1cb714929b30eaf00931fa576e676dfa1c407bc582f553` | Khớp |
| [train_pes.py](file:///Users/thanhtuan/Documents/embroidery_tool/train_pes.py) | `ac3a4f1a5efed070befdd897671c237e4553389c2995637e7e48098e6b8b2a35` | Khớp |

---

## 2. Bảng Cổng Nghiệm thu Chi tiết (Đối chiếu Plan 1 & `REVIEWER.md`)

| Hạng mục cổng | Tiêu chí mục tiêu | Trạng thái | Bằng chứng thực đo & Kiểm chứng độc lập |
|---|---|---|---|
| **1. Ranh giới file & Tương thích v1** | Giữ nguyên chữ ký hàm v1; `models/loai-mui.json.gz` chạy y nguyên trên 6 hoặc 18 feature; không đổi lock Windows | **PASS** | `test_v1_asset_has_the_same_prediction_with_six_or_eighteen_values` OK; `models/loai-mui.json.gz` & `winforms/requirements-windows-x64.txt` không đổi so với `98dc809`. |
| **2. Hợp đồng 18 feature & Schema v2** | Khớp thứ tự `FEATURE_NAMES_V2` (`0..17`), `vung.json` v1/v2, `nhan.csv` 2/3 cột, `.json.gz` v2; ghép đúng manifest Plan 2 | **PASS** | Khớp 100% [mau_theu.py](file:///Users/thanhtuan/Documents/embroidery_tool/mau_theu.py#L18-L27). Kiểm tra thêm 5 mask suy biến (`1px`, `1×5`, `2px` chéo, full `10×10`) trả về đủ 18 `float` hữu hạn không lỗi. Ghép manifest Plan 2 (`c23f3d2e...`, 376 vùng acceptance) đạt Macro F1 `100%`, thin SATIN `73/73`, wide TATAMI→SATIN `0/28` ([shared-contract-metrics.json](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/shared-contract-metrics.json)). |
| **3. Bộ test hồi quy Python & `QA-01..03`** | 100% test cũ + test mới v2 `PASS` | **PASS** | Log [unittest.log](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/unittest.log) với `PYTHONPATH=.:dist/plan-1-review/deps`: **137/137 OK** (`43.470s`; `114` test gốc + **`16` test `test_model_v2_upgrade`** + `7` test Plan 2). `winforms/tests`: **19/19 OK** (`6.512s`, [unittest-winforms-python.log](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/unittest-winforms-python.log)). *(Lưu ý: `.venv` macOS mặc định chưa cài `skia-pathops`/`svgelements` nên nhánh `.svg` cần `PYTHONPATH=dist/plan-1-review/deps` hoặc cài đủ `requirements.txt`).* |
| **4. Độ chính xác Portable GBDT thuần NumPy** | `max_abs_diff < 1e-5` trên 500 vector; không import `sklearn`/`lightgbm`/`scipy`/`torch` khi suy luận | **PASS** | Sai số tuyệt đối lớn nhất **`2.220e-16`** trên 500 vector có `NaN` với HGB ([measurements.json](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/evidence/measurements.json)); LightGBM 4.6.0 `run_id = b2f4b9099e5de8e6...` ([lightgbm.log](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/lightgbm.log)) đạt `1.0` trên acceptance. [runtime_smoke.py](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/runtime_smoke.py) trên model v2 15 lá & 31 lá đều **PASS** khi chặn thư viện train. |
| **5. Kích thước Model v2** | `≤ 300 KiB` | **PASS** | Model ứng viên hình học (150 cây, 15 lá): **`7,230 bytes` (`7.06 KiB`)** (`sha256: 31f8a62d2f...`). Model benchmark (150 cây, 31 lá): **`93,793 bytes` (`91.59 KiB`)** (`sha256: d8f5e7336a...`). Candidate 512 mẫu (`runs/internal-v2-cand1/loai-mui.json.gz`): **`34,020 bytes` (`33.2 KiB`)**. |
| **6. Tốc độ suy luận 150 vùng** | `classify()` cho 150 vùng (100–200 cây GBDT) `≤ 10 ms` | **PASS** | Trên Apple M3 (31 lượt): model ứng viên 15 lá mất **`1.52 ms` median / `1.68 ms` P95** (scalar) và **`0.66 ms` / `0.73 ms`** (batch). Model 31 lá × 150 cây mất **`3.65 ms` median / `4.12 ms` P95** (scalar) và **`2.38 ms` / `2.74 ms`** (batch). Vẫn giữ lưu ý đo lại trên CPU Windows x64 thật (`F5`). |
| **7. Chi phí trích xuất đặc trưng** | Thêm `< 10 ms` cho toàn bộ ảnh trong `extract_regions` | **PASS (F1 đã sửa)** | Chạy lại [reproduce_feature_timing.py](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/reproduce_feature_timing.py):<br>• **8 luồng OpenCV:** lưới 150 vùng **`-7.006 ms`** (`repeat: -7.204 ms`), `vi_du.png` **`+0.442 ms`**, `mau-phang.png` **`+2.111 ms`**.<br>• **1 luồng OpenCV:** lưới 150 vùng **`-5.618 ms`**, `vi_du.png` **`+0.681 ms`**, `mau-phang.png` **`+2.891 ms`**.<br>• Thử bổ sung 150 vùng đa màu dị dạng có lỗ: **`+1.92 ms`** (8 luồng) / **`+1.80 ms`** (1 luồng). |
| **8. Chất lượng trên PES nội bộ & Nhãn người** | Cải thiện các ca yếu so với v1; Acceptance nhãn người (`Macro F1 ≥ 0.90`, `SATIN Recall ≥ 0.92`) | **PENDING / CHƯA VƯỢT V1** | Trên tập PES nội bộ giữ lại 989 vùng / 90 nhóm thiết kế ([legacy-pes-final.json](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/legacy-pes-final.json)), `HGB v2` đạt **Macro F1 `94.12%`**, thấp hơn `RF v1` gốc (**`95.14%`**) và `RF v1` có trọng số (**`95.02%`**); chưa có tập acceptance nhãn người và chưa kiểm thử trên Windows x64. |

### Bảng đối chiếu Slice Metrics trên Tập PES Nội bộ (989 vùng giữ lại, nhãn heuristic)

Nguồn: [legacy-pes-final.json](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/legacy-pes-final.json) (khử trùng 529 file → 407 PES duy nhất, 3,625 vùng; 269 nhóm train / 90 nhóm test gồm 39 `RUN`, 667 `SATIN`, 283 `TATAMI`).

| Chỉ số | `RF v1` gốc | `RF v1` trọng số `1.5` | `HGB v2` trọng số `1.5` | Ghi nhận |
|---|---:|---:|---:|---|
| **Accuracy tổng** | `93.93%` | `93.83%` | `93.63%` | Giảm `-0.30 đ%` so với v1 gốc |
| **Macro F1 tổng** | **`95.14%`** | `95.02%` | `94.12%` | Giảm `-1.02 đ%` vs v1 gốc (`-0.91 đ%` vs v1 trọng số); 1 ca `RUN` bị đoán nhầm `SATIN` (F1 `RUN` `100% → 97.44%`) |
| **Recall SATIN dải mảnh (`1.2–2.5 mm`, 411 vùng)** | `93.43%` | **`94.16%`** | **`94.16%`** | Đồng hạng với `RF v1` có trọng số |
| **Nhầm `SATIN → RUN` dải mảnh** | `0` | `0` | `0` | Đạt tốt |
| **Nhầm `TATAMI → SATIN` mảng rộng (`p95 > 7.5 mm`, 221 vùng)** | `0/221 (0.00%)` | `0/221 (0.00%)` | `0/221 (0.00%)` | Đạt tốt |
| **Macro F1 vùng có lỗ (`hole_count >= 1`, 145 vùng)** | `94.27%` | `94.27%` | **`94.90%`** | Tăng `+0.63 đ%` nhờ đặc trưng lỗ mới |

---

## 3. Trạng thái Các Lỗi & Tồn đọng Kỹ thuật (Findings)

### F1 — `extract_regions` / `measure_region_v2` vượt trần `< 10 ms/ảnh` → **ĐÃ KHẮC PHỤC & ĐẠT**
- **Cách đã sửa trong [mau_theu.py](file:///Users/thanhtuan/Documents/embroidery_tool/mau_theu.py#L161-L269):** Tách `_measure_geometry` chạy 1 lượt `cv2.distanceTransform` với padding chuẩn, tính 4 phân vị `(p10, p50, p90, p95)` bằng 1 lần `depths.partition(...)`, dùng `cv2.meanStdDev(depths)` trực tiếp trên vector `depths`, tái sử dụng cache hình chữ nhật đồng nhất trong `extract_regions`, và cho `_region_color_context(..., component=True)` thoát sớm khi halo không chứa màu khác.
- **Bằng chứng xác nhận:** Mọi phép đo trên 8 luồng và 1 luồng OpenCV đều `< 10 ms` (`-7.01 ms` / `-5.62 ms` trên lưới 150 vùng, `+0.44..+0.68 ms` trên `vi_du.png`, `+2.11..+2.89 ms` trên `mau-phang.png`, `+1.80..+1.92 ms` trên lưới 150 vùng dị dạng có lỗ).

### F2 (Blocker phát hành Model v2) — Chưa đủ điều kiện thay thế `models/loai-mui.json.gz` (OPEN)
- Model v2 ứng viên trong `dist/plan-1-review/evidence/loai-mui-v2.json.gz` mới train trên 10 mẫu hình học tự tạo (không đại diện phân bố ảnh thêu thật).
- Trên 989 vùng PES nội bộ ở lần đo độc lập ban đầu, `HGB v2` chưa vượt `RF v1` về Macro F1 tổng (`94.12%` vs `95.14%`), còn nhầm 1 ca `RUN` sang `SATIN` và không hơn `RF v1` có trọng số ở dải SATIN mảnh.
- Chưa có dữ liệu **acceptance nhãn người** (`REVIEWER.md` §2 mục 5 yêu cầu 100% nhãn người, `Macro F1 ≥ 0.90`, `SATIN Recall 1.2–2.5 mm ≥ 0.92`) và chưa chạy kiểm thử hiệu năng/end-to-end/swatch trên **Windows x64 thật**.

### F3 — `--satin-thin-weight` biến nhánh v1 thành dead code → **ĐÃ KHẮC PHỤC & ĐẠT**
- **Cách đã sửa trong [train_model.py](file:///Users/thanhtuan/Documents/embroidery_tool/train_model.py#L600):** Bỏ `default=SATIN_THIN_WEIGHT` khỏi `train_parser.add_argument("--satin-thin-weight", ...)` để mặc định là `None`, kích hoạt đúng nhánh `1.0` cho `--feature-version 1` và `1.5` cho v2. Xác nhận qua test mới `test_cli_v1_uses_legacy_thin_weight_and_accepts_an_explicit_override` (**OK**).

### F4 — `holed_regions.macro_f1` bị ép trần `0.6667` → **ĐÃ KHẮC PHỤC & ĐẠT**
- **Cách đã sửa trong [train_model.py](file:///Users/thanhtuan/Documents/embroidery_tool/train_model.py#L241-L256):** Tính `observed_holed = holed_support.keys() | set(holed_predicted)` và ghi rõ `"classes"` + `"support"` theo các lớp thực sự xuất hiện trong slice; kiểm tra qua `test_holed_macro_f1_uses_classes_present_in_the_slice` (**OK**) và `measurements.json` (`1.0` thay cho `0.6667`).

### F5 (Risk — Rủi ro môi trường & suy luận Windows x64)
- **Độ trễ suy luận trên Windows:** Sau khi tối ưu, cả model 31 lá × 150 cây cũng đạt `3.65 ms` median / `4.12 ms` P95 (scalar) trên Apple M3 (`≤ 10 ms`), tuy nhiên [native_shapes.py](file:///Users/thanhtuan/Documents/embroidery_tool/native_shapes.py#L1179) vẫn gọi `classify()` từng vùng — cần đo lại trực tiếp trên CPU Windows x64 khi nghiệm thu Track 2.
- **Thiếu dependency trong `.venv` mặc định:** `.venv` hiện tại chưa cài `skia-pathops` và `svgelements` từ [requirements.txt](file:///Users/thanhtuan/Documents/embroidery_tool/requirements.txt), khiến chạy `unittest discover` trực tiếp sẽ báo `ERROR` ở nhánh vector `.svg` nếu không gắn `PYTHONPATH=dist/plan-1-review/deps`.

---

## 4. Khuyến nghị Quyết định & Lộ trình Kế tiếp

| Phương án | Trạng thái hiện tại | Phạm vi được phép |
|---|---|---|
| **Hạ tầng Plan 1 (7 file lõi)** | **PASS — Sẵn sàng merge & ghép với Plan 2** (F1, F3, F4 đã đóng sạch, `137/137` + `19/19` tests OK, `84/84 SHA256SUMS` khớp). | Được phép ghép code Plan 1 + Plan 2 để train nội bộ & chạy nghiệm thu trên Windows x64. |
| **Phát hành thay `models/loai-mui.json.gz`** | **HOLD (chờ F2 + Track 2 Windows x64)** | **Chưa ghi đè `models/loai-mui.json.gz`** cho tới khi có tập acceptance nhãn người (qua `assisted_label_tool.py`), benchmark Windows x64 (`benchmark_v1_vs_v2_windows.md`), và kết quả thêu swatch thực tế đạt `QA-01..03`. |

---

## 5. Biên bản Ghi kết quả Review (theo mẫu `REVIEWER.md` §4)

```text
Phase / Phạm vi / PR: Plan 1 (Agent 1) — Nâng cấp lõi Model Phân loại Mũi v2 & Pipeline Training (7 file trong dist/plan-1-review/plan-1.patch)
Phiên bản App / Commit / SHA-256 bộ cài .EXE: Commit mốc 98dc809408d8bd2a146211c71e6fa92331a978e2 (develop) · Chưa đóng gói bộ cài .EXE trong phạm vi Plan 1
Model SHA-256 & Hồ sơ bản quyền (manifest / approval):
  - Model v1 (giữ nguyên): models/loai-mui.json.gz = a50a12c98e565653feb3c720d80e481227a9bd3041dfa05d8599328709660c3f
  - Model ứng viên v2 (nội bộ synthetic): dist/plan-1-review/evidence/loai-mui-v2.json.gz = 31f8a62d2f44cbadb670cb633c292ee01b5cb8af7b2a7764565cb365a33bf3bc (7.06 KiB)
  - Model benchmark v2 (150 cây × 31 lá): dist/plan-1-review/evidence/loai-mui-v2-benchmark.json.gz = d8f5e7336a9b59725849411b2365fa3d8485ac6e929d6d9d706a9b79b67f64b1 (91.59 KiB)
  - Candidate v2 nội bộ 512 mẫu: runs/internal-v2-cand1/loai-mui.json.gz = 51ad30d3c11d7a809ff3de9631de7527f837d6d4ca221cfd68c81238707276ea (33.2 KiB)
  - Sạch bản quyền / Clean-room PASS (0 file cách ly lọt vào patch hoặc runtime; LightGBM MIT chỉ ở requirements-train.txt)
Môi trường test (macOS / Windows build / DPI / Locale): macOS 26.6.2 arm64 (Apple M3), Python 3.13.5, NumPy 2.5.5, OpenCV 5.1.0, scikit-learn 1.9.1 · Windows x64: PENDING
Kết quả test tự động (Python + C#):
  - Python (PYTHONPATH=.:dist/plan-1-review/deps): tests/ 137/137 OK (43.470s; 114 gốc + 16 Plan 1 + 7 Plan 2), winforms/tests 19/19 OK (6.512s)
  - Portable GBDT NumPy: max abs diff 2.220e-16 (HGB có NaN); LightGBM 4.6.0 run b2f4b9099e5de8e6 OK; runtime_smoke PASS khi chặn sklearn/lightgbm/scipy/torch
  - F1 feature timing (reproduce_feature_timing.py): 8 luồng -7.006 ms (lưới 150 vùng) / +0.442 ms (vi_du) / +2.111 ms (mau-phang); 1 luồng -5.618 ms / +0.681 ms / +2.891 ms -> PASS (< 10 ms)
  - C# WinForms build/UI DPI trên Windows: PENDING (theo hướng dẫn Windows Track 2)
Kết quả kiểm tra QA-01 / QA-02 / QA-03 (Simulator & Thêu mẫu thật):
  - Track 1 Simulator (test_qa_track1.py): 11/11 PASS
  - Thêu mẫu thật (HW-02): PENDING (ngoài phạm vi Plan 1)
Kết quả đa định dạng (Ảnh & File thêu):
  - PNG + SVG có lỗ qua luồng create_shapes → export_pes (#PES) sử dụng feature hole_count v2: PASS (cần skia-pathops/svgelements cho SVG vector)
  - PES đa màu trích xuất 18 đặc trưng ngữ cảnh hàng xóm (407/407 PES duy nhất, 3.625 vùng): PASS
Lỗi chặn / Mục còn thiếu / Người xử lý:
  - [F1, F3, F4]: ĐÃ KHẮC PHỤC & ĐẠT (cập nhật 84/84 SHA256SUMS + plan-1.patch 94,887 bytes OK)
  - [F2 - Blocker phát hành Model v2] Cần duyệt nhãn người tập acceptance (assisted_label_tool.py) + chạy benchmark A/B & thêu swatch trên Windows x64 -> Chờ nghiệm thu Windows
Kết luận (PASS / FAIL) & Người review: PASS đối với hạ tầng lõi Plan 1 (sẵn sàng ghép & build thử trên Windows); vẫn HOLD phát hành ghi đè models/loai-mui.json.gz cho tới khi xong F2 & Track 2 Windows x64.
```
