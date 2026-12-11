# Tài liệu Tổng hợp & Hướng dẫn Build, Đóng gói và Nghiệm thu Model v2 trên Windows x64 Thật

> **Ngày cập nhật:** `2026-12-11` · **Commit mốc:** `98dc809408d8bd2a146211c71e6fa92331a978e2` (`develop`)
> **Mục tiêu:** Ghi lại đầy đủ các bước đã triển khai và kiểm duyệt cho Plan 1 + Plan 2, đồng thời cung cấp quy trình chuẩn từng bước để **train lại (khi có nhãn tay), build ứng dụng mang Model v2, chạy kiểm thử tự động, benchmark A/B, thêu swatch thực tế và nghiệm thu Go / No-Go trên máy Windows x64 thật**.
> **Nguyên tắc an toàn hiện tại:** Giữ nguyên model hiện hành [models/loai-mui.json.gz](file:///Users/thanhtuan/Documents/embroidery_tool/models/loai-mui.json.gz) (`sha256: a50a12c98e565653feb3c720d80e481227a9bd3041dfa05d8599328709660c3f`) cho tới khi chốt đủ cổng **F2** và **Track 2 Windows x64**.

---

## 1. Tổng hợp các Bước đã Thực hiện & Trạng thái Hiện tại

Quá trình nâng cấp được tách thành **2 luồng song song không xung đột file**, phát triển tăng dần trên nền model `v1` hiện có và ưu tiên kiểm chứng **nội bộ xưởng (`purpose: "internal"`)** trước.

### 1.1. Plan 1 (Agent 1) — Lõi Model v2 (`18` đặc trưng + GBDT thuần NumPy + Pipeline Train)
- **Biên bản chi tiết:** [REVIEW_PLAN_1_MODEL_V2_CORE.md](file:///Users/thanhtuan/Documents/embroidery_tool/docs/REVIEW_PLAN_1_MODEL_V2_CORE.md) · Hồ sơ tái lập: [dist/plan-1-review/REVIEW.md](file:///Users/thanhtuan/Documents/embroidery_tool/dist/plan-1-review/REVIEW.md)
- **Phạm vi (7 file):** `mau_theu.py`, `model_bundle.py`, `stitch_engine.py`, `train_model.py`, `train_pes.py`, `requirements-train.txt`, `tests/test_model_v2_upgrade.py` (`plan-1.patch`: `94,887 bytes`, `git apply --check` PASS trên `98dc809`).
- **Kết quả sau khi đóng dứt điểm F1, F3, F4:**
  - **Hạ tầng kỹ thuật Plan 1: `PASS`** (`84/84 SHA256SUMS` OK, `137/137` unit test Python trong `tests/` + `19/19` test trong `winforms/tests/` PASS khi chạy với `PYTHONPATH=.:dist/plan-1-review/deps`).
  - **F1 (`< 10 ms/ảnh` trong `extract_regions`): ĐÃ SỬA & ĐẠT.** Đo qua `reproduce_feature_timing.py`:
    - `8` luồng OpenCV: lưới 150 vùng `-7.006 ms` (`repeat: -7.204 ms`), `vi_du.png` `+0.442 ms`, `mau-phang.png` `+2.111 ms`.
    - `1` luồng OpenCV: lưới 150 vùng `-5.618 ms`, `vi_du.png` `+0.681 ms`, `mau-phang.png` `+2.891 ms`.
    - Lưới 150 vùng đa màu dị dạng có lỗ: `+1.92 ms` (8 luồng) / `+1.80 ms` (1 luồng).
  - **F3 (`--satin-thin-weight` default khi v1) & F4 (`holed_regions.macro_f1`): ĐÃ SỬA & ĐẠT.** `holed_regions.macro_f1` đạt `1.0` trên tập chuẩn thay vì bị ép trần `0.6667`.
  - **Suy luận thuần NumPy (`stitch_engine.py`):** `max_abs_diff = 2.220e-16` trên 500 vector có `NaN` với HGB; `runtime_smoke.py` PASS khi chặn `sklearn`/`lightgbm`/`scipy`/`torch`. Trên Apple M3 (150 vùng): model 15 lá mất `1.52 ms` median / `1.68 ms` P95 (scalar), model 31 lá mất `3.65 ms` median / `4.12 ms` P95 (scalar).
  - **Cổng còn mở — F2 & F5:** Chưa được ghi đè [models/loai-mui.json.gz](file:///Users/thanhtuan/Documents/embroidery_tool/models/loai-mui.json.gz) vì chưa có tập **acceptance nhãn người** và chưa kiểm chứng hiệu năng/đầu-cuối/swatch trên **Windows x64 thật**.

### 1.2. Plan 2 (Agent 2) — Corpus Nội bộ, AI Quality Gate, Simplifier & Harness Benchmark
- **Biên bản kiểm duyệt & khắc phục:** [BAO_CAO_KIEM_DUYET_PLAN_2.md](file:///Users/thanhtuan/Documents/embroidery_tool/docs/BAO_CAO_KIEM_DUYET_PLAN_2.md) → [REVIEW_PLAN_2_DATA_QUALITY_BENCHMARK.md](file:///Users/thanhtuan/Documents/embroidery_tool/docs/REVIEW_PLAN_2_DATA_QUALITY_BENCHMARK.md)
- **Kết quả sau khi khắc phục toàn bộ 4 P1 + 2 P2:**
  - **Dữ liệu tổng hợp & xưởng (`corpus_internal/`):** Kiểm kê `407` PES duy nhất đọc được (`359` họ, còn `29` `.EMB` chưa có PES đối ứng), `53` SVG S2 sạch, và `105` SVG synthetic (`2,467` vùng GT v2). Khi materialize cho train, 100% synthetic đi vào `train`, toàn bộ `267` PES `train` mang `baseline: true` đủ `RUN/SATIN/TATAMI`.
  - **Quality Gate (`image_quality_gate.py` + `corpus_internal/quality-gate-internal.json.gz`, `5,962 bytes`):** `evaluate` trên 54 mẫu đọc từ đĩa đạt **`100.0%` (`54/54`)**, `median = 49.37 ms`, `p95 = 106.37 ms` (`<= 150 ms`), `7/8` ảnh `BE01..BE08 @ 80mm` đi thẳng `READY_FLAT (direct)` (`BE06` → `NEEDS_CLEANUP`), `0/8` bị nhầm `PORTRAIT_OR_PHOTO`.
  - **Unit test Plan 2:** `7/7 PASS` (`tests/test_quality_gate_and_simplifier.py`), gồm check trùng đường dẫn materialize, giữ nhãn `human`, xác nhận người ở [assisted_label_tool.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/assisted_label_tool.py), `auto` passthrough, JPEG nén nhiều mức, ROI mắt, lỗ thật và xuất PES cho `portrait_line` / `portrait_poster`.

### 1.3. Kết quả Ghép Thử Thực tế 3 Lệnh Mục 4 trên macOS (Apple M3)
Các lệnh này đã chạy thực tế bằng `.venv/bin/python` (kèm `PYTHONPATH=dist/plan-1-review/deps` cho Lệnh 3 để chạy đủ nhánh vector SVG):

| Lệnh | Đầu vào / Tham số chính | Kết quả thực đo trên macOS |
|---|---|---|
| **1. Materialize Corpus** | `tools/build_internal_manifest.py --out corpus_internal --materialize-studio-dir /tmp/studio_corpus` | Exit `0` (`22s`): `407` PES đọc được + `105` synthetic = `512` mẫu; baseline `train` đủ `["RUN", "SATIN", "TATAMI"]`. |
| **2. Train Model v2 HGB** | `train_model.py train --manifest /tmp/studio_corpus/manifest.json --out runs/internal-v2-cand1 --new-data-weight 0.35 --feature-version 2 --algo hgb` | Exit `0` (`23s`): `run_id = 27bb326fde917d4676ffa2e39f1e59b7b7a3f16a91105e8ed58dba6216798fc5`. Model [runs/internal-v2-cand1/loai-mui.json.gz](file:///Users/thanhtuan/Documents/embroidery_tool/runs/internal-v2-cand1/loai-mui.json.gz) (`34,020 bytes`, `sha256: 51ad30d3...`).<br>Trên `dev` (`76` PES / `651` vùng, **nhãn heuristic**): `Accuracy` `94.93% → 95.70%`, `Macro F1` `0.9511 → 0.9652`, `RUN F1` `0.9691 → 1.0000`, `holed_regions` `0.9316 → 0.9656`, `thin_satin_band` Recall `97.37% → 97.81%`, `wide_band` `0/154` nhầm SATIN. |
| **3. Benchmark A/B 18 mẫu** | `tools/benchmark_windows_suite.py --suite corpus_internal/windows_benchmark_suite.json --model-a models/loai-mui.json.gz --model-b runs/internal-v2-cand1/loai-mui.json.gz` | Exit `0` (`8m12s`), xuất [benchmark_v1_vs_v2_macos.md](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/benchmark_v1_vs_v2_macos.md):<br>• Xuất PES: **`18/18` OK** (`0` blocked) cho cả A và B.<br>• Tổng khe: **`421 → 345`** (`-18.1%`) · Khe max: `10.176 → 10.176 mm²`.<br>• `TRIM Underlay→Cover`: `10 → 13` · Cắt chỉ TB: `65.06 → 66.28`.<br>• Mũi dài `0`: `0 → 0` · Mũi dài max: `6.519 mm` · IoU trung vị: `0.9656 → 0.9654`.<br>• Độ trễ TB: `14,800.79 → 12,462.55 ms` · Peak RAM max: `189.21 MB`.<br>• Theo mẫu: **6 cải thiện** (`C05`, `CUTE133`, `Design3`, `BE04_80mm`, `eval-deg-s2-bicycle`, `eval-deg-s2-pickup-truck`), **0 thoái lui**, **12 giữ nguyên**. |

---

## 2. Chuẩn bị Môi trường trên Máy Windows x64 Thật

### Yêu cầu phần mềm
1. **Windows 10 / 11 x64**.
2. **Python 3.13 (64-bit)** cài sẵn và có trong `PATH` (`py -3.13 --version`).
3. **.NET 10 SDK x64** (`dotnet --version` ≥ `10.0`). Nếu cần build/test `MauTheu.WinForms` hoặc `MauTheu.Desktop` từ Visual Studio 2026, cài workload **.NET desktop development**.
4. *(Cho bước đóng gói ZIP `WinForms`)* File runtime nền `dist\Mau-Theu-Windows-x64-Ve-Truc-Tiep.zip` (hoặc truyền đường dẫn qua `--runtime-zip`).
5. *(Cho bước nghiệm thu mở file & thêu thật)* **PE-DESIGN 11** và/hoặc **Wilcom** + máy thêu thử & vải Cotton / Pique (Polo) / Jersey.

### Thiết lập `.venv` đầy đủ trên Windows (PowerShell tại thư mục gốc repo)
Khác với `.venv` mặc định trên macOS, trên Windows cài đủ [requirements.txt](file:///Users/thanhtuan/Documents/embroidery_tool/requirements.txt) (gồm `skia-pathops==0.9.2`, `svgelements==1.9.6`, `pyembroidery==1.5.1`, `opencv-python-headless`, `scikit-learn`, `resvg-py==0.5.0`, `Pillow`, `pypdfium2`, `ezdxf`, `fonttools`, `numpy`):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Tùy chọn nếu muốn train thêm với --algo lgbm:
.\.venv\Scripts\python.exe -m pip install -r requirements-train.txt
```

Kiểm tra nhanh môi trường sau khi cài:

```powershell
dotnet --version
.\.venv\Scripts\python.exe -B -c "import cv2, numpy, sklearn, pyembroidery, pathops, svgelements, resvg_py; print('ENV_OK', cv2.__version__, numpy.__version__, sklearn.__version__)"
```

---

## 3. Quy trình Dữ liệu, Duyệt Nhãn Tay & Train Model v2 trên Windows

> [!IMPORTANT]
> Kết quả `dev` `96.52%` ở Mục 1.3 hiện mới đo trên **nhãn heuristic** từ file PES xưởng. Để mở khóa nút chặn **F2** một cách chuẩn chỉ theo [REVIEWER.md](file:///Users/thanhtuan/Documents/embroidery_tool/REVIEWER.md), cần duyệt tay tối thiểu ~40–60 mẫu trong split `dev` / `acceptance` bằng `tools\assisted_label_tool.py`.

### Bước 3.1. Dựng manifest kết hợp ngoài thư mục Git
*(Lưu ý: `--materialize-studio-dir` bắt buộc khác và không lồng với `corpus_internal`.)*

```powershell
if (Test-Path C:\temp\studio_corpus) { Remove-Item C:\temp\studio_corpus -Recurse -Force }
.\.venv\Scripts\python.exe -B tools\build_internal_manifest.py --out corpus_internal --materialize-studio-dir C:\temp\studio_corpus
```

### Bước 3.2. Train Model v2 (`HGB`, 18 features)
```powershell
if (Test-Path runs\internal-v2-cand1) { Remove-Item runs\internal-v2-cand1 -Recurse -Force }
.\.venv\Scripts\python.exe -B train_model.py train `
  --manifest C:\temp\studio_corpus\manifest.json `
  --out runs\internal-v2-cand1 `
  --new-data-weight 0.35 `
  --feature-version 2 `
  --algo hgb
```

Đầu ra cần kiểm tra:
- `runs\internal-v2-cand1\loai-mui.json.gz` (model ứng viên)
- `runs\internal-v2-cand1\bao-cao-train.txt` (`Macro F1`, `thin_satin_band`, `wide_band`, `holed_regions`)
- `runs\internal-v2-cand1\run.json` (khóa SHA-256 mã nguồn, manifest, tham số)

### Bước 3.3. Quy trình Nghiệm thu F2 & Duyệt Nhãn Tay trên Windows (Chi tiết từng bước)

Để tránh tốn công duyệt tay khi chưa cần thiết nhưng vẫn nghiệm thu chính xác **F2**, hãy chia làm **2 mức**:

- **Mức 1 — Test thực tế nội bộ nhanh trên Windows (làm ngay, chưa cần duyệt tay):**
  Dùng luôn model [runs/internal-v2-cand1/loai-mui.json.gz](file:///Users/thanhtuan/Documents/embroidery_tool/runs/internal-v2-cand1/loai-mui.json.gz) đóng gói theo **Mục 4 (Cách B)**, chạy benchmark 18 mẫu cố định trên Windows (**Mục 5.3**), mở PES trong PE-DESIGN/Wilcom và thêu **5–6 swatch mẫu thật** (**Mục 5.4**) để xác nhận bằng mắt thật xem v2 đáng thay `v1` hay chưa.
- **Mức 2 — Chốt đóng F2 bằng nhãn người (trước khi ghi đè `models\loai-mui.json.gz`, bắt buộc 100% nếu làm bản `--commercial`):**
  Duyệt tay tối thiểu **20–30 mẫu** đại diện cho nội bộ (hoặc chuẩn **40–60 mẫu** để khóa dài hạn / thương mại) qua [assisted_label_tool.py](file:///Users/thanhtuan/Documents/embroidery_tool/tools/assisted_label_tool.py), chú trọng các ca **dải mảnh `1.2–2.5 mm`**, **vùng có lỗ** và **nét mặt nhỏ**.

#### Checklist 6 bước duyệt nhãn tay & đo `acceptance` chuẩn xác

1. **Lọc đúng ảnh thuộc split `acceptance` (không lấy nhầm mẫu từ `train`):**
   Trong [studio_split_plan.json](file:///Users/thanhtuan/Documents/embroidery_tool/corpus_internal/studio_split_plan.json) hiện có **`37` mẫu `acceptance`** (và `47` mẫu `dev`) đã có ảnh gốc khớp tên (`matched_artworks`). Lọc và copy vào `corpus_internal\human_artwork\` (giữ nguyên tên file gốc để tool tự nhận `family` và `split`):
   ```powershell
   New-Item -ItemType Directory -Path corpus_internal\human_artwork -Force | Out-Null
   .\.venv\Scripts\python.exe -B -c "
   import json, shutil
   from pathlib import Path
   plan = json.loads(Path('corpus_internal/studio_split_plan.json').read_text(encoding='utf-8'))
   copied = 0
   for rec in plan['studio_pes_splits']:
       if rec.get('split') == 'acceptance' and rec.get('matched_artworks'):
           src = Path(rec['matched_artworks'][0])
           if src.is_file():
               shutil.copy2(src, Path('corpus_internal/human_artwork') / src.name)
               copied += 1
   print('Copied acceptance artworks:', copied)
   "
   ```
2. **Sinh bộ hồ sơ gợi ý (`prepare`) kèm khóa `family` & `split`:**
   ```powershell
   .\.venv\Scripts\python.exe -B tools\assisted_label_tool.py prepare `
     --inputs corpus_internal\human_artwork\* `
     --out-dir corpus_internal\human_review `
     --model runs\internal-v2-cand1\loai-mui.json.gz `
     --width-mm 80 `
     --split-plan corpus_internal\studio_split_plan.json
   ```
   *(Cả ảnh nguồn `human_artwork\*` và `human_review\*` đều nằm trong `corpus_internal\` — đây là điều kiện bắt buộc khi đăng ký ở bước 4.)*
3. **Soi & sửa nhanh `.nhan.csv` (trung bình 1–2 phút/mẫu):**
   - Mở song song **`<id>.preview.png`** (đánh số vùng `1, 2, ...`; các vùng AI kém tự tin hoặc nằm ở biên nhạy cảm đã được **khoanh khung đỏ + đánh dấu `*<id>`**) và file **`<id>.nhan.csv`** (Excel hoặc VS Code, giữ UTF-8).
   - Ưu tiên lọc các dòng có **`can_xem_lai = 1`**. Quy chuẩn chọn cột `mui`:
     - `RUN`: nét chạy / viền quá mảnh (`< 1.0 mm`), không đủ bề rộng satin.
     - `SATIN`: cột hẹp / chữ / viền (`~1.2–6.5 mm`), không có lỗ rộng.
     - `TATAMI`: mảng phủ nền rộng hoặc vùng có lỗ bên trong.
     - `SKIP`: vùng nhiễu / đốm rác không đáng thêu.
   - *(Mẹo kiểm nhanh)* Với các mẫu có `TRIM Underlay→Cover` ở benchmark, soi kỹ xem vùng lót/phủ có bị chia cắt nhầm nhãn hay không.
   - **Bắt buộc:** Sau khi kiểm xong **mọi dòng của mẫu** (kể cả khi giữ nguyên gợi ý AI), sửa cột **`xac_nhan`** từ `0` thành **`1`** (hoặc `OK`) rồi lưu file.
4. **Xác minh & đăng ký nhãn người vào `corpus_internal\manifest.json`:**
   *(Điều kiện bắt buộc: `--reviewed-by` là tên thật khác `studio-digitizer`, `--reference` khác rỗng, mọi dòng đã `xac_nhan=1`.)*
   ```powershell
   .\.venv\Scripts\python.exe -B tools\assisted_label_tool.py verify `
     --dir corpus_internal\human_review `
     --split-plan corpus_internal\studio_split_plan.json `
     --register-manifest corpus_internal\manifest.json `
     --reviewed-by "TenNguoiDuyet" `
     --reference "ACCEPTANCE-NOI-BO-2026-12"
   ```
5. **Ghép nhãn người vào bản train/evaluate và chạy `train_model.py evaluate`:**
   > [!NOTE]
   > `train_model.py evaluate` yêu cầu `manifest` đánh giá phải khớp SHA-256 với `manifest` đã dùng khi `train`. Vì `--materialize-studio-dir` chỉ chép PES heuristic + synthetic vào `C:\temp\studio_corpus`, hãy chép kèm nhánh `human_artwork`/`human_review` và trộn các mẫu `human` từ `corpus_internal\manifest.json` vào `C:\temp\studio_corpus\manifest.json` **trước khi `train`**, rồi chạy `evaluate`:

   ```powershell
   # 1. Dựng C:\temp\studio_corpus (407 PES + 105 synthetic)
   if (Test-Path C:\temp\studio_corpus) { Remove-Item C:\temp\studio_corpus -Recurse -Force }
   .\.venv\Scripts\python.exe -B tools\build_internal_manifest.py --out corpus_internal --materialize-studio-dir C:\temp\studio_corpus

   # 2. Chép human_artwork + human_review và nối các mẫu human vào C:\temp\studio_corpus\manifest.json
   Copy-Item corpus_internal\human_artwork C:\temp\studio_corpus\human_artwork -Recurse -Force
   Copy-Item corpus_internal\human_review  C:\temp\studio_corpus\human_review  -Recurse -Force
   .\.venv\Scripts\python.exe -B -c "
   import json
   from pathlib import Path
   mat_p = Path('C:/temp/studio_corpus/manifest.json')
   ci_p = Path('corpus_internal/manifest.json')
   mat = json.loads(mat_p.read_text(encoding='utf-8'))
   ci = json.loads(ci_p.read_text(encoding='utf-8'))
   human = [s for s in ci['samples'] if s.get('provenance', {}).get('kind') == 'human']
   seen = {s['id'] for s in mat['samples']}
   for s in human:
       if s['id'] in seen:
           s['id'] = 'human-' + s['id']
       mat['samples'].append(s)
   mat_p.write_text(json.dumps(mat, ensure_ascii=False, indent=2), encoding='utf-8')
   print('Merged human samples:', len(human), '| Total samples:', len(mat['samples']))
   "

   # 3. Train lại trên manifest tổng hợp có human -> Evaluate trên acceptance
   if (Test-Path runs\internal-v2-cand2) { Remove-Item runs\internal-v2-cand2 -Recurse -Force }
   .\.venv\Scripts\python.exe -B train_model.py train `
     --manifest C:\temp\studio_corpus\manifest.json `
     --out runs\internal-v2-cand2 `
     --new-data-weight 0.35 --feature-version 2 --algo hgb

   .\.venv\Scripts\python.exe -B train_model.py evaluate `
     --manifest C:\temp\studio_corpus\manifest.json `
     --run runs\internal-v2-cand2 `
     --out runs\internal-v2-cand2\acceptance.json
   ```
6. **Đọc chỉ số chốt PASS F2 trong `runs\internal-v2-cand2\acceptance.json`:**
   Chạy lệnh in nhanh so sánh trên tập `human` (`comparison.by_provenance.human`):
   ```powershell
   .\.venv\Scripts\python.exe -B -c "
   import json
   r = json.loads(open('runs/internal-v2-cand2/acceptance.json', encoding='utf-8').read())['comparison']
   print('OVERALL candidate:', r['candidate']['macro_f1'], 'slices:', r['candidate']['slice_metrics'])
   h = r['by_provenance'].get('human', {})
   if h:
       print('HUMAN baseline MacroF1:', h['baseline']['macro_f1'], '-> candidate MacroF1:', h['candidate']['macro_f1'])
       print('HUMAN candidate per_class:', h['candidate']['per_class'])
   "
   ```
   **Ngưỡng đạt F2:**
   - `HUMAN candidate Macro F1 >= 0.90` và **`>= HUMAN baseline`** (không tụt so với v1/baseline).
   - `thin_satin_band.satin_recall >= 0.92` và `satin_to_run == 0`.
   - `wide_band.tatami_to_satin_rate == 0.0`.
   - `holed_regions.macro_f1 >= baseline`.

---

## 4. Cách Build & Đóng gói Ứng dụng Chứa Model v2 để Test trên Windows Thật

Không sửa hay ghi đè `models\loai-mui.json.gz` trong repo khi đang thử nghiệm. Có 3 cách test từ nhanh tới đầy đủ:

### Cách A — Test nhanh qua CLI (Không cần build GUI)
Chạy `ve_theu.py` trỏ `--model` trực tiếp tới model v2 mới train để xuất PES và mở bằng **PE-DESIGN 11 / Wilcom**, so đối xứng với model `v1`:

```powershell
# Xuất PES bằng v1 (mặc định)
.\.venv\Scripts\python.exe -B ve_theu.py "vi_du.png" --app pe-design --width-mm 80 --fabric Cotton `
  --model models\loai-mui.json.gz --export-pes C:\temp\out_v1.pes

# Xuất PES bằng v2 cand1
.\.venv\Scripts\python.exe -B ve_theu.py "vi_du.png" --app pe-design --width-mm 80 --fabric Cotton `
  --model runs\internal-v2-cand1\loai-mui.json.gz --export-pes C:\temp\out_v2.pes
```

### Cách B — Build & Đóng gói `MauTheu.WinForms` kèm Model v2 (Khuyến nghị test trên máy xưởng)
Script [winforms/package.py](file:///Users/thanhtuan/Documents/embroidery_tool/winforms/package.py) hỗ trợ `--model-run runs\internal-v2-cand1` để đóng gói **bản thử nội bộ** (KHÔNG truyền `--commercial`, vì `--commercial` yêu cầu thêm `--acceptance`, `--release-approval` và sạch 100% sổ cách ly). `package.py` tự kiểm tra checksum toàn bộ wheel, chặn hàm OpenCV `videoio` và chạy `audit_runtime_zip(..., require_pe=True)` cho nhị phân Windows x64.

```powershell
# 1. Tải wheels CPython 3.13 Windows x64 đã khóa SHA-256 (bỏ qua nếu thư mục dist\phase-c-wheels đã có đủ)
.\.venv\Scripts\python.exe -m pip download --only-binary=:all: --require-hashes `
  --platform win_amd64 --implementation cp --python-version 3.13 --abi cp313 `
  -r winforms\requirements-windows-x64.txt -d dist\phase-c-wheels

# 2. Publish MauTheu.WinForms (self-contained win-x64)
dotnet publish winforms\src\MauTheu.WinForms\MauTheu.WinForms.csproj `
  -c Release -r win-x64 --self-contained true -o dist\WinForms-build

# 3. Đóng gói ZIP thử nghiệm mang Model v2 cand1 (truyền --runtime-zip nếu file runtime nền không nằm ở dist\Mau-Theu-Windows-x64-Ve-Truc-Tiep.zip)
.\.venv\Scripts\python.exe -B winforms\package.py `
  --publish-dir dist\WinForms-build `
  --pyembroidery-wheel dist\phase-c-wheels\pyembroidery-1.5.1-py2.py3-none-any.whl `
  --phase-c-wheel-dir dist\phase-c-wheels `
  --model-run runs\internal-v2-cand1 `
  --output dist\Mau-Theu-WinForms-x64-v2-test.zip

# 4. Giải nén và chạy MauTheu.exe
Expand-Archive -LiteralPath .\dist\Mau-Theu-WinForms-x64-v2-test.zip -DestinationPath C:\temp\MauTheu-v2-test -Force
Get-Content C:\temp\MauTheu-v2-test\runner\models\package.json
Start-Process C:\temp\MauTheu-v2-test\MauTheu.exe
```

Kiểm tra nhanh `package.json`: mục `"kind"` là `"experimental"` và SHA-256 của `loai-mui.json.gz` khớp với `runs\internal-v2-cand1\loai-mui.json.gz`.

### Cách C — Build & Chạy `MauTheu.Desktop` (Avalonia UI + SkiaSharp) trên Windows x64
Với `MauTheu.Desktop`, tạo bản publish win-x64 và dùng biến môi trường `MAUTHEU_RUNNER_DIR` trỏ vào **bản sao runner chứa model v2** (để không chạm `models\loai-mui.json.gz` trong repo):

```powershell
# 1. Publish Desktop win-x64
dotnet publish winforms\src\MauTheu.Desktop\MauTheu.Desktop.csproj `
  -c Release -r win-x64 --self-contained true -o dist\Desktop-win-x64

# 2. Tạo bản sao runner từ gói đã giải nén ở Cách B (hoặc từ thư mục repo) và thay riêng model v2 vào bản sao
if (Test-Path C:\temp\runner-v2-test) { Remove-Item C:\temp\runner-v2-test -Recurse -Force }
Copy-Item -Path C:\temp\MauTheu-v2-test\runner -Destination C:\temp\runner-v2-test -Recurse -Force
Copy-Item -LiteralPath .\runs\internal-v2-cand1\loai-mui.json.gz -Destination C:\temp\runner-v2-test\models\loai-mui.json.gz -Force

# 3. Chạy MauTheu.Desktop dùng runner v2 và Python runtime x64
$env:MAUTHEU_RUNNER_DIR = "C:\temp\runner-v2-test"
$env:MAUTHEU_PYTHON = "C:\temp\runner-v2-test\runtime\python.exe"
.\dist\Desktop-win-x64\MauTheu.Desktop.exe
```

*(Nếu chạy trực tiếp bằng `.venv\Scripts\python.exe` trên máy dev, có thể gán `$env:MAUTHEU_PYTHON = "$((Get-Location).Path)\.venv\Scripts\python.exe"` và copy các file `*.py` + `embroidery_formats\` từ repo vào `C:\temp\runner-v2-test\`.)*

---

## 5. Quy trình Test & Nghiệm thu Đầy đủ trên Máy Windows x64 Thật

### Bước 5.1. Kiểm thử tự động (Python + .NET)
Chạy từ thư mục gốc repo sau khi cài `.venv` theo Mục 2:

```powershell
# 1. Toàn bộ unit test Python (hiện 137 test gồm Stitch Engine, Vector SVG, Codec, Plan 1 v2 & Plan 2 Quality Gate)
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p "test_*.py" -v

# 2. Bộ test đóng gói & runtime audit WinForms Python (19 test)
.\.venv\Scripts\python.exe -B -m unittest discover -s winforms\tests -p "test_*.py" -v

# 3. Toàn bộ test .NET (MauTheu.Tests + MauTheu.Desktop.Tests + DesktopRender.Tests) với Python runner thật
$env:MAUTHEU_PHASE1_RUNNER = (Get-Location).Path
$env:MAUTHEU_PHASE1_PYTHON = "$((Get-Location).Path)\.venv\Scripts\python.exe"
dotnet test winforms\MauTheu.slnx --nologo
```

### Bước 5.2. Kiểm chứng Runtime Thuần NumPy, Hiệu năng CPU Windows & Quality Gate
```powershell
# 1. Xác nhận model v2 chạy suy luận không import sklearn/lightgbm/scipy/torch
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe -B dist\plan-1-review\runtime_smoke.py runs\internal-v2-cand1\loai-mui.json.gz

# 2. Đo chi phí trích xuất 18 đặc trưng trên CPU Windows (mục tiêu < 10 ms/ảnh)
.\.venv\Scripts\python.exe -B dist\plan-1-review\reproduce_feature_timing.py
.\.venv\Scripts\python.exe -B dist\plan-1-review\reproduce_feature_timing.py --opencv-threads 1

# 3. Đánh giá Quality Gate trên máy Windows thật (yêu cầu Accuracy/Recall >= 95%, p95 <= 150 ms)
.\.venv\Scripts\python.exe -B image_quality_gate.py evaluate `
  --model corpus_internal\quality-gate-internal.json.gz `
  --manifest corpus_internal\quality_gate_eval\eval_manifest.json `
  --out-json corpus_internal\quality_gate_eval_windows.json `
  --out-md corpus_internal\quality_gate_eval_windows.md
```

### Bước 5.3. Benchmark A/B Cố định 18 mẫu (`v1` vs `v2`) & Auto Quality-Gate trên Windows x64
```powershell
# 1. So sánh thuần Model v1 vs Model v2 trên bộ 18 mẫu cố định (có đủ skia-pathops cho SVG vector)
.\.venv\Scripts\python.exe -B tools\benchmark_windows_suite.py `
  --suite corpus_internal\windows_benchmark_suite.json `
  --model-a models\loai-mui.json.gz `
  --model-b runs\internal-v2-cand1\loai-mui.json.gz `
  --out-md corpus_internal\benchmark_v1_vs_v2_windows.md `
  --out-json corpus_internal\benchmark_v1_vs_v2_windows.json

# 2. Kiểm tra A/B bật Quality-Gate Auto Preprocessing (--simplify-mode-b auto) trên 12 ca hỗn hợp
.\.venv\Scripts\python.exe -B tools\benchmark_windows_suite.py `
  --suite corpus_internal\simplify_ab_suite.json `
  --model-a runs\internal-v2-cand1\loai-mui.json.gz `
  --model-b runs\internal-v2-cand1\loai-mui.json.gz `
  --simplify-mode-b auto `
  --quality-model corpus_internal\quality-gate-internal.json.gz `
  --out-md corpus_internal\benchmark_simplify_ab_windows.md `
  --out-json corpus_internal\benchmark_simplify_ab_windows.json
```

**Tiêu chí đọc kết quả Benchmark Windows:**
- Xuất PES đạt `18/18` (`blocked == 0`), `zero_len_stitches == 0`, `max_stitch_mm <= 6.8 mm`.
- So `Common OK`: tổng khe mô phỏng giảm hoặc không tăng, `median_iou` giữ nguyên/tăng, không xuất hiện ca thoái lui hình học nặng.
- Mở `benchmark_v1_vs_v2_windows.json` để soi riêng từng ca có **`TRIM Underlay→Cover > 0`** (vì macOS đang ghi nhận `10 → 13` từ v1 sang v2; ngưỡng `QA-01` chuẩn đích là `0`).

### Bước 5.4. Nghiệm thu Giao diện Windows & Thêu Swatch Thực tế (Track 2 / HW-02)
1. **Giao diện Windows thật (`MauTheu.WinForms` & `MauTheu.Desktop`):**
   - Kiểm tra hiển thị ở **DPI 100%, 125%, 150%**, **Light / Dark mode**, đổi **VI / EN** không cắt chữ hay mất vùng đã chọn.
   - Nạp ảnh xuất mẫu `30.000+` mũi, kiểm tra pan/zoom & Stitch Simulator.
   - Mở thử file `.PES` xuất từ bản v2 trong **PE-DESIGN 11** và **Wilcom**; kiểm tra nút **Vẽ vào bản thiết kế đang mở**.
2. **Danh sách mẫu ưu tiên thêu swatch thực tế trên máy xưởng:**

| Mẫu kiểm thử | Khổ / Vải | Lý do phải thêu swatch đối chiếu v1 vs v2 |
|---|---|---|
| `Design3.PNG` | `80 mm`, Cotton | Ca cải thiện khe mạnh nhất ở benchmark macOS (`219 → 154` khe, IoU `0.861 → 0.873`) — kiểm tra mặt thêu có kín, không nhăn. |
| `CUTE133.PNG` | `65 mm`, Pique | Ca có khe max `10.176 mm²` và số cắt chỉ tăng nhẹ (`174 → 190`) — soi rõ điểm cắt chỉ thừa và khe giao mép. |
| `BE04.jpg` | `80 mm`, Cotton | Ca JPG sạch cải thiện cả khe (`4 → 3`), khe max (`1.059 → 0.656`) lẫn TRIM (`73 → 66`). |
| `BE05.jpg` | `22 mm`, Cotton | Ca JPG nét mặt khổ nhỏ Phase D — kiểm tra mắt/nét mảnh có bị mất mũi hoặc thành RUN mảnh quá mức. |
| `black-bird-noto.clipart.svg` | `80 mm`, Cotton | Ca vector SVG sạch có lỗ — kiểm tra bảo toàn lỗ thật `0%` bị lấp mũi phủ. |
| `1–2` ca tăng `TRIM Underlay→Cover` | Theo `benchmark_v1_vs_v2_windows.json` | Kiểm chứng thực tế mặt sau và tiếng cắt máy khi đổi từ `v1` (`10`) sang `v2` (`13`). |

Kiểm tra trực quan sau khi tháo khung: đạt đủ **`QA-01`** (không cắt chỉ vụn giữa lót và phủ), **`QA-02`** (độ dày mảng không mỏng thưa), **`QA-03`** (khít mép không hở lòi vải nền, không lấp lỗ thật).

---

## 6. Cổng Chốt Go / No-Go thay `models/loai-mui.json.gz` & Mẫu Biên bản

### 6.1. Điều kiện Go / No-Go thay Model mặc định

| Phạm vi phát hành | Điều kiện bắt buộc để chốt `GO` (thay `models/loai-mui.json.gz`) |
|---|---|
| **Dùng nội bộ xưởng (`purpose: "internal"`)** | 1. Toàn bộ test Windows x64 PASS (`tests/`, `winforms/tests/`, `dotnet test`).<br>2. `F1` (`extract_regions < 10 ms`) và suy luận 150 vùng (`<= 10 ms`) xác nhận đạt trên CPU Windows thật.<br>3. Đã duyệt nhãn tay tập `dev`/`acceptance` (~40–60 mẫu qua `assisted_label_tool.py`), chạy `train_model.py evaluate` đạt `Macro F1 >= 0.90` và `SATIN Recall (1.2–2.5 mm) >= 0.92` (`>= v1`).<br>4. `benchmark_v1_vs_v2_windows.md` đạt `18/18` OK, `0` thoái lui nghiêm trọng, rà xong các ca `TRIM Underlay→Cover`.<br>5. Thêu swatch thực tế đạt `QA-01..03`. |
| **Phát hành thương mại (`--commercial`)** | Đạt đủ 5 điều kiện trên **VÀ** thêm: `0%` mẫu từ `mau_theu*` / `mau_theu_geneva` (chỉ dùng corpus sạch bản quyền + synthetic `train`), tập `acceptance` `100%` nhãn người, có đủ `manifest.json`, `run.json`, `acceptance.json`, `approval.json` rồi mới chạy `winforms\package.py --commercial ...`. |

### 6.2. Mẫu Biên bản Nghiệm thu Windows x64 (Copy điền sau khi test xong)

```text
Phase / Phạm vi / PR: Nghiệm thu Model v2 (Plan 1 + Plan 2) trên Windows x64 thật
Commit / Phiên bản App: 98dc809408d8bd2a146211c71e6fa92331a978e2 (hoặc commit mới nhất)
Model ứng viên v2 SHA-256 & run_id:
  - file: runs/internal-v2-cand1/loai-mui.json.gz (SHA-256: ...)
  - run_id: ...
  - Quality Gate SHA-256: corpus_internal/quality-gate-internal.json.gz (b58c3811...)
Môi trường test Windows (OS build / CPU / RAM / DPI / Locale): Windows ... x64, DPI 100%/125%/150%
Kết quả test tự động (Python + .NET):
  - tests/: .../137 PASS · winforms/tests/: .../19 PASS
  - dotnet test winforms\MauTheu.slnx: ... PASS
  - F1 feature timing CPU Windows (8T / 1T): ... ms (đạt < 10 ms: PASS/FAIL)
  - Quality Gate evaluate Windows: Accuracy ...%, p95 ... ms
Kết quả Tập Acceptance Nhãn Người (assisted_label_tool -> evaluate):
  - Số mẫu/vùng human: ... · Macro F1: ... · SATIN Recall (1.2–2.5 mm): ... · holed_regions: ...
Kết quả Benchmark Windows (benchmark_v1_vs_v2_windows.md):
  - Xuất PES: .../18 · Tổng khe v1 -> v2: ... -> ... · U2C trims: ... -> ... · Latency TB: ... ms
Kết quả GUI & Thêu Swatch thật (QA-01 / QA-02 / QA-03):
  - PE-DESIGN 11 / Wilcom / MauTheu.exe (100/125/150% DPI): ...
  - Swatch thực tế (Design3, CUTE133, BE04, BE05 @22mm, black-bird SVG): ...
Lỗi chặn / Ghi chú / Người xử lý:
Kết luận (GO / HOLD thay models/loai-mui.json.gz) & Người nghiệm thu:
```
