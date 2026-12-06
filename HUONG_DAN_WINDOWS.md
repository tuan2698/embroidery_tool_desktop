# Vẽ mẫu trong Wilcom e2 và PE-DESIGN 11

Giải nén gói **Mẫu thêu WinForms** trên Windows x64 và chạy `MauTheu.exe`. Gói có Python, model chung và ảnh thử `vi_du.png`, `vi_du.svg`.

## Xuất file thêu PES

1. Trong Mẫu thêu, chọn ảnh PNG hoặc SVG và chỉnh **Chiều rộng (mm)** nếu cần.
2. Bấm **Xuất file PES…**, chọn tên và thư mục lưu. Mẫu thêu dùng kế hoạch hiện tại hoặc tự phân tích ảnh bằng model local nếu cần.
3. Sau khi hiện **Đã lưu**, mở file `.pes` trong phần mềm thêu để kiểm tra mẫu. Có thể xuất file khi PE-DESIGN và Wilcom đang đóng.

Khi phân tích PNG, chế độ tự động bỏ nền đồng nhất và bóng nhạt thông với mép ảnh. Tiếp giáp giữa các mảng màu được làm mượt và chồng mép nhẹ để giảm hở. Mảng Tatami đủ rộng có lớp lót thưa trước mũi phủ. Khi xem đường kim PES, tua từ đầu vùng để thấy lớp lót và kiểm tra những chi tiết sáng nằm bên trong hình. [Thông số mũi lót](HUONG_DAN_VAI_VA_MUI.md#mũi-lót-trong-file-pes)

Để kiểm tra thứ tự thêu thân, mở **Stitch Simulator** và tua qua nhiều vị trí trong cùng màu phủ. Quan sát vùng đã phủ tiến đều qua thân và kiểm tra lệnh nhảy tại phần rời hoặc lỗ hở thật. Với mẫu đã số hóa lại, mắt, mũi và miệng được kiểm tra trên các lớp Satin sau phần phủ chính. [Kiểm tra thứ tự phủ thân](HUONG_DAN_VAI_VA_MUI.md#kiểm-tra-thứ-tự-phủ-thân)

## Vẽ vào thiết kế đang mở trong WinForms

1. Mở thiết kế cần thêm mẫu trong PE-DESIGN 11 **Layout & Editing** hoặc Wilcom e2.
2. Chọn ảnh PNG hoặc SVG trong Mẫu thêu, chỉnh **Chiều rộng (mm)** nếu cần rồi bấm **Vẽ vào bản thiết kế đang mở**.
3. Nếu hộp thoại **Chọn thiết kế cần vẽ** xuất hiện, chọn cửa sổ nhận mẫu rồi xác nhận. Khi Mẫu thêu hiện **Đã thêm mẫu**, kiểm tra khổ, màu, vị trí và thứ tự thêu trong phần mềm đích rồi lưu.

Mẫu thêu tự chọn phần mềm đích nếu chỉ phát hiện một trong hai phần mềm và bạn chưa tự chọn đích. Nếu cả hai đang mở, kiểm tra ô **Phần mềm đích**. Hộp thoại chọn thiết kế chỉ xuất hiện khi phần mềm đích có nhiều cửa sổ.

Nút **Vẽ vào bản thiết kế đang mở** tự phân tích ảnh khi cần, tạo mũi và màu từ kế hoạch rồi thêm mẫu vào thiết kế hiện tại. Bạn có thể bấm **Phân tích ảnh** trước để xem hình, màu và các vùng. Kết quả nhập là dữ liệu mũi thêu PES, được chỉnh sửa theo mũi. Mẫu thêu xử lý kích thước từ kế hoạch theo mm. Các bước hiệu chuẩn, gán màu, đo khung và phím F8/F9 chỉ dùng cho CLI bên dưới.

Khi kế hoạch có mũi Tatami, **Loại vải** quyết định khoảng cách hàng lúc tạo PES. Hộp trạng thái hiện giá trị đã dùng sau khi thêm mẫu thành công. Kiểm tra hướng và khoảng cách trên mũi đã nhập, rồi thêu thử với hướng dẫn lớp lót, lớp ổn định và bù co theo vải. [Nghiệm thu Phase 4](HUONG_DAN_VAI_VA_MUI.md#nghiệm-thu-phase-4-trên-wilcom-e2-và-pe-design-11)

**Đã kiểm tra trên PE-DESIGN 11** với mẫu 6 màu khoảng 80 × 96 mm và lượt thêm một mẫu vào thiết kế đã có nội dung. **Wilcom e2** đang chờ kiểm tra trên bản cài thực tế.

Trong PE-DESIGN 11, mẫu vừa thêm xuất hiện ngay trong thiết kế đã chọn. Cửa sổ đó vẫn mở để bạn kiểm tra và lưu.

### Khi nút Vẽ báo lỗi

| Thông báo hoặc dấu hiệu | Cách xử lý |
|---|---|
| Yêu cầu mở thiết kế | Kiểm tra **Phần mềm đích**, mở thiết kế cần nhận mẫu và đóng hộp thoại hoặc trình hướng dẫn khởi động của phần mềm thêu. |
| Mất tiêu điểm hoặc thao tác phím bị chặn | Để Mẫu thêu chuyển cửa sổ trong lúc thêm mẫu. Chạy Mẫu thêu và phần mềm đích ở cùng mức quyền Windows. |
| Bộ chạy thiếu hỗ trợ PES | Dùng bản WinForms đầy đủ có kèm `pyembroidery`. [Kiểm tra bộ chạy](HUONG_DAN_RUN_BUILD_DEBUG.md#kiểm-tra-khi-gặp-lỗi) |
| Có hình Tatami quá nhỏ để tạo mũi | Thử tăng chiều rộng mẫu hoặc đổi loại mũi. Bấm Vẽ lại sau khi kiểm tra bản xem trước. |
| Chưa xác nhận được kết quả nhập | Kiểm tra thiết kế đích để biết mẫu đã được thêm hay chưa trước khi bấm **Vẽ** lại. |

Trong lúc chuẩn bị mẫu, bấm **Dừng vẽ** để hủy. Nếu phần mềm đích đã nhận lệnh nhập, kiểm tra thiết kế để biết kết quả.

## Vẽ đối tượng bằng công cụ số hóa gốc (CLI)

Các lệnh `ve-theu.cmd` dưới đây dùng bộ chạy CLI **Vẽ trực tiếp**. Mở một thiết kế mới, trống trước khi dùng cách này và tự lưu sau khi kiểm tra.

### 1. Ghi nút công cụ một lần cho mỗi phần mềm

Mở thiết kế trống, phóng lớn cửa sổ, hiển thị lưới metric và phần thanh công cụ. Tắt **Snap to Grid** và tự cuộn (**Auto Scroll**) nếu có. Giữ cùng bố cục thanh công cụ và cùng kích thước cửa sổ từ lúc thiết lập tới lúc vẽ. Nếu dùng hai màn hình có DPI khác nhau, thiết lập ở màn hình sẽ dùng để vẽ.

```powershell
.\ve-theu.cmd --app wilcom --cai-dat
.\ve-theu.cmd --app pe-design --cai-dat
```

Chạy một lệnh cho phần mềm bạn đang mở. Bộ chạy yêu cầu ghi Run, Satin, Tatami và thêm Manual đối với Wilcom. Ở từng bước, **trỏ vào nút trong cửa sổ phần mềm thêu rồi nhấn F8**. Bộ chạy ghi vị trí và bấm nút đó để bạn có thể tiếp tục tới nút tiếp theo. **F9** kết thúc chuỗi nút của một công cụ. **F10** dừng. Trong lúc ghi, chỉ dùng F8 cho các nút công cụ, không dùng nó trên khung vẽ.

| Công cụ | Wilcom e2 | PE-DESIGN 11 |
|---|---|---|
| RUN | Chọn **Run** | **Home → Shapes → Open Straight Line**, chọn **Running Stitch** cho Line |
| Đường kim viền | Chọn **Manual** một mũi. Ghi lại công cụ khi nâng cấp từ cấu hình ba công cụ. | Dùng **Open Straight Line / Running Stitch** đi qua các điểm hai bờ viền. Kiểm tra độ dài Running Stitch vì PE có thể chèn điểm giữa hai bờ. |
| SATIN | Chọn **Complex Fill**, rồi **Satin** | **Home → Shapes → Closed Straight Line**, đặt **Not Sewn (Line)** và **Satin Stitch** cho Region |
| TATAMI | Chọn **Complex Fill**, rồi **Tatami** | **Home → Shapes → Closed Straight Line**, đặt **Not Sewn (Line)** và **Fill Stitch** cho Region |

Mỗi chuỗi phải chọn được công cụ và loại mũi từ trạng thái vừa bấm **Esc**. Khi cần mở menu/ribbon trước, ghi cả nút mở menu và nút chọn mục. Thiết lập nút và màu được giữ trong Registry của tài khoản Windows. Nếu đổi bố cục hoặc độ phân giải, chạy lại `--cai-dat`.

### 2. Thử trước với màu chỉ đang chọn

Tự tạo một thiết kế trống trong phần mềm. Chọn màu chỉ dễ nhìn, bật lưới hoặc thước và zoom sao cho thấy một khung thật rộng × cao **100 × 100 mm**. Chọn khung nằm gọn trong vùng vẽ, có chừa mép quanh artwork. Ví dụ lưới 10 mm thì đếm 10 khoảng lưới mỗi chiều.

```powershell
.\ve-theu.cmd "vi_du.png" --app wilcom --width-mm 80 --khung-mm 100x100 --mau-hien-tai
.\ve-theu.cmd "vi_du.png" --app pe-design --width-mm 80 --khung-mm 100x100 --mau-hien-tai
```

Chạy một trong hai dòng. Khi được nhắc, trỏ chuột lần lượt vào góc trên trái và dưới phải của khung đã đo, nhấn **F8** ở mỗi điểm. Nhấn **F9** khi đã xác nhận đúng thiết kế trống. Sau đó giữ nguyên cửa sổ và để bộ chạy điều khiển chuột. **F10** dừng giữa chừng. Nếu đang dở một biên dạng khi dừng, nhấn **Esc** trong phần mềm để bỏ đối tượng đang vẽ.

Thay `vi_du.png` bằng ảnh PNG hoặc SVG gốc của bạn. `--width-mm` là chiều rộng thêu muốn đạt. Nếu dùng khung đo khác, đổi `--khung-mm` cho đúng hai cạnh. Ví dụ `--khung-mm 150x100` cho khung 150 mm ngang và 100 mm dọc. Hai góc phải nằm trên cùng vùng vẽ, tránh thước, thanh công cụ và bảng màu.

### 3. Ghi bảng màu để chạy nhiều màu

`--mau-hien-tai` bỏ qua việc đổi màu tự động, phù hợp để nghiệm thu đường biên và phủ mũi. Để đổi chỉ theo ảnh, ghi từng màu muốn dùng trong bảng chỉ. Trỏ chuột vào từng nút mở bảng màu và ô chọn màu, nhấn F8 ở từng nút rồi F9 khi chọn xong. Chọn ô thực tế có màu gần mã HEX đã nhập.

```powershell
.\ve-theu.cmd --app wilcom --gan-mau "#202020"
.\ve-theu.cmd --app pe-design --gan-mau "#202020" --loai-mau fill
.\ve-theu.cmd --app pe-design --gan-mau "#202020" --loai-mau run
```

Wilcom dùng chung bảng cho cả đường chạy và vùng phủ. PE-DESIGN lưu hai chuỗi chọn màu vì hãng có ô màu Line và Region riêng. Lặp lại cho các màu cần dùng. Khi chạy ảnh, bỏ `--mau-hien-tai` để bộ chạy chọn màu gần nhất trong bảng đã ghi. Nếu chỉ thấy một màu, kiểm tra số màu đã ghi và các nút chọn Line/Region.

### Kiểm tra khi chạy CLI

- **PE-DESIGN**. Chọn vùng đã vẽ để kiểm tra **Region Sew Type** hiện **Fill Stitch** hoặc **Satin Stitch**. Nếu chỉ thấy đường viền, kiểm tra đã ghi **Closed Straight Line** và kiểu **Region** trong bước 1. Vùng có lỗ có thể được dựng bằng một vài vùng kín kề nhau để chừa đúng phần rỗng.
- **Wilcom e2**. Sau biên dạng, bộ chạy đóng đường bao, thêm lỗ nếu có, rồi tới điểm vào/ra và góc mũi. Nếu bản cài yêu cầu góc mũi ngay sau khi kết thúc lỗ, chạy với `--wilcom-angle-only`. Xem dòng hướng dẫn ở thanh trạng thái khi thử mẫu đầu tiên.
- Nếu cửa sổ không tìm thấy, đóng các cửa sổ phụ của phần mềm hoặc dùng `--window-title` với cụm từ đủ riêng trong tiêu đề. Nếu vẽ bị lệch, kiểm tra số mm của khung, mức zoom và Snap to Grid.
- Nếu chọn nhầm màu hoặc artwork sinh nhiều mảnh lẻ, dùng `--colors 3` hoặc số màu thực tế và tăng `--min-area-mm2` khi phù hợp. Ưu tiên PNG nền trong suốt hoặc SVG phẳng. Dùng `--background keep` để giữ nền đơn sắc nếu nền thực sự cần thêu.
- `--plan` in dự đoán và biên dạng ra cửa sổ lệnh mà không thao tác với phần mềm. Trên Mac dùng `.venv/bin/python ve_theu.py "vi_du.png" --app pe-design --width-mm 80 --plan`.
- Đã kiểm tra biên dạng trên Mac và mô phỏng thứ tự các thao tác vẽ. Cần chạy mẫu thử trên đúng Wilcom e2 và PE-DESIGN 11 để kiểm tra công cụ, màu và bước hoàn tất trước khi dùng artwork thật.

## Dữ liệu để cải thiện mẫu

Model hiện học loại mũi từ đường kim trong PES. Để cải thiện độ chính xác, thu cặp **artwork PNG/SVG gốc + mẫu chỉnh sửa được theo đối tượng**, cùng kích thước thêu. Ưu tiên vùng mũi chạy, vùng satin cong, lỗ chữ và lớp thêu chồng. Ghi thêm loại vải, hướng mũi, mật độ, lớp lót và thứ tự thêu nếu muốn model học cả các thuộc tính đó. Dùng thiết kế chưa từng huấn luyện để so sánh kết quả và thêu thử trên đúng vải.
