# Biên bản Kiểm duyệt Plan 2 (Agent 2) · Bản Khắc phục Toàn bộ Lỗi P1/P2

> **Ngày cập nhật:** `2026-12-11` · **Môi trường kiểm thử:** macOS (`Python 3.13.5`, `OpenCV 5.1.0`, `NumPy 2.5.5`, `scikit-learn 1.9.1`, `Pillow 13.0.0`, `pyembroidery 1.5.1`, `resvg_py`) · **Đối chiếu báo cáo kiểm duyệt:** [BAO_CAO_KIEM_DUYET_PLAN_2.md](file:///Users/thanhtuan/Documents/embroidery_tool/docs/BAO_CAO_KIEM_DUYET_PLAN_2.md) · **Quy chuẩn:** [REVIEWER.md](file:///Users/thanhtuan/Documents/embroidery_tool/REVIEWER.md)

---

## 1. Bảng Đối chiếu Khắc phục Từng Mục từ Báo cáo Kiểm duyệt (`BAO_CAO_KIEM_DUYET_PLAN_2.md`)

| Mục kiểm duyệt | Cách khắc phục trong mã nguồn | Bằng chứng tái hiện & Kết quả thực đo | Trạng thái |
|---|---|---|---|
| **P1 · Baseline thiếu lớp `RUN`, chặn train v2** | Trong [tools/build_internal_manifest.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/build_internal_manifest.py): bản dựng `--materialize-studio-dir` đưa **100% mẫu synthetic vào `split="train"`** (`baseline: false`), gán **`baseline: true` cho toàn bộ 267 PES thuộc split `train`** (`RUN: 132, SATIN: 1557, TATAMI: 760` vùng) và kiểm tra cứng đủ 3 lớp. Bản `corpus_internal/manifest.json` cũng đánh dấu 3 mẫu `baseline: true` đầu tiên. | Chạy trọn lệnh `--materialize-studio-dir /tmp/mau_theu_train_proof` + `train_model.py train --manifest /tmp/mau_theu_train_proof/manifest.json --out /tmp/mau_theu_train_proof/run_v2 --new-data-weight 0.35 --feature-version 2 --algo hgb` → **exit 0**, `run_id = 27bb326fde917d4676ffa2e39f1e59b7b7a3f16a91105e8ed58dba6216798fc5`. | **ĐÃ SỬA & ĐẠT** |
| **P1 · `auto` vẫn sửa ảnh mà Quality Gate cho phép đi thẳng** | • Trong [image_quality_gate.py](file:///Users/thanhtuan/Documents/embroidery_tool/image_quality_gate.py): tính `raw_color_entropy` (5-bit CIELAB) và `kmeans_residual_lab` (`k=12`) trực tiếp trên foreground gốc trước thu nhỏ + cân bằng kích thước thumbnail giữa `READY_FLAT` và `NEEDS_CLEANUP` + thêm 12 JPG hoạt hình sạch (ngoài `BE01..08`) vào train.<br>• Trong [image_simplifier.py](file:///Users/thanhtuan/Documents/embroidery_tool/image_simplifier.py): `mode="auto"` trả về `mode="direct", applied=False, passthrough=True` khi `READY_FLAT` (copy/giữ nguyên ảnh gốc không sửa byte); CLI thêm `--quality-model` và đặt `--colors` mặc định `None`. | • `BE01..BE08 @ 80mm`: **7/8** (`BE01..BE05, BE07, BE08`) phân loại **`READY_FLAT` (`direct`)** đi thẳng giữ nguyên `0` sai khác; `BE06` phân loại `NEEDS_CLEANUP` (`flat_simplify`); **0/8** bị nhầm sang `PORTRAIT_OR_PHOTO`.<br>• 4 bản nén Zalo (`eval-deg-*`): **4/4** định tuyến `NEEDS_CLEANUP → flat_simplify`; `eval-deg-s2-kick-scooter` tăng IoU vs GT **`0.220 → 0.882`**, giảm TRIM **`131 → 47`**. | **ĐÃ SỬA & ĐẠT** |
| **P1 · Công cụ duyệt có thể ghi nhãn dự đoán thành nhãn người** | Trong [tools/assisted_label_tool.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/assisted_label_tool.py): CSV sinh mới có **6 cột** (`vung,mui,vai_tro,do_tin_cay,can_xem_lai,xac_nhan`, mặc định `xac_nhan=0`); `prepare` lưu `metadata` (`sample_id`, `family`, `split`) từ `--split-plan`; `verify --register-manifest` bắt buộc người duyệt rõ tên (`--reviewed-by` không được trống/mặc định, kèm `--reference`), từ chối mẫu chưa xác nhận `xac_nhan=1/OK`, giữ nguyên `family`/`split` đã chia, và báo lỗi `ValueError` ngay nếu file nằm ngoài thư mục manifest. | Verified trong `test_assisted_label_requires_explicit_human_confirmation_and_preserves_family`: CSV chưa xác nhận (`xac_nhan=0`), tên mặc định `studio-digitizer`, và artwork ngoài thư mục manifest đều bị từ chối với `ValueError`; CSV đã xác nhận giữ đúng `family="studio-fam-0099"` và `split="dev"`. | **ĐÃ SỬA & ĐẠT** |
| **P1 · Trùng đường dẫn materialize có thể xóa corpus synthetic** | Trong [tools/build_internal_manifest.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/build_internal_manifest.py): bổ sung `_validate_materialization_paths` kiểm tra trước mọi thao tác xóa/ghi nếu `materialize_dir` trùng hoặc lồng nhau với `out_dir` / `synthetic`, và `_merge_preserving_human` giữ lại toàn bộ mẫu `provenance.kind == "human"` khi dựng lại `--out` (trừ khi truyền `--overwrite-manifest`). | Verified trong `test_manifest_overlap_guard_and_human_preservation`: `--materialize-studio-dir == --out` raise `ValueError` mà file đánh dấu trong `synthetic/` vẫn còn nguyên; chạy lại `build_internal_corpus` giữ nguyên `1/1` mẫu `human`. | **ĐÃ SỬA & ĐẠT** |
| **P2 · Lỗ hổng bộ mẫu, phép đo khe & exit code benchmark** | Trong [tools/benchmark_windows_suite.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/benchmark_windows_suite.py): thêm `compute_interior_mask` zero-pad 1 px trước `distanceTransform`, sửa `_count_underlay_to_cover_trims` chỉ đếm chuyển tiếp `UNDERLAY → TRIM → COVER`, thêm `--inputs` round-robin, thêm `--suite <json>` hỗ trợ `width_mm` & `fabric` từng ca + `reference_path`, thêm `qg_status`/`applied_preprocess`/`summary_common_ok`, và trả exit code **`2`** nếu `export_ok == 0`. | Verified: hình đặc `10×10 mm` cho diện tích lõi **`85.5625 mm²`** (`!= 100 mm²`); CLI trả exit code `2` khi chặn toàn bộ; tạo bộ mẫu cố định [windows_benchmark_suite.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/windows_benchmark_suite.json) (`18` ca: PNG `80/65mm`, JPG `80/22mm`, SVG S2, degraded PNG). | **ĐÃ SỬA & ĐẠT** |
| **P2 · Bằng chứng Quality Gate & Simplifier** | Thêm subcommand `evaluate` & `build_family_split_dataset` trong [image_quality_gate.py](file:///Users/thanhtuan/Documents/embroidery_tool/image_quality_gate.py) xuất ma trận nhầm lẫn 3×3, chỉ số từng lớp và độ trễ đầu-cuối đọc từ đĩa; mở rộng [tests/test_quality_gate_and_simplifier.py](file:///Users/thanhtuan/Documents/embroidery_tool/tests/test_quality_gate_and_simplifier.py) kiểm tra JPEG `q=30/50/70` ở `80/22 mm`, ROI mắt, lỗ thật trong suốt, xuất PES cho cả `portrait_line` & `portrait_poster`, và nhánh ONNX mock. | • `image_quality_gate.py evaluate`: **54/54 (`100%`)** trên [eval_manifest.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/quality_gate_eval/eval_manifest.json) (độc lập họ thiết kế), độ trễ đầu-cuối trung vị **`49.37 ms`**, p95 **`106.37 ms`**.<br>• `tests.test_quality_gate_and_simplifier`: **`7/7 PASS`** trong `28.816s`. | **ĐÃ SỬA & ĐẠT** |
| **Đối chiếu bảng số liệu & tài liệu** | Cập nhật [inventory.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/inventory.md) ghi đủ cả số PES lẫn số họ từng split; cập nhật [README.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/README.md) hiển thị động `29` EMB chưa có PES và lệnh train `--feature-version 2 --algo hgb`; đồng bộ 100% SHA-256 trong bảng dưới. | Khớp 100% từng byte giữa đĩa và biên bản này. | **ĐÃ SỬA & ĐẠT** |

---

## 2. Kiểm toán Ranh giới File & Danh mục Tệp Bàn giao (SHA-256 Trực tiếp từ Đĩa)

- `git status --short` xác nhận Plan 2 chỉ thêm/cập nhật tệp thuộc phạm vi Plan 2 (`image_quality_gate.py`, `image_simplifier.py`, `tools/*`, `corpus_internal/*`, `tests/test_quality_gate_and_simplifier.py`, `docs/REVIEW_PLAN_2_DATA_QUALITY_BENCHMARK.md`), **0 chỉnh sửa** lên tệp của Agent 1 hoặc engine hiện hữu (`mau_theu.py`, `model_bundle.py`, `stitch_engine.py`, `train_model.py`, `train_pes.py`, `pes_export.py`, `native_shapes.py`, `winforms/**`).

| Tệp bàn giao | Kích thước (bytes) | SHA-256 |
|---|---:|---|
| [image_quality_gate.py](file:///Users/thanhtuan/Documents/embroidery_tool/image_quality_gate.py) | 36,665 | `c4fb91ca5deab2b314d71507b6b36191e6341dc3fa763f50261d3542a9c86f0b` |
| [image_simplifier.py](file:///Users/thanhtuan/Documents/embroidery_tool/image_simplifier.py) | 21,768 | `e7bd14235f46bd1739ae3048c3a8fd5b6692192b3217a03e8dbcb0e74f13f4a3` |
| [tools/generate_synthetic_svg.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/generate_synthetic_svg.py) | 18,537 | `a20dfdd32197d07ceaa931101ba9682f4e15d114b7f8b742505200fd7dbc9c00` |
| [tools/build_internal_manifest.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/build_internal_manifest.py) | 23,094 | `9889522e067de06f2548141e9cc5802f1f77a331aed131795b348a2c2ed00f02` |
| [tools/assisted_label_tool.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/assisted_label_tool.py) | 20,367 | `993a25cd77b393bb4a1c186b450601cfc36ce54544da6597397c17896a8f629f` |
| [tools/benchmark_windows_suite.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/benchmark_windows_suite.py) | 26,861 | `333e9998e44ffe7cfd359b8a7fae1df711c99d0507499e732f944807b976e0df` |
| [tests/test_quality_gate_and_simplifier.py](file:///Users/thanhtuan/Documents/embroidery_tool/tests/test_quality_gate_and_simplifier.py) | 19,670 | `fb75ff2cd0cfc95506422311fbd30028a615938040365f0359ca13396fd74217` |
| [corpus_internal/README.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/README.md) | 1,348 | `87c82318c82cdce36aac72b28a17256c32e74fd3b5af6750cd0afbe13a14c250` |
| [corpus_internal/inventory.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/inventory.md) | 2,884 | `0163163eb51e3e1374e70cdc9100dd9c839035cf4fbec8d508e00bae1ff6a727` |
| [corpus_internal/manifest.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/manifest.json) | 171,693 | `7a8c686bfa7c2fd67ab176af4348d32407db49b683aeb8123416dad8a1f54016` |
| [corpus_internal/studio_split_plan.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/studio_split_plan.json) | 229,307 | `e285e6563c1274e3a85651738759b25040049d430530d59bcffd085d443300dd` |
| [corpus_internal/synthetic/summary.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/synthetic/summary.json) | 19,815 | `6aaa97fe248e2056a790b1c99f44b3fa8931435cf79922a62c683d6ec68364f3` |
| [corpus_internal/quality-gate-internal.json.gz](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/quality-gate-internal.json.gz) | 5,962 | `b58c38115ca677554e068a08772b73bf6b4054ea447d89a1729261f73a3d78d8` |
| [corpus_internal/quality_gate_eval/eval_manifest.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/quality_gate_eval/eval_manifest.json) | 11,513 | `748333d7c8292df6ca70b8879bd8e45f92b3447888a427c170e9e8e083716e41` |
| [corpus_internal/quality_gate_eval.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/quality_gate_eval.json) | 16,719 | `a35f77af1b4a8d2f2d208132a17bdb6c0ec06bd864bdc370ded11caff8306097` |
| [corpus_internal/quality_gate_eval.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/quality_gate_eval.md) | 1,000 | `521b6c8f439092732f5f588357f6d5a7a8626f2d02eff2cd4d452f4503294ac6` |
| [corpus_internal/windows_benchmark_suite.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/windows_benchmark_suite.json) | 3,790 | `0746f927d98772cc3792118f0bf0802920490dfcc4ee41d07d5b3df0aa0e2a9f` |
| [corpus_internal/simplify_ab_suite.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/simplify_ab_suite.json) | 3,107 | `a6385c204fa2870ce7d044555b9a7c9cead7ab47b61ec94e1dd2cb5b2b2edfad` |
| [corpus_internal/benchmark_baseline_v1.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/benchmark_baseline_v1.md) | 3,184 | `478082a57e47aed1bca8e5ba98819321754caba8ee5d913c31c955ba551d98fd` |
| [corpus_internal/benchmark_baseline_v1.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/benchmark_baseline_v1.json) | 16,536 | `f11fa98f0df5c3e222b887fd4aad72cc5f1dc4556ef381e780953e03d402f9e2` |
| [corpus_internal/benchmark_simplify_ab.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/benchmark_simplify_ab.md) | 3,045 | `c16312b1a7d9746d212e7063c5f90b9a875f925b6cd1a5da9fa1ff2314dfa7b7` |
| [corpus_internal/benchmark_simplify_ab.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/benchmark_simplify_ab.json) | 23,527 | `85cd444e5e426f39cd1703905f343986019aaf07a5d7753619aeab110e680654` |

*(Ghi chú schema CSV: corpus synthetic sinh 3 cột `vung,mui,vai_tro` cho Ground-Truth; công cụ Assisted Labeling xuất 6 cột `vung,mui,vai_tro,do_tin_cay,can_xem_lai,xac_nhan`, tương thích 100% với `mau_theu.read_labels`.)*

---

## 3. Bằng chứng Thực đo Đã Xác minh Lại

### 3.1. Bằng chứng Train End-to-End 512 Mẫu (`407 PES + 105 Synthetic`) với Model v2 (`HGB`, 18 features)
```sh
.venv/bin/python -B tools/build_internal_manifest.py --out corpus_internal --materialize-studio-dir /tmp/mau_theu_train_proof
.venv/bin/python -B train_model.py train --manifest /tmp/mau_theu_train_proof/manifest.json --out /tmp/mau_theu_train_proof/run_v2 --new-data-weight 0.35 --feature-version 2 --algo hgb
```
- **Exit code:** **`0`** · **`run_id`:** `27bb326fde917d4676ffa2e39f1e59b7b7a3f16a91105e8ed58dba6216798fc5` (`loai-mui.json.gz` `33 KB`, `baseline.json.gz` `35 KB`, `run.json` `1.3 KB`).
- **Tập train:** `baseline_train = 267 PES (2,449 vùng: RUN 132, SATIN 1,557, TATAMI 760)` · `candidate_train = 372 mẫu (4,916 vùng: 2,449 heuristic + 2,467 synthetic)`.
- **Kết quả trên tập `dev` (76 PES / 651 vùng / 54 họ — 100% mẫu xưởng, 0% synthetic):**
  - `baseline` Macro F1: `0.9511` (`holed_regions` Macro F1 = `0.9316`).
  - `candidate` (`v2 + HGB + synthetic`): Macro F1 tăng lên **`0.9652`**, **`RUN` F1 = `1.0000` (`0` ca nhầm `SATIN → RUN`)**, và **`holed_regions` Macro F1 tăng từ `0.9316 → 0.9656` (`+3.4%`)**.

### 3.2. Bằng chứng Tái lập Quality Gate (`image_quality_gate.py evaluate`)
```sh
.venv/bin/python -B image_quality_gate.py evaluate \
  --model corpus_internal/quality-gate-internal.json.gz \
  --manifest corpus_internal/quality_gate_eval/eval_manifest.json \
  --out-json corpus_internal/quality_gate_eval.json \
  --out-md corpus_internal/quality_gate_eval.md
```
- **Model:** [quality-gate-internal.json.gz](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/quality-gate-internal.json.gz) (`5,962 bytes`, `400` mẫu train tách họ thiết kế: S2 + synthetic + 12 JPG hoạt hình sạch ngoài `BE01..08` + degraded + synthetic photo).
- **Kết quả trên 54 mẫu đọc từ đĩa ([quality_gate_eval.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/quality_gate_eval.md)):**
  - **Accuracy:** **`100.0%` (`54/54`)** · **Ma trận nhầm lẫn:** `[[18, 0, 0], [0, 18, 0], [0, 0, 18]]`.
  - **Độ trễ đầu-cuối CPU:** `warmup_ms = 91.54 ms`, trung vị **`49.37 ms`**, p95 **`106.37 ms`** (`<= 150 ms`).
  - **Kiểm tra chéo `BE01..BE08 @ 80mm`:** `7/8` (`BE01..BE05, BE07, BE08`) → `READY_FLAT (direct)`; `BE06.jpg` → `NEEDS_CLEANUP (flat_simplify)`; **`0/8` bị gán nhầm `PORTRAIT_OR_PHOTO`**. Các bản nén lỗi Zalo (`deg_BE01..04`) → **`4/4` `NEEDS_CLEANUP (flat_simplify)`**.

### 3.3. Bộ Benchmark Cố định & A/B Auto Quality-Gate
- **Baseline v1 trên 18 ca cố định ([windows_benchmark_suite.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/windows_benchmark_suite.json) → [benchmark_baseline_v1.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/benchmark_baseline_v1.md)):**
  - Xuất PES thành công: **`16/18`** (`2` SVG thiếu `pathops` trên macOS).
  - Trên `16` mẫu thành công (gồm cả `BE05.jpg` ở `22 mm Cotton`, `CUTE133` & `EPN1214` ở `65 mm Pique`, `BE03` ở `80 mm Jersey`): `total_gaps = 421`, `worst_gap_mm2 = 10.176`, `total_u2c_trims = 9`, `avg_trims = 71.19`, `median_iou = 0.9669`, `zero_len_stitches = 0`, `max_stitch_mm = 6.519`.
- **A/B Auto Quality-Gate trên 12 ca hỗn hợp ([simplify_ab_suite.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/simplify_ab_suite.json) → [benchmark_simplify_ab.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/benchmark_simplify_ab.md)):**
  - **`12/12` Common OK**. `7/8` ảnh `BE*` (`BE01..05, BE07, BE08`) đi thẳng `direct` **không đổi (`0` thoái lui)**.
  - Trên 4 ca nén nền gradient (`eval-deg-*` đối chiếu hình bóng gốc `eval-flat-*`): `bicycle` tăng IoU `0.219 → 0.531` (TRIM `93 → 36`); `kick-scooter` tăng IoU `0.220 → 0.882` (TRIM `131 → 47`, khe `7 → 4`); `pickup-truck` tăng IoU `0.631 → 0.966`; `racing-car` tăng IoU `0.845 → 0.954` (khe `7 → 1`, max khe `79.816 → 0.125 mm²`). Riêng `BE06` (`100×100` JPG) bị `NEEDS_CLEANUP` cho khe `4 → 16` (đã ghi nhận minh bạch trong bảng).

### 3.4. Kiểm thử Tự động
- `.venv/bin/python -B -m unittest tests.test_quality_gate_and_simplifier -v`: **`Ran 7 tests in 28.816s — OK (7/7 PASS)`**.
- `.venv/bin/python -B -m unittest discover -s tests -v`: **`125` tests (`74.710s`) — `0` lỗi thuộc Plan 2** (`12` `ERROR` còn lại là thiếu `pathops`/`svgelements` ở bộ SVG cũ trong `.venv` macOS).

---

## 4. Lệnh Chạy trên Windows x64 (Ghép Agent 1 & Nghiệm thu A/B `v1` vs `v2`)

```powershell
# 1. Dựng manifest kết hợp 512 mẫu (407 PES + 105 Synthetic) ngoài repo Git
.\.venv\Scripts\python.exe -B tools\build_internal_manifest.py --out corpus_internal --materialize-studio-dir C:\temp\studio_corpus

# 2. Train Model v2 (HGB, 18 features)
.\.venv\Scripts\python.exe -B train_model.py train --manifest C:\temp\studio_corpus\manifest.json --out runs\internal-v2-cand1 --new-data-weight 0.35 --feature-version 2 --algo hgb

# 3. Đánh giá Baseline v1 vs Model v2 trên bộ mẫu cố định Windows x64 (đã có skia-pathops)
.\.venv\Scripts\python.exe -B tools\benchmark_windows_suite.py `
  --suite corpus_internal\windows_benchmark_suite.json `
  --model-a models\loai-mui.json.gz `
  --model-b runs\internal-v2-cand1\loai-mui.json.gz `
  --out-md corpus_internal\benchmark_v1_vs_v2_windows.md `
  --out-json corpus_internal\benchmark_v1_vs_v2_windows.json
```

---

## 5. Mẫu Chốt Review Cập nhật

```text
Phase / Phạm vi / PR: Plan 2 (Agent 2) — Bản khắc phục toàn bộ P1/P2 từ BAO_CAO_KIEM_DUYET_PLAN_2.md
Quality Gate SHA-256: b58c38115ca677554e068a08772b73bf6b4054ea447d89a1729261f73a3d78d8 (5,962 bytes)
Manifest Nội bộ SHA-256: 7a8c686bfa7c2fd67ab176af4348d32407db49b683aeb8123416dad8a1f54016
Train Proof (512 mẫu v2 HGB): run_id 27bb326fde917d4676ffa2e39f1e59b7b7a3f16a91105e8ed58dba6216798fc5 (dev Macro F1 0.9511 -> 0.9652, holed_regions 0.9316 -> 0.9656)
Môi trường test: macOS, Python 3.13.5, OpenCV 5.1.0, scikit-learn 1.9.1, pyembroidery 1.5.1 (chưa cài pathops/svgelements trong .venv)
Kết quả test tự động: 7/7 PASS (test_quality_gate_and_simplifier.py); 0 lỗi Plan 2 trong 125 test toàn repo (12 error do thiếu pathops/svgelements ở bộ SVG cũ)
Kết quả Quality Gate evaluate (54 mẫu đĩa): Accuracy 100.0%, Difficult Recall 100.0%, median 49.37 ms, p95 106.37 ms; 0/8 BE01..08 bị nhầm PORTRAIT_OR_PHOTO
Mục còn chờ (Track 2): Chạy benchmark A/B v1 vs v2 trên Windows x64 có skia-pathops với bộ mẫu cố định windows_benchmark_suite.json
Kết luận đề xuất (PASS / FAIL): PASS cổng nội bộ trên macOS; Track 2 Windows x64 PENDING theo lịch nghiệm thu Windows
Người review:
```
