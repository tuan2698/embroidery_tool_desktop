# Vẽ trực tiếp trong Wilcom e2 và PE-DESIGN 11

Giải nén gói **Mẫu thêu WinForms Phase 3** trên Windows x64 và chạy `MauTheu.exe`. Gói đã có Python, model chung và ảnh thử `vi_du.png`, `vi_du.svg`. Các mục dùng `ve-theu.cmd` bên dưới dành cho gói CLI **Vẽ trực tiếp**.

Bạn tự tạo thiết kế trống trong **Wilcom e2** hoặc **PE-DESIGN 11 → Layout & Editing**. Bộ chạy dùng chuột và phím để vẽ đối tượng trong thiết kế đó. Bạn tự bấm Save khi đã kiểm tra. Lệnh vẽ chỉ đọc PNG/SVG và model, không tạo thiết kế mới, không nhập PES/DST, không ghi file trung gian và không bấm Save.

## Vẽ từ bản xem trước trong WinForms

1. Mở một thiết kế mới, trống trong phần mềm đích. Bật thước hoặc lưới mm và giữ cửa sổ, thanh công cụ, DPI như lúc hiệu chuẩn. Chạy lại bước ghi công cụ bằng runner hiện tại khi nâng cấp bản cài hoặc khi lần đầu dùng Vẽ trong WinForms. Runner ghi thêm nhận dạng bản cài và cửa sổ để kiểm tra lúc vẽ.
2. Chọn ảnh và phần mềm trong WinForms, phân tích và kiểm tra kế hoạch vùng. **Vẽ vào bản thiết kế đang mở** gửi hình học và thứ tự đã xem. Gán mã HEX cần vẽ bằng lệnh bên dưới. Khi chưa gán, hộp thoại báo mã và cho biết cần gán cho đường hay vùng.
3. Nhập hai cạnh khung đo theo mm và xác nhận thiết kế trống. Bấm **Bắt đầu**, chuyển sang cửa sổ thêu, trỏ hai góc theo thứ tự trên trái rồi dưới phải và nhấn **F8** ở từng góc. Kiểm tra lần nữa rằng thiết kế đang mở trống rồi nhấn **F9** trong cửa sổ đó. Cửa sổ và khung được kiểm tra trước khi gửi chuột hay phím vẽ. WinForms dựa vào xác nhận của bạn về nội dung thiết kế.
4. Giữ cửa sổ thêu ở trước, dùng **F10** để dừng. Hộp thoại ghi số đối tượng đã gửi. Nếu còn biên đang vẽ dở, kiểm tra rồi nhấn **Esc** trong phần mềm thêu. Kiểm tra thuộc tính, khổ và màu trước khi tự lưu. Mỗi lượt vẽ lại bắt đầu ở một thiết kế mới, trống.

Trong gói WinForms đã giải nén, chạy các lệnh hiệu chuẩn từ PowerShell ở thư mục `MauTheu.exe`. Chọn một giá trị cho `$target`.

```powershell
$target = 'wilcom'   # hoặc 'pe-design'
& .\runner\runtime\python.exe -B -X utf8 .\runner\ve_theu.py --app $target --cai-dat
& .\runner\runtime\python.exe -B -X utf8 .\runner\ve_theu.py --app $target --gan-mau '#202020' --loai-mau fill
```

Thay `#202020` bằng mã trong bảng vùng. Với PE-DESIGN, dùng `--loai-mau run` cho mũi chạy và viền satin dùng đường kim. Với Wilcom, ghi cả công cụ Manual để vẽ viền satin dùng đường kim. PE-DESIGN áp dụng hướng của bản cài cho đối tượng vùng. Nếu đã nhập góc cố định, bỏ tùy chọn đó rồi phân tích lại. Với Wilcom, chỉ bật tùy chọn góc ngay sau lỗ nếu thanh trạng thái trên bản cài yêu cầu thứ tự đó.

### Checklist Phase 3 trên Windows thật

Chạy từng ca với **Wilcom e2** và **PE-DESIGN 11 Layout & Editing**. Ghi SHA của ZIP, Windows build, edition/build phần mềm, DPI, kích thước cửa sổ và kết quả từng ca. Dùng một thiết kế trống riêng cho mỗi lượt vẽ.

| Ca | Thao tác | Kết quả cần thấy |
|---|---|---|
| V01 · Hiệu chuẩn | Mở app từ gói đã giải nén, ghi công cụ và màu trên cùng màn hình. Đo khung 100 × 100 mm theo lưới. Thử lại ở DPI khác, trước và sau khi hiệu chuẩn lại. | Hồ sơ cũ bị từ chối khi kích thước hoặc DPI đổi. Hiệu chuẩn lại cho phép tiếp tục. |
| V02 · Bản xem trước cũ | Phân tích ảnh rồi lần lượt đổi ảnh, đích, chiều rộng, loại mũi hoặc góc. Thử cả trường hợp phân tích bị hủy. | Nút **Vẽ** chỉ bật khi phân tích lại thành công cho dữ liệu hiện tại. |
| V03 · Sai cửa sổ hoặc khung | Bấm **Bắt đầu** rồi nhấn F8 trong cửa sổ khác hoặc ứng dụng thêu khác. Thử thiếu màu, đảo thứ tự hai góc, khung sai tỉ lệ và bị che. | Runner báo đúng lỗi trước khi gửi thao tác vẽ. |
| V04 · Bảo toàn thiết kế gốc | Mở một bản sao của thiết kế có sẵn, bắt đầu luồng rồi dừng trước F9. | Tiến độ ghi 0 đối tượng. Bản sao giữ nguyên số đối tượng, nội dung và trạng thái lưu. |
| V05 · Bắt đầu, dừng và mất tiêu điểm | Với thiết kế trống, thử **Dừng** hoặc F10 trước F9. Ở lượt khác, xác nhận F9 rồi nhấn F10 giữa một đối tượng. Lặp lại với thao tác chuyển cửa sổ hoặc đổi vị trí cửa sổ giữa chừng. | Runner dừng và báo số đối tượng đã gửi. Nếu có đối tượng dở, kiểm tra trong phần mềm thêu và dùng Esc khi cần. Lượt tiếp theo bắt đầu trên thiết kế trống mới. |
| V06 · Vẽ đủ và mở lại | Thử `vi_du.svg` ở 80 mm, rồi thử mẫu có mũi chạy và viền satin dùng đường kim. Đối chiếu với ảnh gốc và bản xem trước. Tự lưu EMB trong Wilcom và PES trong PE-DESIGN rồi đóng và mở lại. | Khổ, màu, lỗ, loại mũi và hướng phù hợp với đích. Số đối tượng gửi khớp bản xem trước. Sau khi mở lại, kiểm tra bằng trình xem thứ tự thêu của phần mềm. |

Khi thử V06, kiểm tra thêm viền satin dùng Manual trong Wilcom và dùng màu Line trong PE-DESIGN. Nếu PE-DESIGN tách một vùng có lỗ thành nhiều đối tượng, đối chiếu phần phủ tổng thể và khoảng trống giữa các phần.

## 1. Ghi nút công cụ một lần cho mỗi phần mềm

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

## 2. Thử trước với màu chỉ đang chọn

Tự tạo một thiết kế trống trong phần mềm. Chọn màu chỉ dễ nhìn, bật lưới hoặc thước và zoom sao cho thấy một khung thật rộng × cao **100 × 100 mm**. Chọn khung nằm gọn trong vùng vẽ, có chừa mép quanh artwork. Ví dụ lưới 10 mm thì đếm 10 khoảng lưới mỗi chiều.

```powershell
.\ve-theu.cmd "vi_du.png" --app wilcom --width-mm 80 --khung-mm 100x100 --mau-hien-tai
.\ve-theu.cmd "vi_du.png" --app pe-design --width-mm 80 --khung-mm 100x100 --mau-hien-tai
```

Chạy một trong hai dòng. Khi được nhắc, trỏ chuột lần lượt vào góc trên trái và dưới phải của khung đã đo, nhấn **F8** ở mỗi điểm. Nhấn **F9** khi đã xác nhận đúng thiết kế trống. Sau đó giữ nguyên cửa sổ và để bộ chạy điều khiển chuột. **F10** dừng giữa chừng. Nếu đang dở một biên dạng khi dừng, nhấn **Esc** trong phần mềm để bỏ đối tượng đang vẽ.

Thay `vi_du.png` bằng ảnh PNG hoặc SVG gốc của bạn. `--width-mm` là chiều rộng thêu muốn đạt. Nếu dùng khung đo khác, đổi `--khung-mm` cho đúng hai cạnh. Ví dụ `--khung-mm 150x100` cho khung 150 mm ngang và 100 mm dọc. Hai góc phải nằm trên cùng vùng vẽ, tránh thước, thanh công cụ và bảng màu.

## 3. Ghi bảng màu để chạy nhiều màu

`--mau-hien-tai` bỏ qua việc đổi màu tự động, phù hợp để nghiệm thu đường biên và phủ mũi. Để đổi chỉ theo ảnh, ghi từng màu muốn dùng trong bảng chỉ. Trỏ chuột vào từng nút mở bảng màu và ô chọn màu, nhấn F8 ở từng nút rồi F9 khi chọn xong. Chọn ô thực tế có màu gần mã HEX đã nhập.

```powershell
.\ve-theu.cmd --app wilcom --gan-mau "#202020"
.\ve-theu.cmd --app pe-design --gan-mau "#202020" --loai-mau fill
.\ve-theu.cmd --app pe-design --gan-mau "#202020" --loai-mau run
```

Wilcom dùng chung bảng cho cả đường chạy và vùng phủ. PE-DESIGN lưu hai chuỗi chọn màu vì hãng có ô màu Line và Region riêng. Lặp lại cho các màu cần dùng. Khi chạy ảnh, bỏ `--mau-hien-tai` để bộ chạy chọn màu gần nhất trong bảng đã ghi. Nếu chỉ thấy một màu, kiểm tra số màu đã ghi và các nút chọn Line/Region.

## Kiểm tra khi chạy

- **PE-DESIGN**. Chọn vùng đã vẽ để kiểm tra **Region Sew Type** hiện **Fill Stitch** hoặc **Satin Stitch**. Nếu chỉ thấy đường viền, kiểm tra đã ghi **Closed Straight Line** và kiểu **Region** trong bước 1. Vùng có lỗ có thể được dựng bằng một vài vùng kín kề nhau để chừa đúng phần rỗng.
- **Wilcom e2**. Sau biên dạng, bộ chạy đóng đường bao, thêm lỗ nếu có, rồi tới điểm vào/ra và góc mũi. Nếu bản cài yêu cầu góc mũi ngay sau khi kết thúc lỗ, chạy với `--wilcom-angle-only`. Xem dòng hướng dẫn ở thanh trạng thái khi thử mẫu đầu tiên.
- Nếu cửa sổ không tìm thấy, đóng các cửa sổ phụ của phần mềm hoặc dùng `--window-title` với cụm từ đủ riêng trong tiêu đề. Nếu vẽ bị lệch, kiểm tra số mm của khung, mức zoom và Snap to Grid.
- Nếu chọn nhầm màu hoặc artwork sinh nhiều mảnh lẻ, dùng `--colors 3` hoặc số màu thực tế và tăng `--min-area-mm2` khi phù hợp. Ưu tiên PNG nền trong suốt hoặc SVG phẳng. Dùng `--background keep` để giữ nền đơn sắc nếu nền thực sự cần thêu.
- `--plan` in dự đoán và biên dạng ra cửa sổ lệnh mà không thao tác với phần mềm. Trên Mac dùng `.venv/bin/python ve_theu.py "vi_du.png" --app pe-design --width-mm 80 --plan`.
- Đã kiểm tra biên dạng trên Mac và mô phỏng thứ tự các thao tác vẽ. Cần chạy mẫu thử trên đúng Wilcom e2 và PE-DESIGN 11 để kiểm tra công cụ, màu và bước hoàn tất trước khi dùng artwork thật.

## Dữ liệu để cải thiện mẫu

Model hiện học loại mũi từ đường kim trong PES. Để cải thiện độ chính xác, thu cặp **artwork PNG/SVG gốc + mẫu chỉnh sửa được theo đối tượng**, cùng kích thước thêu. Ưu tiên vùng mũi chạy, vùng satin cong, lỗ chữ và lớp thêu chồng. Ghi thêm loại vải, hướng mũi, mật độ, lớp lót và thứ tự thêu nếu muốn model học cả các thuộc tính đó. Dùng thiết kế chưa từng huấn luyện để so sánh kết quả và thêu thử trên đúng vải.
