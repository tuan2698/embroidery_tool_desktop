# Nghiệm thu Mẫu Thêu Phase A–D trên Windows

Ngày 08/12/2026. Bản kiểm thử dựa trên develop f64a497 và bản sửa giữ nét mảnh, điểm sáng trong ảnh JPEG được đưa lên cùng biên bản này. Môi trường Windows 10 x64, build 19045.

## Kết luận

- **Phase D đạt luồng chức năng đã kiểm trên Windows.** Cửa sổ thật chạy qua Object, Colored Stitch và Industrial Stitch. Luồng kiểm thử đưa ảnh vào, tạo đường mũi, ẩn vùng, hoàn tác, xuất PES/DST và mở lại file.
- **292 kiểm thử tự động đạt.** Có 163 ca .NET, 110 ca Python chính và 19 ca Python WinForms. Một ca kiểm tra kho PES riêng được bỏ qua do bộ chạy thiếu kho đó.
- **113/127 lượt chạy ban đầu xuất và đọc lại được PES.** Trong 112 lượt raster xuất thành công, 90 lượt có khe đạt ngưỡng mô phỏng. Lượt SVG được kiểm theo đường bao và lỗ. Ngoài 127 lượt chính, ba ảnh lưu từ đợt trước cũng được xuất và đọc lại.
- **14 lượt bị chặn xuất đầy đủ.** Thử lại ở cùng bề rộng giúp 5 lượt xuất được mà vẫn giữ chế độ xuất đầy đủ, cả 5 còn khe cần soi. 9 lượt vẫn bị chặn.
- Thêu swatch, nạp máy xưởng, GPU Metal 60 fps trên mẫu trên 30.000 mũi và DPI Windows 125%/150% còn chờ nghiệm thu.

## Kết quả theo Phase

| Phase | Kết quả của đợt này | Phạm vi còn mở |
|---|---|---|
| A · Chất lượng mũi | 11/11 ca QA-01–03 trên mẫu chuẩn. Không cắt chỉ giữa lót và phủ trong cùng vùng thử, giữ đúng khoảng hàng preset V2 và đạt chồng mép từ 0,40 mm trên mẫu ghép cạnh. 113 PES đọc lại không có mũi dài 0 và mũi dài nhất không quá 6,8 mm. | Rà các mẫu thật bị chặn, các khe và khung, rồi thêu swatch. |
| B · Clean-room | 8 ca đạt, 1 ca cần kho riêng. Kiểm toán gói thử xác nhận 80/80 nhị phân Python Windows x64, 407 hash PES trong sổ cách ly và 0 PES trùng sổ trong gói. | Model hiện tại thuộc nhóm thử nghiệm. Cổng phân phối thương mại tiếp tục hoãn. |
| C · Định dạng | Kiểm thử PNG, JPG/JPEG, WebP, BMP, TIFF, GIF khung đầu, PDF trang đầu, AI có PDF tương thích, DXF 2D và SVG. Đã chạy ca JPEG mang đuôi PNG, EXIF, CMYK/ICC và SVG sạch giữ lỗ. Luồng đổi màu, xuất và mở lại đạt với PES, DST+EDR, JEF, EXP+INF, VP3, U01+EDR và XXX. SVG đường bao, .mtheu, HUS đọc/chuyển và phiếu thêu PDF đã được kiểm ở phạm vi hỗ trợ. | AVIF, HEIC, EPS và ghi HUS ngoài phạm vi hiện tại. .EMB dùng luồng hướng dẫn chuyển định dạng. |
| D · Giao diện | GUI Windows ở DPI 100% ghi 16 khung hình qua OpenGL và CPU. Mô phỏng Object ghi 513 lệnh lớp lót và 1.407 lệnh lớp phủ. Ẩn vùng/hoàn tác cho kết quả 3 → 2 → 3 vùng. Đổi Sáng/Tối, EN/VI giữ trạng thái tài liệu. Các ca .NET kiểm thêm phát/dừng, tua, thứ tự thêu, vùng sửa làm mất hiệu lực mô phỏng cũ, khung, lưu dự án và vòng đời Python worker. | Chờ đo FPS GPU thực, thử DPI khác và thử chuyển trực tiếp sang phần mềm máy trong đợt này. |

Ca đổi màu trái xanh giữ khổ 79,8 × 97,4 mm ở cả bảy định dạng máy. JEF ánh xạ #337744 thành #237336 theo bảng Janome. VP3 thêm điểm dừng cùng màu để giữ đoạn nhảy. DST thiếu EDR báo thiếu bảng màu. EXP chặn ghi INF khi EDR cùng tên sẽ được ưu tiên.

Xem [biên bản Windows A–C](NGHIEM_THU_WINDOWS_PHASE_ABC.md), [hướng dẫn Desktop Avalonia](HUONG_DAN_DESKTOP_AVALONIA.md) và [kiểm toán runtime](PHASE_C_RUNTIME_AUDIT.md).

## Bộ ảnh đã chạy lại

| Bộ ảnh | Lượt | PES đọc lại | Bị chặn | PES có khe |
|---|---:|---:|---:|---:|
| Bộ dê 38 mẫu | 38 | 32 | 6 | 28 |
| Bộ dê 28 mẫu đã QA | 28 | 24 | 4 | 21 |
| Bộ dê 18 mẫu | 18 | 18 | 0 | 13 |
| Bộ dê hai tấm | 28 | 24 | 4 | 20 |
| Ảnh nghiệm thu A–C và đối chứng | 10 | 10 | 0 | 5 |
| JPG nét mặt và mẫu nhỏ | 5 | 5 | 0 | 3 |
| **Tổng** | **127** | **113** | **14** | **90** |

127 lượt tương ứng 125 tệp theo SHA-256. Các bộ dê đặt chiều cao danh nghĩa 65 mm và Tatami 0,40 mm theo cấu hình đã dùng. Nhóm A–C đặt rộng 80 mm với Cotton V2 0,35 mm. Đợt này dùng Python worker để xem ảnh, lập kế hoạch và xuất PES v6, sau đó đọc lại tọa độ bằng pyembroidery. Chế độ xuất đầy đủ được giữ ở mọi lượt.

Khe mô phỏng dùng vệt chỉ 0,40 mm và mẫu 16 px/mm. Ngưỡng đếm là cách biên nguồn ít nhất 0,40 mm, diện tích ít nhất 0,10 mm² và lõi rộng ít nhất 0,28 mm. Dùng chỉ số để chọn vùng cần soi, xác nhận lỗ chủ ý và nét mảnh dựa trên ảnh gốc, rồi thêu thử trên vật liệu đích.

Tệp 2.png là dê phong thư và 3.png là dê nháy mắt. Chúng khác ảnh dê bình sữa và trái xanh lưu cùng biên bản trước. Để đối chiếu đúng hình, đã chạy thêm ba ảnh lưu. Kết quả dê dâu tây là 80,0 × 92,4 mm và 15.826 mũi, dê bình sữa 79,8 × 96,3 mm và 17.548 mũi, trái xanh 79,8 × 97,4 mm và 11.885 mũi.

## Ca cần xử lý

| Ca | Kết quả kiểm tra | Hướng xử lý |
|---|---|---|
| Ôm bình xanh | Tatami rỗng ở 0,40 mm. Xuất lại với Cotton V2 0,35 mm, còn 1 khe. | So vùng báo lỗi với bản PNG và kiểm mũi phủ ở đúng khổ. |
| Tưới cây | Xuất được ở 0,35 mm, 8 màu, ngưỡng vùng 0,32 mm². Còn 6 khe. | Kiểm các mảng màu bị gộp, xem nét nhỏ và vùng giao mép. |
| Múa ba lê | Xuất được ở 0,35 mm, 6 màu, ngưỡng vùng 0,45 mm². Còn 2 khe. | Kiểm chi tiết mảnh trên đồ và giữ thứ tự lớp viền. |
| Ngủ trên mây, hai lượt | Xuất được ở 0,35 mm, 6 màu, ngưỡng vùng 0,45 mm². Còn 9 khe cho mỗi lượt. | Kiểm ranh mây, màu nền và nét mặt sau khi gộp màu. |
| Che ô, ăn bánh quy, vòng hoa | Vẫn bị chặn ở bộ 38 mẫu. | Mở cảnh báo vùng, hợp nhất mảng vụn và thử Satin hoặc RUN cho chi tiết hẹp. |
| Nháy khăn caro, ló khỏi túi, ôm tim | Vẫn bị chặn, mỗi mẫu xuất hiện ở hai bộ. | Chỉnh vùng bị báo trên từng mẫu. Kiểm các họa tiết caro, đường viền túi hoặc chi tiết rời trước khi xuất lại. |
| Vương miện nơ xanh, ló khỏi túi sao, dê phong thư | Khe lớn nhất lần lượt 18,289 mm², 14,953 mm² và 12,516 mm². | Tách mảng phủ, bảo toàn lỗ và sao rời, đưa viền lên sau. |
| JPG nét mặt ở khổ nhỏ | Bản tự động ở rộng 22 mm có một khe 1,953 mm². Bản sửa giữ nét mờ và điểm sáng có vòng tối bao quanh. | Khóa hình mắt, miệng trước khi chọn mật độ. Kiểm bằng bản PES đọc lại ở kích thước đích. |

## Kiểm tra trước khi duyệt sản xuất

1. Ghim ảnh nguồn, crop, kích thước, preset vải và khung. Khi có SVG gốc sạch, dùng đường bao vector và giữ lỗ.
2. Dùng Tatami có lót cho mảng rộng, Satin cho cột phù hợp và RUN cho nét quá mảnh. Kiểm lại đường kim trước khi tăng mật độ.
3. Đọc lại file máy. So khổ thực, thứ tự chỉ, nhảy/cắt chỉ và lớp lót/lớp phủ. Với EDR hoặc INF, giữ file phụ cùng tên cạnh file máy.
4. Mở mô phỏng PE-DESIGN rồi thử swatch Cotton, Polo và Jersey. Kiểm lộ vải, nhăn, độ dày, cắt và đứt chỉ sau khi tháo khung.
5. Thử nạp file trên máy đích. Thử chuyển trực tiếp trên bản PE-DESIGN/Wilcom được cài. Lưu kết quả theo mẫu và vật liệu.

Các ca hồi quy nằm trong [bộ kiểm thử QA](../tests/test_qa_track1.py), [kiểm thử JPG](../tests/test_resize_analysis.py), [kiểm thử codec](../tests/test_embroidery_codec.py) và [kiểm thử Desktop](../winforms/tests/MauTheu.Desktop.Tests). Báo cáo PDF có ảnh đối chiếu và bộ mẫu ZIP được lưu riêng cùng chứng cứ nội bộ.

## Phụ lục kết quả từng lượt

Khổ đọc lại ghi rộng × cao theo mm. Cột khe ghi số khe đạt ngưỡng mô phỏng. Các lượt ghi “Đọc lại đạt” qua kiểm tra kỹ thuật PES, chất lượng trên vải vẫn cần swatch.

<details>

<summary>Bộ dê 38 mẫu</summary>

| Mã mẫu | Khổ đọc lại | Số mũi | Khe | Kết quả |
|---|---:|---:|---:|---|
| 01-01-om-tho | 60,2 × 65,1 | 10.657 | 2 | Kiểm khe |
| 01-02-ngua-bap-benh | 58,8 × 64,9 | 11.890 | 2 | Kiểm khe |
| 01-03-trong-tui | 57,4 × 64,8 | 8.679 | 2 | Kiểm khe |
| 01-04-xep-khoi | 71,8 × 65,2 | 11.436 | 2 | Kiểm khe |
| 02-01-che-o | — | — | — | Chặn bỏ vùng |
| 02-02-thuyen-giay | 63,0 × 64,8 | 11.240 | 5 | Kiểm khe |
| 02-03-nhay-vung-nuoc | 52,0 × 65,2 | 8.647 | 3 | Kiểm khe |
| 02-04-om-ca-voi | 71,8 × 64,9 | 10.707 | 7 | Kiểm khe |
| 03-01-om-dau-tay | 62,2 × 65,2 | 10.906 | 0 | Đọc lại đạt |
| 03-02-thu-tinh | 65,9 × 64,8 | 10.698 | 6 | Kiểm khe |
| 03-03-mua-ba-le | — | — | — | Chặn bỏ vùng / thử lại 2 khe |
| 03-04-thoi-bong-bong | 80,8 × 65,1 | 12.015 | 7 | Kiểm khe |
| 04-01-ngui-hoa | 78,8 × 65,2 | 11.297 | 10 | Kiểm khe |
| 04-02-ngu-tren-la | 79,8 × 64,8 | 11.784 | 6 | Kiểm khe |
| 04-03-tuoi-cay | — | — | — | Chặn bỏ vùng / thử lại 6 khe |
| 04-04-ngam-buom | 70,6 × 65,0 | 11.865 | 2 | Kiểm khe |
| 05-01-ngu-tren-trang | 65,2 × 65,2 | 10.687 | 2 | Kiểm khe |
| 05-02-doc-sach | 57,8 × 65,0 | 12.514 | 9 | Kiểm khe |
| 05-03-cam-den | 58,0 × 65,1 | 11.182 | 2 | Kiểm khe |
| 05-04-om-sao | 64,8 × 65,0 | 10.657 | 8 | Kiểm khe |
| 06-01-an-banh-quy | — | — | — | Chặn bỏ vùng |
| 06-02-trong-tach | 60,5 × 64,8 | 11.657 | 2 | Kiểm khe |
| 06-03-gio-trai-cay | 55,8 × 65,0 | 10.216 | 1 | Kiểm khe |
| 06-04-danh-trong | 54,1 × 65,1 | 11.964 | 9 | Kiểm khe |
| 07-01-deo-chuong | 56,4 × 65,2 | 9.120 | 5 | Kiểm khe |
| 07-02-ngu-dap-chan | 156,2 × 64,5 | 17.255 | 5 | Kiểm khe / kiểm khung |
| 07-03-cam-hoa-giua | 54,6 × 64,9 | 8.232 | 0 | Đọc lại đạt |
| 07-04-ngu-goi-hong | 95,2 × 64,9 | 12.344 | 11 | Kiểm khe |
| 07-05-cam-hoa-ben-trai | 57,4 × 64,9 | 9.590 | 7 | Kiểm khe |
| 07-06-vong-hoa | — | — | — | Chặn bỏ vùng |
| 07-07-dung-nghieng | 55,5 × 65,2 | 6.074 | 2 | Kiểm khe |
| 07-08-om-binh-hong | 46,6 × 65,3 | 8.436 | 0 | Đọc lại đạt |
| 07-09-ngu-trang-sao | 78,8 × 65,2 | 8.230 | 3 | Kiểm khe |
| 07-10-no-xanh | 57,6 × 65,0 | 6.515 | 5 | Kiểm khe |
| 08-01-no-hong | 58,6 × 64,8 | 9.016 | 6 | Kiểm khe |
| 08-02-nam-chong-cam | 79,6 × 64,8 | 10.896 | 1 | Kiểm khe |
| 08-03-khan-xanh | 55,2 × 64,8 | 8.304 | 0 | Đọc lại đạt |
| 08-04-om-binh-xanh | — | — | — | Tatami rỗng / thử lại 1 khe |

</details>

<details>

<summary>Bộ dê 28 mẫu đã QA</summary>

| Mã mẫu | Khổ đọc lại | Số mũi | Khe | Kết quả |
|---|---:|---:|---:|---|
| 1-01-nhay-mat | 77,7 × 64,8 | 11.052 | 5 | Kiểm khe |
| 1-02-khan-caro | 64,5 × 64,8 | 9.324 | 0 | Đọc lại đạt |
| 1-03-ngu-tren-may | 72,6 × 64,7 | 9.749 | 5 | Kiểm khe |
| 1-04-kinh-va-sao | 87,1 × 64,8 | 12.002 | 7 | Kiểm khe |
| 1-05-ao-khung-long | 63,8 × 64,8 | 12.137 | 5 | Kiểm khe |
| 1-06-om-sao | 67,8 × 64,8 | 10.105 | 3 | Kiểm khe |
| 1-07-vuong-mien-no-xanh | 63,6 × 64,5 | 9.939 | 7 | Kiểm khe |
| 1-08-quay-lung | 66,8 × 64,8 | 7.770 | 2 | Kiểm khe |
| 1-09-om-tim | 75,1 × 64,7 | 9.611 | 0 | Đọc lại đạt |
| 1-10-nam-ngu | 95,5 × 64,4 | 12.426 | 2 | Kiểm khe |
| 1-11-nhay-khan-caro | — | — | — | Chặn bỏ vùng |
| 1-12-huy-hieu-vien-dut | 65,0 × 65,2 | 9.430 | 1 | Kiểm khe |
| 1-13-trong-tui | 56,2 × 65,0 | 8.823 | 0 | Đọc lại đạt |
| 1-14-om-binh-sua | 61,9 × 64,8 | 11.172 | 1 | Kiểm khe |
| 1-15-mac-do-ong | 65,6 × 64,8 | 10.660 | 2 | Kiểm khe |
| 1-16-lan-ngua | 66,7 × 64,8 | 9.983 | 3 | Kiểm khe |
| 2-01-lo-dau-va-tim | 99,0 × 64,8 | 13.909 | 11 | Kiểm khe |
| 2-02-lo-dau-vuong-mien | 77,8 × 64,8 | 12.174 | 5 | Kiểm khe |
| 2-03-deo-kinh | 76,4 × 65,0 | 11.836 | 2 | Kiểm khe |
| 2-04-ngu-tren-may | — | — | — | Chặn bỏ vùng / thử lại 9 khe |
| 2-05-dung-khan-caro | 66,4 × 65,0 | 10.629 | 5 | Kiểm khe |
| 2-06-om-tim | — | — | — | Chặn bỏ vùng |
| 2-07-yem-xanh-sao | 61,9 × 65,2 | 9.947 | 1 | Kiểm khe |
| 2-08-lo-khoi-tui | — | — | — | Chặn bỏ vùng |
| 2-09-nam-ngu-va-sao | 106,2 × 64,8 | 12.593 | 11 | Kiểm khe / kiểm khung |
| 2-10-deo-chuong | 61,4 × 64,8 | 11.547 | 4 | Kiểm khe |
| 2-11-huy-hieu-vien-song | 69,0 × 64,8 | 10.860 | 2 | Kiểm khe |
| 2-12-no-la-xanh | 67,0 × 64,8 | 9.660 | 13 | Kiểm khe |

</details>

<details>

<summary>Bộ dê 18 mẫu</summary>

| Mã mẫu | Khổ đọc lại | Số mũi | Khe | Kết quả |
|---|---:|---:|---:|---|
| 01-01-lo-dau-nhay-mat | 78,6 × 64,8 | 10.299 | 2 | Kiểm khe |
| 01-02-dung-khan-caro | 66,6 × 64,8 | 9.504 | 3 | Kiểm khe |
| 01-03-ngu-tren-may | 72,6 × 64,8 | 9.032 | 8 | Kiểm khe |
| 01-04-deo-kinh-va-sao | 85,2 × 64,8 | 11.943 | 9 | Kiểm khe |
| 01-05-mac-do-khung-long | 64,8 × 64,8 | 11.785 | 1 | Kiểm khe |
| 01-06-om-sao | 67,9 × 64,8 | 10.060 | 0 | Đọc lại đạt |
| 01-07-vuong-mien-no-xanh | 64,0 × 64,1 | 9.915 | 7 | Kiểm khe |
| 01-08-quay-lung-va-tim | 67,9 × 64,8 | 7.979 | 0 | Đọc lại đạt |
| 01-09-om-tim | 75,2 × 64,8 | 9.529 | 0 | Đọc lại đạt |
| 01-10-nam-ngu-va-tim | 91,4 × 64,8 | 10.505 | 1 | Kiểm khe |
| 01-11-nhay-khan-caro | 59,4 × 64,8 | 9.088 | 1 | Kiểm khe |
| 01-12-huy-hieu-vien-dut | 67,2 × 65,2 | 7.933 | 0 | Đọc lại đạt |
| 01-13-lo-khoi-tui-sao | 58,2 × 64,8 | 9.179 | 7 | Kiểm khe |
| 01-14-om-binh-sua | 61,9 × 64,8 | 10.365 | 4 | Kiểm khe |
| 01-15-mac-do-ong | 64,8 × 64,8 | 11.215 | 5 | Kiểm khe |
| 01-16-lan-ngua-va-tim | 66,4 × 65,0 | 9.570 | 0 | Đọc lại đạt |
| 02-01-deo-chuong | 64,4 × 65,4 | 9.684 | 2 | Kiểm khe |
| 02-02-om-binh-sua | 62,2 × 65,0 | 10.507 | 1 | Kiểm khe |

</details>

<details>

<summary>Bộ dê hai tấm</summary>

| Mã mẫu | Khổ đọc lại | Số mũi | Khe | Kết quả |
|---|---:|---:|---:|---|
| 01-01-lo-dau-nhay-mat | 77,7 × 64,8 | 10.920 | 4 | Kiểm khe |
| 01-02-dung-khan-caro | 64,5 × 64,8 | 9.324 | 0 | Đọc lại đạt |
| 01-03-ngu-tren-may | 72,6 × 64,7 | 9.833 | 5 | Kiểm khe |
| 01-04-deo-kinh | 87,1 × 64,8 | 11.915 | 7 | Kiểm khe |
| 01-05-mac-do-khung-long | 63,8 × 64,8 | 12.111 | 5 | Kiểm khe |
| 01-06-om-sao | 67,8 × 64,8 | 10.164 | 3 | Kiểm khe |
| 01-07-vuong-mien-no-xanh | 63,6 × 64,5 | 9.878 | 7 | Kiểm khe |
| 01-08-quay-lung-va-tim | 66,8 × 64,8 | 7.770 | 2 | Kiểm khe |
| 01-09-om-tim | 75,1 × 64,7 | 9.635 | 0 | Đọc lại đạt |
| 01-10-nam-ngu-va-tim | 95,5 × 64,4 | 12.507 | 3 | Kiểm khe |
| 01-11-nhay-khan-caro | — | — | — | Chặn bỏ vùng |
| 01-12-huy-hieu-vien-dut | 63,4 × 65,2 | 7.147 | 0 | Đọc lại đạt |
| 01-13-lo-khoi-tui-sao | 56,0 × 65,0 | 8.815 | 0 | Đọc lại đạt |
| 01-14-om-binh-sua | 61,9 × 64,8 | 11.189 | 1 | Kiểm khe |
| 01-15-mac-do-ong | 65,6 × 64,8 | 10.683 | 2 | Kiểm khe |
| 01-16-lan-ngua-va-tim | 66,7 × 64,8 | 9.943 | 3 | Kiểm khe |
| 02-01-lo-dau-cuoi | 98,8 × 64,8 | 12.602 | 13 | Kiểm khe |
| 02-02-lo-dau-vuong-mien | 77,8 × 64,8 | 12.210 | 5 | Kiểm khe |
| 02-03-deo-kinh | 76,4 × 65,0 | 11.791 | 2 | Kiểm khe |
| 02-04-ngu-tren-may | — | — | — | Chặn bỏ vùng / thử lại 9 khe |
| 02-05-dung-khan-caro | 66,4 × 65,0 | 10.569 | 5 | Kiểm khe |
| 02-06-om-tim | — | — | — | Chặn bỏ vùng |
| 02-07-ngoi-yem-sao | 61,9 × 65,2 | 9.970 | 1 | Kiểm khe |
| 02-08-lo-khoi-tui | — | — | — | Chặn bỏ vùng |
| 02-09-nam-ngu-va-sao | 106,2 × 64,8 | 12.521 | 11 | Kiểm khe / kiểm khung |
| 02-10-deo-chuong | 61,4 × 64,8 | 11.492 | 4 | Kiểm khe |
| 02-11-huy-hieu-vien-song | 69,0 × 64,8 | 10.876 | 2 | Kiểm khe |
| 02-12-ngoi-no-la-xanh | 67,0 × 64,8 | 9.696 | 13 | Kiểm khe |

</details>

<details>

<summary>Ảnh nghiệm thu A–C và đối chứng</summary>

| Mã mẫu | Khổ đọc lại | Số mũi | Khe | Kết quả |
|---|---:|---:|---:|---|
| 01-de-dau-tay | 80,0 × 92,4 | 15.826 | 5 | Kiểm khe |
| 02-de-phong-thu-file-2 | 80,2 × 99,0 | 14.065 | 9 | Kiểm khe |
| 03-de-nhay-mat-file-3 | 79,8 × 62,8 | 10.354 | 4 | Kiểm khe |
| 04-mau-phang | 80,4 × 65,2 | 5.658 | 0 | Đọc lại đạt |
| 05-svg-co-lo | 80,0 × 47,4 | 2.519 | Vector | Đọc lại đạt |
| 06-nhieu-chi-tiet | 79,8 × 48,8 | 3.495 | 31 | Kiểm khe |
| 07-de-phong-thu-anh-luu | 80,2 × 99,0 | 14.065 | 9 | Kiểm khe |
| 08-mau-texture | 80,4 × 65,2 | 5.658 | 0 | Đọc lại đạt |
| 09-mau-gan-mau | 79,2 × 37,0 | 2.980 | 0 | Đọc lại đạt |
| 10-mau-nhieu-mau | 79,2 × 19,6 | 1.747 | 0 | Đọc lại đạt |

</details>

<details>

<summary>JPG nét mặt và mẫu nhỏ</summary>

| Mã mẫu | Khổ đọc lại | Số mũi | Khe | Kết quả |
|---|---:|---:|---:|---|
| anh-mat-noi-22 | 22,2 × 30,0 | 2.925 | 1 | Kiểm khe |
| anh-mat-noi-50 | 50,0 × 67,8 | 8.738 | 1 | Kiểm khe |
| dai-bang-25 | 25,4 × 18,2 | 740 | 0 | Đọc lại đạt |
| trai-xanh-25 | 25,0 × 30,8 | 2.422 | 0 | Đọc lại đạt |
| trai-xanh-70 | 69,7 × 85,4 | 11.460 | 1 | Kiểm khe |

</details>

<details>

<summary>Ba ảnh lưu chạy đối chiếu</summary>

| Mã mẫu | Khổ đọc lại | Số mũi | Khe | Kết quả |
|---|---:|---:|---:|---|
| 01-de-dau-tay | 80,0 × 92,4 | 15.826 | 5 | Kiểm khe |
| 02-de-binh-sua | 79,8 × 96,3 | 17.548 | 2 | Kiểm khe |
| 03-trai-xanh | 79,8 × 97,4 | 11.885 | 3 | Kiểm khe |

</details>
