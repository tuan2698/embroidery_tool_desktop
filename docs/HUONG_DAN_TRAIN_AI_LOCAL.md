# Huấn luyện và kiểm tra AI local

**Cập nhật · 07/12/2026.** Tài liệu này hướng dẫn lệnh vận hành `train_model.py` và `train_pes.py` để huấn luyện, đánh giá và xác minh model cục bộ.

> [!IMPORTANT]
> **Quy tắc bắt buộc trước khi train bản thương mại:** Đọc kỹ [BAN_QUYEN_VA_DU_LIEU_TRAIN.md](BAN_QUYEN_VA_DU_LIEU_TRAIN.md). Model hiện có trong Git (`models/loai-mui.json.gz`, SHA-256 `a50a12c9...`) là **bản thử nghiệm nội bộ cũ** có chứa mẫu xưởng vướng bản quyền thương hiệu và mẫu Geneva CC BY-SA 4.0 — **TUYỆT ĐỐI KHÔNG dùng để đóng gói bán thương mại**.

## 1. Tổng quan các model trong hệ thống

1. **Model phân loại loại mũi (`Stitch Classifier` — `RUN` / `SATIN` / `TATAMI`):**
   - *Bản hiện tại (thử nghiệm nội bộ):* Random Forest CPU 150 cây, 6 feature hình học cơ bản (`mau_theu.py`), nhãn suy heuristic từ PES (`train_pes.py`).
   - *Bản mục tiêu thương mại v1.0:* Train sạch từ đầu trên **Corpus Thương mại Sạch** (0% dữ liệu cách ly), nâng cấp lên **14 feature hình thái** và dùng **nhãn thật do thợ rà soát (Assisted Labeling) + Synthetic Ground-Truth** ([BAN_QUYEN_VA_DU_LIEU_TRAIN.md](BAN_QUYEN_VA_DU_LIEU_TRAIN.md)).
2. **Model đánh giá ảnh khó (`Embroidery-Readiness Quality Gate` — Mới):**
   - Phân loại ảnh đầu vào thành `READY_FLAT` / `NEEDS_CLEANUP` / `PORTRAIT_OR_PHOTO` để kích hoạt gợi ý nút **Tối giản sang mẫu thêu** ([AI_TOI_GIAN_ANH_SANG_THEU.md](AI_TOI_GIAN_ANH_SANG_THEU.md)).

## 2. Nhật ký các lần đã train cũ (Lưu vết để đối chiếu & cách ly)

Các phiên dưới đây là **dữ liệu lịch sử nội bộ** (không dùng cho thương mại), được giữ lại hồ sơ SHA-256 để chống lẫn vào bản phát hành:

| Mốc | Dữ liệu & kết quả lịch sử | Trạng thái bản quyền |
|---|---|---|
| 30/11–01/12/2026 | `mau_theu`, **94 PES / 1.011 vùng**. | Cách ly — chưa xác minh quyền từng mẫu. |
| 02/12/2026 | `mau_theu` + `mau_theu_2` + `mau_theu_3` (**323 PES duy nhất / 3.020 vùng**), lưu ở `models/loai-mui-xuong.json.gz`. | **Cách ly — có mẫu thương hiệu (`doreamon`, `coca`, `pepsi`, `kirby`...).** |
| 04/12/2026 (Commit `a836116`) | Xưởng + Geneva (**407 PES / 3.625 vùng**, trọng số Geneva `0.75`, 359 nhóm độc lập, CV5 Macro F1 `0.956` trên nhãn suy). Lưu mặc định trong Git (`models/legacy-pair.json`). | **Cách ly — có mẫu thương hiệu + Geneva CC BY-SA 4.0.** |

| File lịch sử đang khóa để đối chiếu nội bộ | SHA-256 |
|---|---|
| `models/loai-mui.json.gz` (Experimental only) | `a50a12c98e565653feb3c720d80e481227a9bd3041dfa05d8599328709660c3f` |
| `models/bao-cao-train.txt` (Experimental only) | `5980ba0eb236e5bbbee04151dfb68fba071bc3a409a59a7e1e6272bfd33a0346` |

## 3. Quy trình chuẩn bị dữ liệu & Train với Manifest thương mại

Mọi lần train cho bản thương mại phải chạy qua `train_model.py` với `manifest.json` (`schema_version: 1`, `purpose: "commercial"`):

| Trường trong `manifest.json` | Quy định bắt buộc |
|---|---|
| `id`, `family`, `split` | ID mẫu, ID họ thiết kế (gom mọi biến thể cùng logo/nhân vật vào 1 họ), và 1 trong `train`, `dev`, `acceptance`. |
| `provenance` | Dùng `{"kind": "human", "reviewed_by": "...", "reference": "..."}` cho toàn bộ tập `dev` và `acceptance` thương mại (cấm dùng `heuristic` ở tập nghiệm thu!). Dùng `synthetic` cho dữ liệu SVG toán học bổ trợ trong tập `train`. |
| `assets` | Phải khai báo `path`, `sha256`, `source`, `license` (chỉ chấp nhận `Proprietary-Owned`, `CC0`, `MIT`, `Apache-2.0`, `BSD`), `rights_reviewed_by`, `rights_reference`, và `permissions` (`commercial:train`, `commercial:release-model`, `commercial:evaluate`). |
| `acceptance_criteria` | Mã hồ sơ tiêu chí khóa trước khi chấm trên tập `acceptance`. |

### Lệnh train và nghiệm thu trên macOS / Windows

```sh
# macOS (chạy từ thư mục gốc)
TRAIN_RUN=$(mktemp -d)
.venv/bin/python -B train_model.py train --manifest corpus_commercial/manifest.json \
  --out "$TRAIN_RUN/selected" --new-data-weight 0.35

# Chỉ chạy evaluate sau khi đã chọn ứng viên tốt nhất trên dev:
.venv/bin/python -B train_model.py evaluate --manifest corpus_commercial/manifest.json \
  --run "$TRAIN_RUN/selected" --out "$TRAIN_RUN/acceptance.json"
```

```powershell
# Windows PowerShell
$python = '.\.venv\Scripts\python.exe'
$trainRun = Join-Path 'models' ('run-' + [Guid]::NewGuid().ToString('N'))
& $python -B train_model.py train --manifest corpus_commercial\manifest.json `
  --out (Join-Path $trainRun 'selected') --new-data-weight 0.35
& $python -B train_model.py evaluate --manifest corpus_commercial\manifest.json `
  --run (Join-Path $trainRun 'selected') --out (Join-Path $trainRun 'acceptance.json')
```

### Kiểm thử tái lập pipeline (chỉ dùng dữ liệu tự tạo)
```sh
.venv/bin/python -B -m unittest tests.test_model_pipeline
```

## 4. Lưu ý về `adapt-sample` (Học bổ sung theo 1 mẫu cụ thể)

- `train_model.py adapt-sample` tạo bộ phân loại cục bộ chỉ kích hoạt khi trùng khớp tuyệt đối `artwork_sha256` + `width_mm` + `min_area_mm2`.
- Dùng `adapt-sample` cho mục đích **lưu nhanh nhãn đã sửa của 1 đơn hàng xưởng**; muốn model tổng quát hóa sang ảnh mới thì bắt buộc đưa cặp `(artwork, vung.json, nhan.csv)` sạch bản quyền vào `corpus_commercial/manifest.json` và train lại toàn cục.

## 5. Xác minh model trước khi đóng gói bộ cài `.EXE`

Khi đóng gói bộ cài thương mại ([PHAT_HANH_VA_VAN_HANH_EXE.md](PHAT_HANH_VA_VAN_HANH_EXE.md)), `winforms/package.py --commercial` kiểm tra bắt buộc:
1. `run.json` khớp SHA-256 với `loai-mui.json.gz`, `baseline.json.gz`, `bao-cao-train.txt`.
2. `acceptance.json` chỉ dùng nhãn người (`human`), không có rò rỉ họ thiết kế, không có SHA-256 nào nằm trong sổ cách ly bản quyền.
3. `approval.json` có đủ chữ ký người duyệt và tham chiếu 4 bằng chứng: `rights` (bản quyền), `quality` (chỉ số F1 & tỷ lệ sửa tay), `windows` (test thực tế trên Windows), và `swatches` (ảnh thêu thật đạt `QA-01`, `QA-02`, `QA-03`).

```json
{
  "schema_version": 1,
  "decision": "approved",
  "approved_by": "Tên hoặc ID chủ sản phẩm",
  "run_sha256": "SHA-256 của run.json",
  "acceptance_sha256": "SHA-256 của acceptance.json",
  "evidence": {
    "rights": "Biên bản kiểm kê corpus sạch 0% file cách ly",
    "quality": "Kết quả acceptance.json (nhãn người) & tỷ lệ sửa tay < 12%",
    "windows": "Biên bản test bộ cài .EXE trên Windows x64 sạch",
    "swatches": "Ảnh thêu thật Cotton/Polo/Jersey đạt QA-01, QA-02, QA-03"
  }
}
```
