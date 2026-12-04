# Checklist nghiệm thu Phase 1

**Trạng thái** · Mã nguồn, test tự động trên Mac và gói Windows x64 đã sẵn sàng. Phase 1 còn bước nghiệm thu giao diện WinForms trên máy Windows. Phạm vi là chọn ảnh PNG/SVG, gọi model local và xem trước từng vùng với hai lựa chọn phần mềm.

## Đã xong

- [x] WinForms có ô chọn ảnh, phần mềm, kích thước, vải, loại mũi và góc. Có bảng so sánh mũi model dự đoán với mũi dùng trong kế hoạch.
- [x] C# gọi được tiến trình Python local, đọc hợp đồng JSON và hiển thị lỗi khi kế hoạch hoặc ảnh không hợp lệ. Phase 1 gọi Python ở chế độ `--plan`.
- [x] Kiểm tra tích hợp đầy đủ bốn tổ hợp PNG/SVG × Wilcom/PE-DESIGN. Mỗi tổ hợp chạy cả Auto và ghi đè Tatami ở 35°. SVG thử có lỗ để kiểm tra cách lập biên dạng của hai nhánh.
- [x] Test ảnh hỏng có tên tiếng Việt, lỗi hợp đồng JSON và dừng tiến trình khi Python đã bắt đầu chạy.
- [x] Sửa lỗi góc rất sát 180° bị làm tròn thành 180° phía C#. Thêm kiểm tra dữ liệu vùng rỗng và thông báo lỗi hợp đồng trong Form. Mũi tên hướng ưu tiên vị trí nằm trên mảng phủ khi vùng có lỗ.
- [x] Bộ test tự động kiểm tra ảnh PNG nhiều vùng trong cả hai chế độ. `nhieu-chi-tiet.png` là mẫu tổng hợp có một vành xanh và 180 chấm tách rời. Có thể chạy lại cùng test với `C05.PNG`, mẫu từng báo hơn 150 vùng. Cả hai chế độ đều phải trả kế hoạch và thông tin đã giản lược các chi tiết nhỏ.
- [x] Bản xem trước gom màu gần trong CIELAB. Với PNG, bộ phân tích làm phẳng các sắc độ tương thích khi phát hiện nhiều mảnh nhỏ xen kẽ trong cùng mảng. Bộ test kiểm tra nét mặt, điểm nhấn nhỏ, lỗ và khe giữa hai mảng cùng màu.
- [x] Gói WinForms Release `win-x64` self-contained có model, runtime, checklist và các ảnh cho W01–W02, W09–W10.

## Pending trên Windows x64

Tải và giải nén gói WinForms mới. Chạy `MauTheu.exe` và thực hiện các mục theo thứ tự. Có thể tắt mạng trong lượt đầu để kiểm tra bản chạy offline.

| Đạt | Ca thử | Thao tác | Kết quả mong đợi |
|---|---|---|---|
| [ ] | W01 · Gói offline | Mở app khi chưa mở Wilcom hoặc PE-DESIGN. Chọn `vi_du.png`, **Wilcom e2**, 80 mm và **Tự động theo từng vùng**. | Form mở, phân tích xong và hiện 3 vùng, màu và chiều rộng 80 mm. |
| [ ] | W02 · SVG có lỗ | Chọn `vi_du.svg`, phân tích với Wilcom rồi PE-DESIGN. | Cả hai lần hiển thị 3 vùng nguồn. Lỗ ở mảng xanh vẫn trống. Số đối tượng dự kiến của PE-DESIGN có thể lớn hơn do mảng rỗng được chia thành các hình kín. |
| [ ] | W03 · Ghi đè loại và góc | Với `vi_du.svg`, chọn **Tatami / Fill**, đặt hướng 35° rồi phân tích lại. Thử lần nữa ở 90°. | Cột **Mũi xem trước** hiện Tatami / Fill. Hướng mũi tên đổi ở mảng có đủ chỗ. Cột **AI gợi ý** vẫn phản ánh kết quả model. |
| [ ] | W04 · Satin, Run và vật liệu | Với cùng ảnh, thử **Satin** rồi **Mũi chạy**. Đổi loại vải giữa cotton và fleece. | Ô hướng bị tắt ở mũi chạy. Satin có thể chuyển Tatami khi mảng quá rộng hoặc có lỗ. Thông tin khoảng cách thử thay đổi theo vải. |
| [ ] | W05 · Phục hồi sau lỗi | Chép một file văn bản thành `anh-hong.png`, chọn file đó rồi phân tích. Sau đó chọn lại `vi_du.png`. | Form báo lỗi, nút phân tích dùng lại được và ảnh hợp lệ chạy thành công. |
| [ ] | W06 · Dừng và bố cục | Nếu ảnh phân tích đủ lâu, bấm **Dừng phân tích**. Thu nhỏ cửa sổ và thử ở DPI cao đang dùng. | Có thông báo dừng, các ô nhập dùng lại được. Nút, nội dung vải và bảng vùng vẫn đọc được. |
| [ ] | W07 · Ranh giới của chế độ xem trước | Mở sẵn một thiết kế thêu bất kỳ rồi phân tích lại trong WinForms. | Thiết kế đang mở giữ dữ liệu hiện có. App không tạo tệp EMB/PES/DST hoặc điều khiển cửa sổ phần mềm thêu. |
| [ ] | W08 · Debug mã nguồn | Nếu dùng VS Code, chạy **Mẫu thêu: Debug WinForms (Windows)** với F5. Nếu dùng Visual Studio, chọn startup project và chuẩn bị runner Debug. | Breakpoint trong `MainForm.Analyze` chạy khi bấm **Phân tích ảnh**. Model được nạp từ runner Debug và có kết quả xem trước. |
| [ ] | W09 · PNG nhiều chi tiết | Chọn `nhieu-chi-tiet.png` trong gói, hoặc `C05.PNG` nếu có mẫu gốc. Dùng 80 mm và **Tự động theo từng vùng** với cả hai phần mềm. | Form hiện bản xem trước và thông báo đã giản lược màu hoặc chi tiết nhỏ. Với mẫu tổng hợp, lỗ lớn giữa vành xanh vẫn trống ở cả hai nhánh. |
| [ ] | W10 · Texture và gộp màu | Phân tích `mau-phang.png` và `mau-co-texture.png` ở 80 mm, chọn **Tự động theo từng vùng** và thử cả hai đích. Thử thêm `mau-gan-mau.png` và `mau-nhieu-mau.png`. | Hai mẫu nhân vật có 4 màu, 6 vùng, hai mắt và hai má tách rời, điểm nhấn vàng và lỗ trống. Wilcom có 6 đối tượng, PE-DESIGN có 9. Mẫu gần màu có 2 màu, 3 vùng, khe giữa hai mảng màu kem giữ nguyên. Mẫu nhiều màu giữ 8 màu và điểm đậm nhỏ. |

W01–W07 và W09–W10 là nghiệm thu bản chạy. W08 là nghiệm thu quy trình cho người phát triển. Ghi mã commit hoặc SHA-256 gói, SHA-256 model (`runner/models/loai-mui.json.gz`), bản Windows x64, DPI và **PASS/FAIL/PENDING** theo từng ca. Lưu ảnh màn hình nếu có lỗi. Chốt Phase 1 sau khi bản chạy đạt các ca nghiệm thu. Nếu máy phân tích xong trước khi kịp bấm Dừng, ghi kết quả của ca này là chưa thử và dùng một ảnh lớn hơn. Xem [mẫu ghi kết quả](REVIEWER.md#mẫu-ghi-kết-quả).

## So sánh bộ phân tích trước và sau

Chạy `ve_theu.py --plan` trên macOS với cùng model, khổ 80 mm và loại mũi Auto. Bản trước là `2bce62c`. Mỗi ô ghi **màu RGB khác nhau / vùng nguồn / đối tượng dự kiến**. Các mẫu `mau-*.png` là ảnh tổng hợp có trong gói.

| Mẫu | Wilcom trước → sau | PE-DESIGN trước → sau |
|---|---:|---:|
| `mau-co-texture.png` | 8 / 150 / 1.651 → **4 / 6 / 6** | 8 / 150 / 1.652 → **4 / 6 / 9** |
| `mau-phang.png` | 4 / 6 / 6 → 4 / 6 / 6 | 4 / 6 / 9 → 4 / 6 / 9 |
| `mau-gan-mau.png` | 2 / 3 / 3 → 2 / 3 / 3 | 2 / 3 / 3 → 2 / 3 / 3 |
| `mau-nhieu-mau.png` | 7 / 8 / 8 → 8 / 8 / 8 | 7 / 8 / 9 → 8 / 8 / 9 |
| `vi_du.png` | 3 / 3 / 3 → 3 / 3 / 3 | 3 / 3 / 3 → 3 / 3 / 3 |
| `vi_du.svg` | 3 / 3 / 3 → 3 / 3 / 3 | 3 / 3 / 4 → 3 / 3 / 4 |
| `nhieu-chi-tiet.png` | 2 / 150 / 150 → 2 / 150 / 150 | 2 / 150 / 151 → 2 / 150 / 151 |
| `C05.PNG` của bộ mẫu local | 12 / 150 / 891 → 12 / 150 / 891 | 12 / 150 / 998 → 12 / 150 / 998 |

Màu thứ tám trong `mau-nhieu-mau.png` giữ được điểm nhấn đậm nhỏ. Khi ảnh vẫn vượt 150 vùng sau bước gộp, app dùng đường dự phòng đã có để trả bản xem trước kèm cảnh báo giản lược. Kết quả với `gau2.png` cần chạy lại trên ảnh gốc. Các số liệu trong bảng là kết quả hình học của bản xem trước trên macOS. Các ca trên giao diện Windows vẫn chờ xác nhận.

## Chạy lại bộ test tự động

Trên macOS, chạy từ thư mục gốc sau khi cài requirements.

```sh
MAUTHEU_PHASE1_RUNNER="$PWD" MAUTHEU_PHASE1_PYTHON="$PWD/.venv/bin/python" \
  dotnet test winforms/tests/MauTheu.Tests/MauTheu.Tests.csproj -c Debug
```

Trên Windows, nếu có mã nguồn và .NET SDK, giải nén gói vào `dist\WinForms-extracted` rồi chạy PowerShell từ thư mục gốc.

```powershell
$env:MAUTHEU_PHASE1_RUNNER = (Resolve-Path ".\dist\WinForms-extracted\runner").Path
dotnet test .\winforms\tests\MauTheu.Tests\MauTheu.Tests.csproj -c Debug
```

Khi chưa đặt `MAUTHEU_PHASE1_RUNNER`, xUnit bỏ qua các ca tích hợp Python và chạy nhóm unit test. Xem [hướng dẫn run, build và debug](HUONG_DAN_RUN_BUILD_DEBUG.md) để chuẩn bị runner và công cụ trên từng máy.

Nếu có bản gốc `C05.PNG`, thêm `-p:Phase1DetailedArtwork="<đường dẫn tuyệt đối đến C05.PNG>"` vào lệnh `dotnet test` để chạy lại hai ca ảnh nhiều chi tiết với mẫu đó.

## Các phase tiếp theo

Phase 0 thử tính khả thi của gói Store và có thể chạy song song với nghiệm thu Phase 1. Phase 2 nâng cấp giao diện và localization EN/VI. Phase 3 tích hợp vẽ, sau đó chốt preset và model trước khi làm bộ cài thương mại, beta và nộp Microsoft Store. Xem [tiêu chí giao diện Phase 2](THIET_KE_GIAO_DIEN_WINFORMS.md#checklist-nghiệm-thu-giao-diện-phase-2) và [lộ trình thương mại](KE_HOACH_WINFORMS.md#lộ-trình-và-tiêu-chí-nghiệm-thu).
