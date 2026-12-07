# Corpus Thương Mại Sạch Bản Quyền (`corpus_commercial/`)

Thư mục này chứa cấu trúc chuẩn bị cho tập dữ liệu train **Model Thương mại v1.0** sạch 100% bản quyền theo quy trình Clean-Room trong [docs/BAN_QUYEN_VA_DU_LIEU_TRAIN.md](../docs/BAN_QUYEN_VA_DU_LIEU_TRAIN.md).

> **Trạng thái hiện tại:** `template-awaiting-phase-e-clean-samples` — khung manifest đã sẵn sàng, chờ nạp mẫu sạch đã kiểm duyệt quyền sở hữu ở Phase E.

---

## 1. Ba nguồn dữ liệu hợp pháp được phép nạp (`S1`, `S2`, `S3`)

| Mã nguồn | Mô tả | Giấy phép hợp lệ | Lưu ý bắt buộc |
|---|---|---|---|
| **S1** | **Mẫu xưởng tự thiết kế 100% (`In-House-Original`)** | `In-House-Original` | Có xác nhận quyền sở hữu trí tuệ của chủ xưởng (`rights_reviewed_by`, `rights_reference`), không chứa nhân vật/logo/font có bản quyền bên thứ ba. |
| **S2** | **Đồ họa vector nguồn mở sạch không ShareAlike** (OpenClipart CC0, SVG Repo CC0, Google Noto Emoji SVG `Apache-2.0`, Microsoft Fluent Emoji SVG `MIT`, BSD) | `CC0-1.0`, `MIT`, `Apache-2.0`, `BSD-3-Clause` | **Chỉ lấy file `.svg` gốc sạch bản quyền để tự số hóa/gán nhãn lại.** Tuyệt đối **KHÔNG** dùng file `.PES` mang giấy phép `CC BY-SA 4.0` (như `mau_theu_geneva`). |
| **S3** | **Dữ liệu vector tổng hợp toán học tự sinh (Controlled Synthetic SVG)** | `In-House-Original` / `MIT` | Dùng để bổ trợ ca khó khi phát triển nội bộ hoặc kiểm thử hồi quy; tập `acceptance` thương mại **bắt buộc 100% nhãn người (`provenance.kind = "human"`)** và không chứa `synthetic`. |

### Các ràng buộc Clean-Room tự động chặn
- Mọi file có mã **SHA-256** trùng với sổ cách ly [corpus_quarantine/legacy_407_sha256.json](../corpus_quarantine/legacy_407_sha256.json) (407 file `.pes` cũ + 2 model thử nghiệm `models/loai-mui.json.gz`, `models/loai-mui-xuong.json.gz`) sẽ bị **từ chối ngay**.
- Mọi giấy phép chứa token cấm thương mại (`SA`, `NC`, `GPL`, `LGPL`, `AGPL`, `ShareAlike`, `Non-Commercial`, kể cả biến thể `CC BY-SA 4.0`, `CC-BY-NC`, `GPLv3`, `AGPL-3.0`) sẽ bị **từ chối ngay**.

---

## 2. Cấu trúc JSON chuẩn cho từng mẫu trong `manifest.json`

Mỗi phần tử trong mảng `"samples"` của [manifest.json](./manifest.json) phải khai báo đầy đủ nguồn gốc, phân tách họ thiết kế (`family` không được trùng giữa `train`, `dev`, `acceptance`), nhãn người (`human`) và SHA-256 cho từng tệp (`artwork`, `features`, `labels`):

```json
{
  "id": "s1-hoa-sen-001",
  "family": "hoa-sen-001",
  "split": "train",
  "baseline": true,
  "provenance": {
    "kind": "human",
    "reviewed_by": "Tên thợ số hóa",
    "reference": "Phiếu duyệt mẫu nội bộ #001"
  },
  "assets": {
    "artwork": {
      "path": "s1/hoa-sen-001.svg",
      "sha256": "<64-hex-lowercase-sha256>",
      "source": "S1 In-House Studio",
      "license": "In-House-Original",
      "rights_reviewed_by": "Tên người kiểm duyệt bản quyền",
      "rights_reference": "Biên bản bàn giao quyền SHTT #001",
      "permissions": ["commercial:train", "commercial:release-model"]
    },
    "features": {
      "path": "s1/hoa-sen-001.vung.json",
      "sha256": "<64-hex-lowercase-sha256>",
      "source": "S1 In-House Studio",
      "license": "In-House-Original",
      "rights_reviewed_by": "Tên người kiểm duyệt bản quyền",
      "rights_reference": "Trích xuất từ hoa-sen-001.svg",
      "permissions": ["commercial:train", "commercial:release-model"]
    },
    "labels": {
      "path": "s1/hoa-sen-001.nhan.csv",
      "sha256": "<64-hex-lowercase-sha256>",
      "source": "S1 In-House Studio",
      "license": "In-House-Original",
      "rights_reviewed_by": "Tên người kiểm duyệt bản quyền",
      "rights_reference": "Phiếu duyệt mẫu nội bộ #001",
      "permissions": ["commercial:train", "commercial:release-model"]
    }
  }
}
```

> Với mẫu ở `split: "dev"` hoặc `"acceptance"`, đặt `"baseline": false` và dùng `"permissions": ["commercial:evaluate"]`.

---

## 3. Lệnh train, nghiệm thu và đóng gói ở chế độ Clean-Room `--commercial`

```bash
# 1. Train model ứng viên từ corpus sạch (tự động kiểm duyệt SHA-256 cách ly & giấy phép)
.venv/bin/python train_model.py train \
  --commercial \
  --manifest corpus_commercial/manifest.json \
  --out runs/commercial-v1

# 2. Đánh giá cố định trên tập acceptance nhãn người (khóa cứng SHA-256)
.venv/bin/python train_model.py evaluate \
  --commercial \
  --manifest corpus_commercial/manifest.json \
  --run runs/commercial-v1 \
  --out runs/commercial-v1-acceptance.json

# 3. Đóng gói bản thương mại WinForms (kiểm tra approval, sổ cách ly 407 PES/model cũ và license wheel)
.venv/bin/python winforms/package.py \
  --commercial \
  --manifest corpus_commercial/manifest.json \
  --model-run runs/commercial-v1 \
  --acceptance runs/commercial-v1-acceptance.json \
  --release-approval runs/commercial-v1-approval.json \
  --publish-dir winforms/publish \
  --pyembroidery-wheel dist/pyembroidery-1.5.1-py2.py3-none-any.whl
```
