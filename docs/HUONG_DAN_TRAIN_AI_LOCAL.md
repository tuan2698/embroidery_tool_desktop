# Huấn luyện và kiểm tra AI local

`train_model.py` huấn luyện Random Forest bằng CPU và lưu hồ sơ lần chạy theo manifest. Nó dùng cách suy nhãn PES của `train_pes.py` và đọc nhãn vùng từ `vung.json` cùng `nhan.csv` do người số hóa chuẩn bị. `train_pes.py` vẫn hỗ trợ thử nghiệm theo thư mục như trước. Khi sử dụng, `ve_theu.py` đọc model gọn để gợi ý `RUN`, `SATIN` hoặc `TATAMI` cho từng vùng PNG/SVG. Runtime Windows xử lý ảnh và suy luận offline. [RandomForestClassifier](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestClassifier.html)

## Nhật ký các lần đã train

Các phiên dưới đây chạy trên máy Mac local. Nhật ký lệnh ngày 02/12/2026 ghi thư mục dự án lúc đó là `/Users/thanhtuan/Documents/mau-theu-m3` và dùng `.venv/bin/python`. Repo hiện ở `/Users/thanhtuan/Documents/embroidery_tool`. Giờ trong bảng là giờ Việt Nam. Các đường dẫn trong `/private/tmp` là nơi ghi kết quả lúc chạy.

| Mốc | Dữ liệu và kết quả | Nơi lưu và cách đối chiếu |
|---|---|---|
| 30/11–01/12/2026 | Mẫu xưởng ban đầu, **94 PES / 1.011 vùng**. | Cặp model và báo cáo trong `dist/Mau-Theu-Windows-x64.zip` và `dist/Mau-Theu-Windows-x64-Ve-Truc-Tiep.zip` có cùng SHA-256. Hai mốc là ngày tạo ZIP. |
| 02/12, 09:40 | Baseline xưởng từ `mau_theu`, `mau_theu_2`, `mau_theu_3`. Tìm thấy 445 PES, bỏ 122 bản trùng byte, dùng **323 PES / 3.020 vùng**. | Kết quả gốc ở `/private/tmp/mau-theu-training.8EH6XUHh/candidate/`. Model hiện lưu ở `models/loai-mui-xuong.json.gz`. |
| 02/12, 10:53–10:57 | Thêm 84 PES từ `mau_theu_geneva`, tổng cộng **407 PES / 3.625 vùng**. Đã thử trọng số 1,0 và 0,5 cho mỗi vùng nguồn mới so với vùng xưởng. ZIP WinForms ngày 02/12 dùng bản 0,5. | Kết quả thử ở `/private/tmp/mau-theu-geneva.inWE2Cfc/` trong `candidate/` và `weighted/`. Báo cáo trong ZIP lấy từ `weighted/` và có thêm ghi công nguồn Geneva. |
| 02/12, 11:04 | Chạy lại hướng dẫn với `mau_theu`, **94 PES / 1.011 vùng**, rồi xuất kế hoạch PNG/SVG cho Wilcom và PE-DESIGN. | Kết quả kiểm thử hướng dẫn ở `/private/tmp/mau-theu-train-docs.rRkP4b/`. |
| 04/12 | Commit `a836116` lưu cặp model và report từ dữ liệu xưởng + Geneva, **407 PES / 3.625 vùng**, trọng số nguồn mới **0,75** theo báo cáo. | Đây là cặp mặc định trong Git. Báo cáo ghi kết quả nội bộ theo nhãn suy, với 269 nhóm train và 90 nhóm kiểm tra trước khi fit lại toàn bộ. |

Đối chiếu chéo theo nhóm của bản 0,5 cho thấy macro F1 theo nhãn suy trên nguồn mới tăng từ **0,93505 lên 0,94122**, còn trên mẫu xưởng giảm từ **0,95802 xuống 0,95556**. Kết quả này làm căn cứ chọn thí nghiệm tiếp theo. Quyết định phát hành cần thêm tập nghiệm thu do người số hóa xác nhận.

### Cặp model thử nghiệm đang dùng

Lần đóng ZIP ngày 02/12 có giai đoạn báo cáo trong thư mục làm việc lệch phiên vì `train_pes.py` ghi `bao-cao-train.txt` cạnh đường dẫn `--model`. Cặp đang theo dõi trong Git cùng xuất hiện ở `a836116` và khớp số PES, số vùng. `models/legacy-pair.json` khóa đúng hai SHA-256 của cặp này để đóng gói thử nghiệm. Các mốc 0,5 và 0,75 dùng hai lần train khác nhau nên mọi so sánh cần cùng tập giữ ngoài train.

| File đối chiếu | SHA-256 |
|---|---|
| Model mặc định trong Git | `a50a12c98e565653feb3c720d80e481227a9bd3041dfa05d8599328709660c3f` |
| Báo cáo mặc định trong Git | `5980ba0eb236e5bbbee04151dfb68fba071bc3a409a59a7e1e6272bfd33a0346` |
| Model Geneva trong ZIP ngày 02/12 | `df54a878645f83d84b88fdf3002d3fdf7663c53ba3812313b79bc84a249e450c` |
| Báo cáo Geneva trong ZIP ngày 02/12 | `907b544055d406ae5602571d0fdc4127cc0274eac669ca3ef2396a1e7efaae99` |

## Chuẩn bị dữ liệu

| Nguồn | Vai trò |
|---|---|
| `mau_theu`, `mau_theu_2`, `mau_theu_3` | Các thư mục mẫu xưởng. PES mang đường kim. PNG/JPG ghép tên hỗ trợ đối chiếu hình bóng. Chọn rõ thư mục cho từng lần train, ghi quyền sử dụng theo mẫu hoặc theo lô. |
| `mau_theu_geneva` | Nguồn thử nghiệm bổ sung. PES dùng suy nhãn, `.clipart.svg` dùng đối chiếu với hình cắt. Giữ nguồn và giấy phép trong manifest. [Nguồn mẫu Geneva](../mau_theu_geneva/NGUON.md) |
| `EMB` | Script kiểm kê và liệt kê EMB chưa thấy PES cùng tên. Dùng bản thiết kế có quyền truy cập để người số hóa kiểm tra loại mũi thật và gán nhãn chuẩn. Khi cần PES, tạo bản xuất qua phần mềm có quyền sử dụng rồi ghi lại nguồn gốc. |
| Tập nghiệm thu | Artwork gốc, thuộc tính mũi được người số hóa xác nhận, khổ, vải, vải mẫu và ảnh thêu thật. Giữ các nhóm này ngoài mọi dữ liệu đầu vào train của model thương mại. |

Ghi cho mỗi nguồn ID mẫu, đường dẫn tương đối, SHA-256, ID họ thiết kế, nguồn gốc, người duyệt và phạm vi quyền gồm train, phát hành model, phân phối artwork và ảnh quảng bá nếu áp dụng. Nếu có các biến thể cùng logo hoặc cùng thiết kế vuốt lại, cho chung nhóm. Script có khử trùng theo SHA-256 và gom nhóm hình tương tự. Đối chiếu thủ công các nhóm biên để tránh bản gần trùng rơi vào hai tập. [Chia tập theo nhóm trong scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupShuffleSplit.html)

Theo nguồn Geneva, các file họ cấp dùng CC BY-SA 4.0, cho phép mục đích thương mại theo điều kiện giấy phép, gồm ghi công và ShareAlike khi điều khoản đó áp dụng. Xác nhận phạm vi quyền của từng lớp dữ liệu và của model phân phối với người phụ trách trước khi đưa vào Store. Các mẫu xưởng cũng cần quyền phù hợp, nhất là artwork hoặc thương hiệu do khách gửi. Dữ liệu có quyền chưa rõ dùng trong đánh giá nội bộ nếu phạm vi cho phép. Chọn nguồn đã duyệt để train bản bán. [Công bố bản quyền Geneva](https://edutechwiki.unige.ch/fr/Emoji_embroidery_project_copyrights) · [Điều khoản CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/legalcode.en)

## Train và nghiệm thu với manifest Phase 5

Lưu `manifest.json` cạnh thư mục dữ liệu đã được phép sử dụng. Dùng `schema_version: 1`, `purpose` là `internal` hoặc `commercial`, và danh sách `samples`. Mỗi mẫu khai báo các trường sau.

| Trường | Nội dung |
|---|---|
| `id`, `family`, `split` | ID riêng của mẫu, ID chung của họ thiết kế, và một trong `train`, `dev`, `acceptance`. Gộp các phiên bản của cùng logo, kể cả đổi khổ hay thay người số hóa. |
| `baseline` | `true` cho phần tập train dùng để huấn luyện lại baseline. Ứng viên fit trên toàn bộ train. `--new-data-weight` dùng cho vùng train ngoài baseline. |
| `provenance` | `{"kind":"heuristic"}` cho nhãn do trainer suy từ PES. Với nhãn người số hóa, dùng `kind: human` và khai báo `reviewed_by`, `reference`. Dùng `kind: synthetic` cho fixture tự tạo để kiểm thử nội bộ. |
| `assets` | Nhãn suy dùng `pes`. Nhãn người số hóa và fixture dùng `artwork` (PNG/SVG), `features` (`vung.json` v1), `labels` (`nhan.csv`). Giữ bản có số vùng để đối chiếu khi duyệt `nhan.csv`, gồm `SKIP` cho vùng bỏ qua. |

Mỗi asset phải có `path` tương đối với manifest, `sha256`, `source`, `license`, `rights_reviewed_by`, `rights_reference` và `permissions`. Dùng `internal:train` hoặc `internal:evaluate` đúng với tập của lần chạy nội bộ. Lần chạy thương mại cần `commercial:train` và `commercial:release-model` cho asset train, `commercial:evaluate` cho asset dev và nghiệm thu. Khai báo `acceptance_criteria` bằng mã hồ sơ tiêu chí đã chốt trước khi xem kết quả nghiệm thu. Chỉ dùng nhãn người số hóa ở tập nghiệm thu thương mại.

Pipeline từ chối cùng họ thiết kế hoặc bản sao thiết kế cùng SHA ở nhiều tập. Với PES, nó cũng đối chiếu hình học bằng bộ phát hiện mẫu tương tự hiện có. Người duyệt vẫn cần rà các biến thể gần trùng, nhất là giữa PES và artwork đã gán nhãn. Chỉ dùng tài sản có quyền cho đúng mục đích. SHA xác nhận byte và hồ sơ người duyệt phải xác nhận quyền cùng nguồn gốc nhãn.

```sh
TRAIN_RUN=$(mktemp -d)
.venv/bin/python -B train_model.py train --manifest corpus/manifest.json \
  --out "$TRAIN_RUN/selected" --new-data-weight 0.5
# Chọn lần train từ kết quả dev trước khi dùng bộ nghiệm thu.
.venv/bin/python -B train_model.py evaluate --manifest corpus/manifest.json \
  --run "$TRAIN_RUN/selected" --out "$TRAIN_RUN/acceptance.json"
```

Trên Windows, dùng `& .\.venv\Scripts\python.exe -B train_model.py` với cùng đối số và đường dẫn thư mục mới. Lệnh `train` đọc asset train và dev. Sau khi chọn, `evaluate` kiểm tra checksum và sự tách nhóm, rồi dùng đúng hai model đã lưu để chấm cùng các vùng nghiệm thu. Lệnh từ chối sửa `acceptance.json` có sẵn hoặc dùng manifest đã đổi. Cất manifest gốc, dữ liệu đã duyệt và môi trường có phiên bản đúng theo `run.json` để tái chạy.

Mỗi lần train có `baseline.json.gz`, `loai-mui.json.gz`, `bao-cao-train.txt` và `run.json`. Hồ sơ ghi SHA của manifest, nguồn chương trình, phiên bản Python và thư viện, cấu hình forest và SHA của các đầu ra. Báo cáo dev và `acceptance.json` ghi số nhóm và vùng, số mẫu hỗ trợ, precision, recall, F1 từng lớp, macro F1, ma trận nhầm lẫn và tỷ lệ khác nhãn. Chỉ số được ghi riêng theo nhãn người số hóa, nhãn suy hoặc fixture khi có. Ghi tỷ lệ vùng người vận hành thực sự sửa, thời gian sửa, kiểm tra trong Wilcom và PE-DESIGN, và ảnh thêu thử ở hồ sơ nghiệm thu nghiệp vụ.

Để chạy kiểm thử tái lập từ checkout sạch với chỉ dữ liệu tự tạo, chạy `.venv/bin/python -B -m unittest tests.test_model_pipeline`.

## Chạy thử theo thư mục trên Mac hoặc Windows

Chạy từ thư mục gốc dự án, với Python 3.13. Nếu `.venv` đã dùng được thì bắt đầu ở bước train. Lần cài thư viện cần kết nối đến nguồn package đã chọn hoặc wheel tải sẵn. Huấn luyện và xem trước dùng file local sau khi cài thư viện. [Python venv](https://docs.python.org/3.13/library/venv.html)

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

TRAIN_RUN=$(mktemp -d "$PWD/models/run.XXXXXX")
.venv/bin/python -B train_pes.py \
  --data mau_theu \
  --model "$TRAIN_RUN/loai-mui.json.gz"
.venv/bin/python -m pip freeze > "$TRAIN_RUN/requirements.freeze.txt"
```

```powershell
py -3.13 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt

$trainRun = Join-Path 'models' ('run-' + [Guid]::NewGuid().ToString('N'))
& $python -B train_pes.py --data .\mau_theu --model (Join-Path $trainRun 'loai-mui.json.gz')
if ($LASTEXITCODE -ne 0) { throw 'Train failed. Check the output above.' }
& $python -m pip freeze | Set-Content -Encoding utf8 (Join-Path $trainRun 'requirements.freeze.txt')
```

Thêm `--data` một lần cho mỗi thư mục thử nghiệm được phép sử dụng. Chạy mặc định không có `--data` sẽ lấy các thư mục xưởng hiện có và tự thêm Geneva nếu thư mục tồn tại. Giữ mỗi lần train thử trong một thư mục mới vì script ghi `bao-cao-train.txt` cố định cạnh model. Dùng luồng `train_model.py` có manifest để chuẩn bị bản thương mại.

### Đối chiếu một nguồn mới

Ví dụ tái hiện thử nghiệm nguồn Geneva với baseline được train từ ba thư mục xưởng. Thay `$BASELINE` bằng đường dẫn của model cũ có manifest khớp đúng ba nguồn. Chỉ dùng ví dụ này trong phạm vi sử dụng dữ liệu đã xác nhận.

```sh
COMPARE_RUN=$(mktemp -d "$PWD/models/compare.XXXXXX")
BASELINE=models/loai-mui-xuong.json.gz
.venv/bin/python -B train_pes.py \
  --data mau_theu --data mau_theu_2 --data mau_theu_3 --data mau_theu_geneva \
  --baseline-model "$BASELINE" \
  --baseline-data mau_theu --baseline-data mau_theu_2 --baseline-data mau_theu_3 \
  --new-data-weight 0.5 \
  --model "$COMPARE_RUN/loai-mui.json.gz"
```

`--new-data-weight 0.5` cho mỗi vùng nguồn mới một nửa trọng số của vùng baseline. Báo cáo đối chiếu model cũ và model mới trên cùng nhóm giữ lại. Chọn trọng số qua nhiều lần thử trên tập phát triển. Giữ tập nghiệm thu có nhãn chuẩn cố định và độc lập với cả hai model.

## Huấn luyện bổ sung cho một ảnh khi thiếu corpus cũ

`adapt-sample` huấn luyện bộ phân loại vùng riêng trên nhãn đã rà cho một ảnh. Model ứng viên chứa nguyên cây và thông tin nguồn của model nền. Bộ chạy dùng phần học thêm khi hash ảnh, chiều rộng và diện tích tối thiểu khớp với lần huấn luyện, cùng chế độ tự động cho nền, số màu, loại mũi và hướng mũi. Với đầu vào khác, bộ chạy dùng cây của model nền.

Chuẩn bị CSV có hai cột `vung,mui`. Đánh số các vùng do `stitch_engine.artwork_regions` trả về theo thứ tự từ 1, dùng cùng ảnh và khổ với lệnh huấn luyện. Gán `RUN`, `SATIN`, `TATAMI`, hoặc `SKIP` cho vùng bỏ qua. Lệnh lưu cả nhãn, đặc trưng sáu chiều và báo cáo cạnh model để tái hiện.

```powershell
& $python -B train_model.py adapt-sample --artwork $image --labels $labels `
  --baseline .\models\loai-mui.json.gz --width-mm 70 --out .\dist\model-mau-thu
& $python -B ve_theu.py $image --app pe-design --width-mm 70 `
  --model .\dist\model-mau-thu\loai-mui.json.gz --export-pes .\dist\mau-thu.pes
```

Ngày 05/12, ứng viên mẫu nhân vật xanh dùng 17 vùng gán nhãn. Hai mảng bóng xanh đậm lớn được gán Tatami. Cây nền vẫn mang thông tin từ 407 PES và 3.625 vùng đã học. Báo cáo của ứng viên đo độ khớp trên chính mẫu huấn luyện. Để cập nhật model dùng chung, cần đưa mẫu mới và toàn bộ nguồn cũ vào corpus có manifest, rồi đánh giá trên các họ thiết kế được giữ riêng.

Tách nền và làm mượt tiếp giáp màu thuộc bước phân tích ảnh và lập kế hoạch. Khoảng chồng mép và mũi lót Tatami thuộc luồng tạo PES. Các thay đổi này áp dụng cả với model mặc định. [Hướng dẫn xuất PES](../HUONG_DAN_WINDOWS.md#xuất-file-thêu-pes)

### Đối chiếu bộ 38 mẫu dê ở chiều cao 65 mm

- Tách từng mẫu và phụ kiện đi kèm theo thành phần liên thông. Giữ PNG nền trong suốt để đối chiếu hình bóng, lỗ hở thật và nét gốc.
- Đánh dấu mắt, mũi và miệng trước khi đặt lớp Satin. Giữ nhãn vùng và kế hoạch ngay cạnh PES để tra lại loại mũi, thứ tự màu và các chỗ bù mép.
- Đánh giá bộ phân loại bổ sung bằng cách giữ ngoài lần huấn luyện từng tấm nguồn và toàn bộ mẫu cắt từ tấm đó. Bộ phân loại này là ứng viên riêng cho bộ dê. Model mặc định và các cây đã học trước đó được giữ nguyên.
- Đọc lại từng PES để kiểm tra kích thước, lót Tatami và đường kim. Kiểm tra khe hở trên hình bóng với vệt chỉ mô phỏng 0,47 mm, cách viền từ 0,40 mm, lõi hở tối thiểu 0,28 mm và diện tích từ 0,10 mm². Kiểm tra mặt vải bằng mẫu thêu thử trước khi chọn bù co sản xuất.

## Kiểm thử model vừa xuất

```sh
.venv/bin/python -B ve_theu.py vi_du.png --app wilcom --width-mm 80 \
  --model "$TRAIN_RUN/loai-mui.json.gz" --plan > "$TRAIN_RUN/wilcom.json"
.venv/bin/python -B ve_theu.py winforms/tests/MauTheu.Tests/fixtures/vi_du.svg \
  --app pe-design --width-mm 80 --model "$TRAIN_RUN/loai-mui.json.gz" --plan \
  > "$TRAIN_RUN/pe-design.json"
```

Windows PowerShell dùng `& $python -B ve_theu.py` với cùng tham số và `Get-FileHash -Algorithm SHA256` để ghi hash. `--plan` chỉ in kế hoạch. Kết quả JSON cần có vùng, hình hợp lệ và đúng khổ. Thử thêm `C05.PNG` ở cả hai đích để phát hiện hồi quy giản lược ảnh. Xem thêm [kiểm thử tích hợp và debug](../HUONG_DAN_RUN_BUILD_DEBUG.md).

## Đọc báo cáo và chọn model phát hành

1. **Rà dữ liệu.** Xem PES đọc được, file trùng, số nhóm, số vùng và số vùng từng lớp. IoU so hình bóng của mẫu đối chiếu chỉ đánh giá mức khớp hình bóng. Kiểm tra riêng PNG/SVG thật, chữ có lỗ, vùng Satin mảnh, viền Run và mảng Tatami lớn.
2. **So sánh trên cùng tập.** Macro F1 cho các lớp trọng số ngang nhau, vì vậy xem thêm precision, recall và số mẫu từng lớp. F1 trong report hiện đối chiếu nhãn suy. Script fit model cuối với toàn bộ dữ liệu được truyền vào sau khi đánh giá nội bộ, nên nghiệm thu bằng bộ ảnh, file và nhãn do người duyệt giữ riêng từ đầu. [F1 trong scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.f1_score.html)
3. **Kiểm tra nghiệp vụ.** Chạy model cũ và mới trên cùng artwork. Ghi tỉ lệ vùng phải sửa, loại lỗi theo lớp, sai hướng, mất lỗ, thời gian sửa và kết quả thêu thử. Chốt ngưỡng dựa trên baseline ở Phase 5. Duyệt model theo kết quả này và các ca nghiệm thu của cả hai đích.
4. **Xác nhận cùng lần chạy.** Lưu manifest nguồn đã duyệt, lệnh train, Python/thư viện, mã nguồn hoặc hash, checksum model và report. Đối chiếu `source.pes_files`, `source.regions` trong model với báo cáo. Khi model đạt mới đưa model và report cùng cặp vào thư mục staging nội bộ để đóng gói. Giữ model đã duyệt trước đó để đối chiếu và làm bản sửa nếu cần.

### Xác minh model khi đóng gói

Lệnh `winforms/package.py` mặc định dùng cặp đã khóa trong Git và kiểm tra cả checksum lẫn số PES và vùng. Với checkout Windows cũ có CRLF, script đổi xuống dòng về LF trong bản báo cáo mặc định đưa vào gói để khớp byte đã khóa. Gói thử nghiệm với ứng viên dùng thêm `--model-run "$TRAIN_RUN/selected"`. Script xác minh model, baseline, report và ID lần train trước khi chọn model ứng viên cho runtime. ZIP chứa `runner/models/model-package.json` với trạng thái `experimental` cùng SHA-256 các file đã đưa vào gói. Dùng thông tin này để đối chiếu byte sau khi giải nén.

Khi chủ sản phẩm đã duyệt ứng viên, dùng `--commercial --model-run "$TRAIN_RUN/selected" --acceptance "$TRAIN_RUN/acceptance.json" --release-approval approval.json` cùng các [tham số đóng gói Windows](../HUONG_DAN_RUN_BUILD_DEBUG.md#publish-windows-từ-macos). Hồ sơ `approval.json` chứa:

```json
{
  "schema_version": 1,
  "decision": "approved",
  "approved_by": "Tên hoặc ID người có quyền duyệt",
  "run_sha256": "SHA-256 của run.json",
  "acceptance_sha256": "SHA-256 của acceptance.json",
  "evidence": {
    "rights": "Hồ sơ duyệt quyền dữ liệu và phân phối model",
    "quality": "Tiêu chí đặt trước và biên bản đối chiếu baseline, ứng viên, thời gian sửa",
    "windows": "Kết quả dùng build thử trên cả hai phần mềm đích",
    "swatches": "Biên bản và ảnh các mẫu thêu thử"
  }
}
```

Điền SHA thực bằng `shasum -a 256` hoặc `Get-FileHash -Algorithm SHA256`. Script xác minh file đúng lần train đã duyệt, các chỉ số khớp với ma trận nhầm lẫn của từng model và có đủ tham chiếu bằng chứng. Người duyệt xác thực nội dung bằng chứng và quyết định model theo tiêu chí đã chốt. Gói thương mại mang trạng thái `commercial-approved` cùng các SHA hồ sơ và bỏ bộ artwork thử nghiệm.

## Kế hoạch lần train tiếp theo

| Bước | Việc cần làm | Điều kiện hoàn tất |
|---|---|---|
| 1. Giữ cặp tham chiếu | Dùng đúng model và report mặc định đã khóa trong `models/legacy-pair.json` trong khi chuẩn bị baseline có manifest. | Hai file khớp SHA-256 trước khi đóng gói thử nghiệm. |
| 2. Chốt dữ liệu và nhãn | Ghi danh sách file và hash của từng nguồn đã duyệt. Gom các bản khác khổ hoặc gần trùng theo họ thiết kế. Người số hóa kiểm tra nhãn từ EMB có quyền sử dụng, ưu tiên vùng Run ít mẫu, vùng Satin dễ nhầm và mảng Tatami có lỗ. Tách các nhóm train, phát triển và nghiệm thu theo thư mục trước khi chạy. | Có manifest, danh sách nhóm cho từng tập và người xác nhận. Chỉ truyền các thư mục train vào `--data` vì script quét cả thư mục con. Giữ tập nghiệm thu riêng cho bước 4, sau khi chọn trọng số. |
| 3. Train baseline và ứng viên | Đánh dấu nguồn baseline trong tập train đã duyệt và thử trọng số trên dev bằng `train_model.py train`. Ghi lệnh đã chạy và giữ `run.json` cùng các file output. | Có thể xác định đúng đầu vào và tái chạy. Chọn ứng viên trước khi chấm trên nghiệm thu. |
| 4. Nghiệm thu và chọn model | Chốt ngưỡng với người số hóa trước khi dùng tập nghiệm thu. So sánh baseline và ứng viên trên cùng bộ, ghi riêng mẫu xưởng và nguồn mới. Đo macro F1, precision và recall từng mũi theo nhãn xác nhận, tỷ lệ vùng phải sửa và thời gian sửa. Kiểm thử PNG/SVG trên cả Wilcom và PE-DESIGN, rồi thêu mẫu thật với thông số vải và khổ đã ghi. | Có kết quả theo từng nguồn và người duyệt. Giữ baseline nếu ứng viên chưa đạt ngưỡng đã chốt. |
| 5. Đưa vào gói Windows | Giữ cặp cũ để có thể quay lại. Truyền thư mục phiên train đã duyệt và hồ sơ nghiệm thu vào `winforms/package.py --commercial`. | Model và báo cáo trong gói khớp hồ sơ. Chạy thử gói trên Windows với cả hai đích. |

Repo hiện có cặp thử nghiệm theo nhãn suy. Bộ dữ liệu có quyền phát hành, nhãn người số hóa, phép đo thời gian sửa, nghiệm thu Windows và kết quả thêu thật của ứng viên thương mại đang chờ. Kiểm thử tổng hợp xác nhận pipeline và quy tắc đóng gói.
