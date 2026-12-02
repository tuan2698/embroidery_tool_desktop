# Huấn luyện và kiểm tra AI local

`train_pes.py` huấn luyện Random Forest bằng CPU. Mỗi dòng dữ liệu là đặc trưng hình học và nhãn loại mũi suy từ tọa độ kim PES. Kết quả là `loai-mui.json.gz` và `bao-cao-train.txt` cùng thư mục. Khi sử dụng, `ve_theu.py` đọc model gọn để gợi ý `RUN`, `SATIN` hoặc `TATAMI` cho từng vùng PNG/SVG. Runtime Windows đã đóng gói chỉ suy luận và xử lý ảnh. Python trên Mac hoặc Windows dùng để train. [RandomForestClassifier](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestClassifier.html)

## Nhật ký các lần đã train

Các phiên dưới đây chạy trên máy Mac local. Nhật ký lệnh ngày 02/12/2026 ghi thư mục dự án lúc đó là `/Users/thanhtuan/Documents/mau-theu-m3` và dùng `.venv/bin/python`. Repo hiện ở `/Users/thanhtuan/Documents/embroidery_tool`. Giờ trong bảng là giờ Việt Nam. Các đường dẫn trong `/private/tmp` là nơi ghi kết quả lúc chạy.

| Mốc | Dữ liệu và kết quả | Nơi lưu và cách đối chiếu |
|---|---|---|
| 30/11–01/12/2026 | Mẫu xưởng ban đầu, **94 PES / 1.011 vùng**. | Cặp model và báo cáo trong `dist/Mau-Theu-Windows-x64.zip` và `dist/Mau-Theu-Windows-x64-Ve-Truc-Tiep.zip` có cùng SHA-256. Hai mốc là ngày tạo ZIP. |
| 02/12, 09:40 | Baseline xưởng từ `mau_theu`, `mau_theu_2`, `mau_theu_3`. Tìm thấy 445 PES, bỏ 122 bản trùng byte, dùng **323 PES / 3.020 vùng**. | Kết quả gốc ở `/private/tmp/mau-theu-training.8EH6XUHh/candidate/`. Model hiện lưu ở `models/loai-mui-xuong.json.gz`. |
| 02/12, 10:53–10:57 | Thêm 84 PES từ `mau_theu_geneva`, tổng cộng **407 PES / 3.625 vùng**. Đã thử trọng số 1,0 và 0,5 cho mỗi vùng nguồn mới so với vùng xưởng. Gói WinForms thử nghiệm dùng bản 0,5. | Kết quả thử ở `/private/tmp/mau-theu-geneva.inWE2Cfc/` trong `candidate/` và `weighted/`. Model 0,5 khớp từng byte với `models/loai-mui.json.gz` và model trong `dist/Mau-Theu-WinForms-x64.zip`. Báo cáo trong ZIP lấy từ `weighted/` và có thêm ghi công nguồn Geneva. |
| 02/12, 11:04 | Chạy lại hướng dẫn với `mau_theu`, **94 PES / 1.011 vùng**, rồi xuất kế hoạch PNG/SVG cho Wilcom và PE-DESIGN. | Kết quả kiểm thử hướng dẫn ở `/private/tmp/mau-theu-train-docs.rRkP4b/`. |

Đối chiếu chéo theo nhóm của bản 0,5 cho thấy macro F1 theo nhãn suy trên nguồn mới tăng từ **0,93505 lên 0,94122**, còn trên mẫu xưởng giảm từ **0,95802 xuống 0,95556**. Kết quả này làm căn cứ chọn thí nghiệm tiếp theo. Quyết định phát hành cần thêm tập nghiệm thu do người số hóa xác nhận.

### Vì sao model và báo cáo lệch phiên

Lúc tạo ZIP WinForms khoảng 10:57 ngày 02/12/2026, nhật ký build xác nhận model và báo cáo trong repo cùng khớp với cặp Geneva trong ZIP. Bản báo cáo đang nằm ở `models/bao-cao-train.txt` có mốc sửa **10:59:19** và SHA-256 khớp từng byte với báo cáo baseline xưởng tạo lúc 09:40. Model mặc định vẫn khớp với bản Geneva. Bằng chứng xác nhận báo cáo đã quay về nội dung phiên xưởng sau lần đóng gói. Nhật ký hiện có chưa cho biết lệnh hoặc thao tác đã ghi lại file.

`train_pes.py` luôn ghi báo cáo bằng tên cố định `bao-cao-train.txt` cạnh đường dẫn `--model`. Hai phiên dùng cùng thư mục có thể ghi đè báo cáo của nhau dù đặt hai tên model khác nhau. Dùng một thư mục riêng cho mỗi phiên train và kiểm tra cặp file trước khi đưa vào `models/`. Script đóng gói hiện đọc trực tiếp hai file này từ repo.

| File đối chiếu | SHA-256 |
|---|---|
| Model Geneva trong repo và ZIP | `df54a878645f83d84b88fdf3002d3fdf7663c53ba3812313b79bc84a249e450c` |
| Báo cáo Geneva trong ZIP, có ghi công | `907b544055d406ae5602571d0fdc4127cc0274eac669ca3ef2396a1e7efaae99` |
| Báo cáo xưởng gốc và báo cáo hiện tại trong repo | `92e46d6a66eadd7cc949e50be7128c89ecd07fe4e672ec5894fe69fabe14d768` |

## Chuẩn bị dữ liệu

| Nguồn | Vai trò |
|---|---|
| `mau_theu`, `mau_theu_2`, `mau_theu_3` | Các thư mục mẫu xưởng. PES mang đường kim. PNG/JPG ghép tên hỗ trợ đối chiếu hình bóng. Chọn rõ thư mục cho từng lần train, ghi quyền sử dụng theo mẫu hoặc theo lô. |
| `mau_theu_geneva` | Nguồn thử nghiệm bổ sung. PES dùng suy nhãn, `.clipart.svg` dùng đối chiếu với hình cắt. Giữ nguồn và giấy phép trong manifest. [Nguồn mẫu Geneva](../mau_theu_geneva/NGUON.md) |
| `EMB` | Script kiểm kê và liệt kê EMB chưa thấy PES cùng tên. Dùng bản thiết kế có quyền truy cập để người số hóa kiểm tra loại mũi thật và gán nhãn chuẩn. Khi cần PES, tạo bản xuất qua phần mềm có quyền sử dụng rồi ghi lại nguồn gốc. |
| Tập nghiệm thu | Artwork gốc, thuộc tính mũi được người số hóa xác nhận, khổ, vải, vải mẫu và ảnh thêu thật. Giữ các nhóm này ngoài mọi dữ liệu đầu vào train của model thương mại. |

Ghi cho mỗi nguồn ID mẫu, đường dẫn tương đối, SHA-256, ID họ thiết kế, nguồn gốc, người duyệt và phạm vi quyền gồm train, phát hành model, phân phối artwork và ảnh quảng bá nếu áp dụng. Nếu có các biến thể cùng logo hoặc cùng thiết kế vuốt lại, cho chung nhóm. Script có khử trùng theo SHA-256 và gom nhóm hình tương tự. Đối chiếu thủ công các nhóm biên để tránh bản gần trùng rơi vào hai tập. [Chia tập theo nhóm trong scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupShuffleSplit.html)

Theo nguồn Geneva, các file họ cấp dùng CC BY-SA 4.0, cho phép mục đích thương mại theo điều kiện giấy phép, gồm ghi công và ShareAlike khi điều khoản đó áp dụng. Xác nhận phạm vi quyền của từng lớp dữ liệu và của model phân phối với người phụ trách trước khi đưa vào Store. Các mẫu xưởng cũng cần quyền phù hợp, nhất là artwork hoặc thương hiệu do khách gửi. Dữ liệu có quyền chưa rõ dùng trong đánh giá nội bộ nếu phạm vi cho phép. Chọn nguồn đã duyệt để train bản bán. [Công bố bản quyền Geneva](https://edutechwiki.unige.ch/fr/Emoji_embroidery_project_copyrights) · [Điều khoản CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/legalcode.en)

## Chạy trên Mac hoặc Windows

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

Thêm `--data` một lần cho mỗi thư mục đã chọn. Chạy mặc định không có `--data` sẽ lấy các thư mục xưởng hiện có và tự thêm Geneva nếu thư mục tồn tại. Dùng danh sách tường minh cho bản thương mại để có thể kiểm tra đúng manifest. Giữ mỗi lần train trong một thư mục mới vì script ghi `bao-cao-train.txt` cố định cạnh model.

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

### Kiểm tra cặp file trước khi đóng gói

Chạy với thư mục của phiên đã chọn. Sau khi đưa cặp file vào `models/`, chạy lại với đối số `models` và đối chiếu cả hai SHA-256 với bản đã duyệt. Số PES và số vùng giúp phát hiện ghép nhầm phiên. Hai SHA-256 xác nhận đúng cặp đã duyệt khi các phiên tình cờ có cùng số mẫu.

```sh
.venv/bin/python -B - "$TRAIN_RUN" <<'PY'
import gzip
import json
import re
import sys
from hashlib import sha256
from pathlib import Path

run = Path(sys.argv[1])
model_bytes = (run / "loai-mui.json.gz").read_bytes()
report_bytes = (run / "bao-cao-train.txt").read_bytes()
source = json.loads(gzip.decompress(model_bytes))["source"]
report = report_bytes.decode("utf-8")
pes = re.search(r"(?m)^PES duy nhất đọc được:.*Có vùng để học: (\d+)\.", report)
regions = re.search(r"(?m)^Vùng được gán nhãn: (\d+)", report)
if not (pes and regions):
    raise SystemExit("Không đọc được số PES hoặc số vùng từ báo cáo train.")
if (int(pes[1]), int(regions[1])) != (source["pes_files"], source["regions"]):
    raise SystemExit("Model và báo cáo không khớp số PES hoặc số vùng.")
print(sha256(model_bytes).hexdigest(), "loai-mui.json.gz")
print(sha256(report_bytes).hexdigest(), "bao-cao-train.txt")
PY
```

Sau khi đóng gói, đối chiếu SHA-256 của `runner/models/loai-mui.json.gz` và `runner/models/bao-cao-train.txt` trong ZIP với cùng cặp đã duyệt. Xem [quy trình review](../REVIEWER.md).

## Kế hoạch lần train tiếp theo

| Bước | Việc cần làm | Điều kiện hoàn tất |
|---|---|---|
| 1. Khôi phục cặp tham chiếu | Lấy báo cáo Geneva đã xác minh từ `runner/models/bao-cao-train.txt` trong ZIP WinForms hiện có. Nếu vẫn dùng model 407 PES, đưa báo cáo đi kèm vào cùng đợt cập nhật. Giữ cặp xưởng 323 PES riêng làm baseline so sánh. | Cả model và báo cáo khớp bảng SHA-256 trước khi tạo gói Windows tiếp theo. |
| 2. Chốt dữ liệu và nhãn | Ghi danh sách file và hash của từng nguồn đã duyệt. Gom các bản khác khổ hoặc gần trùng theo họ thiết kế. Người số hóa kiểm tra nhãn từ EMB có quyền sử dụng, ưu tiên vùng Run ít mẫu, vùng Satin dễ nhầm và mảng Tatami có lỗ. Tách các nhóm train, phát triển và nghiệm thu theo thư mục trước khi chạy. | Có manifest, danh sách nhóm cho từng tập và người xác nhận. Chỉ truyền các thư mục train vào `--data` vì script quét cả thư mục con. Giữ tập nghiệm thu riêng cho bước 4, sau khi chọn trọng số. |
| 3. Train baseline và ứng viên | Train từ nguồn xưởng đã chốt. Nếu Geneva được duyệt cho mục đích tương ứng, thử thêm nguồn này với trọng số 0,5 và đối chiếu với 1,0 trên tập phát triển. Truyền từng `--data` và `--baseline-data` theo manifest. Mỗi lần chạy ghi vào thư mục mới dưới `models/`, kèm lệnh đầy đủ, phiên bản Python, `pip freeze`, mã commit hoặc hash mã nguồn, log, model và báo cáo. | Baseline và mỗi ứng viên có hồ sơ phiên riêng. Có thể xác định đúng đầu vào và tái chạy bằng lệnh đã lưu. |
| 4. Nghiệm thu và chọn model | Chốt ngưỡng với người số hóa trước khi dùng tập nghiệm thu. So sánh baseline và ứng viên trên cùng bộ, ghi riêng mẫu xưởng và nguồn mới. Đo macro F1, precision và recall từng mũi theo nhãn xác nhận, tỷ lệ vùng phải sửa và thời gian sửa. Kiểm thử PNG/SVG trên cả Wilcom và PE-DESIGN, rồi thêu mẫu thật với thông số vải và khổ đã ghi. | Có kết quả theo từng nguồn và người duyệt. Giữ baseline nếu ứng viên chưa đạt ngưỡng đã chốt. |
| 5. Đưa vào gói Windows | Lưu cặp đã duyệt và hai SHA-256 cùng hồ sơ. Cập nhật hai file trong `models/` cùng đợt, kiểm tra trước khi chạy `winforms/package.py` và kiểm tra lần nữa trong ZIP. Lưu phiên bản gói và cặp trước đó để có thể quay lại. | Model và báo cáo trong gói khớp đúng cặp đã duyệt. Chạy thử gói trên Windows với cả hai đích. |
