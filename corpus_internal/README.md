# Kho Dữ liệu Huấn luyện Nội bộ Xưởng (`corpus_internal/`)

Thư mục này phục vụ train **Model Nội bộ v2** (kế thừa từ `models/loai-mui.json.gz`, không phá vỡ luồng xuất PES hiện tại).

## Các tệp chính
- [`inventory.md`](./inventory.md): Báo cáo kiểm kê toàn bộ 4 thư mục `mau_theu*`, danh sách 53 SVG nguồn mở sạch S2 và 29 file `.EMB` chưa có PES.
- [`studio_split_plan.json`](./studio_split_plan.json): Kế hoạch chia `train / dev / acceptance` chống rò rỉ họ thiết kế kèm SHA-256 (không sao chép file nhị phân trùng vào Git).
- [`manifest.json`](./manifest.json): Manifest `purpose: "internal"` hợp lệ (giữ nguyên các mẫu `human` đã duyệt khi cập nhật).

## Lệnh train kết hợp đầy đủ 407 PES xưởng + Synthetic (không nhân bản vào Git)

```bash
# 1. Tạo bản dựng kết hợp tạm trong /tmp/studio_corpus (synthetic vào train, baseline đủ 3 lớp RUN/SATIN/TATAMI)
.venv/bin/python -B tools/build_internal_manifest.py --out corpus_internal --materialize-studio-dir /tmp/studio_corpus

# 2. Train model nội bộ v2 với train_model.py
.venv/bin/python -B train_model.py train --manifest /tmp/studio_corpus/manifest.json --out /tmp/model_v2_run --new-data-weight 0.35 --feature-version 2 --algo hgb
```
