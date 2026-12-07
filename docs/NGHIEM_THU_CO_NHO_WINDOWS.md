# Nghiệm thu mẫu thêu cỡ nhỏ trên Windows

**07/12/2026 · Windows 10 x64 · PE-DESIGN 11.4.** Dùng bản Windows nội bộ `MauTheu-5369191-fix-doc-anh-win-x64`, cùng bản vá đọc JPEG mang đuôi PNG và checksum gói trong [biên bản Phase A–B–C](NGHIEM_THU_WINDOWS_PHASE_ABC.md). Tất cả ca dùng Cotton dệt thoi, góc tự động, chiều rộng nhập theo mm. Kích thước thực lấy từ tọa độ mũi `STITCH` trong PES đã mở lại.

## Phạm vi kiểm tra

| Nhóm | Kích thước chiều rộng yêu cầu | Loại mũi và số màu | Số ca |
| --- | --- | --- | ---: |
| Bốn ảnh thực tế và hai fixture `mau-gan-mau.png`, `vi_du.svg` | 1, 3, 5, 8, 10, 12, 15, 18, 20, 25, 30, 35, 40, 50, 65, 80 mm | Auto, Run, Satin, Tatami. Màu tự động theo nguồn. | 384 |
| Bảng 12 ô màu SVG tạo để thử | 10, 20, 30 mm | Toàn bộ mức giới hạn từ 1 đến 12 màu, mỗi mức với Auto, Run, Satin, Tatami. | 144 |
| Ảnh dê phong thư (`2.png`) | 15, 25, 40 mm | Auto và toàn bộ mức giới hạn từ 1 đến 12 màu. | 36 |

Ma trận chạy bộ phân tích và bộ ghi PES v6 từ đúng runner đóng gói, sau đó đọc từng file bằng `pyembroidery`. Đã chạy thêm 12 ca qua thư viện WinForms đóng gói, từ phân tích đến xuất và mở lại. Có 11 ca xuất được, còn ca `2.png` 1 mm ép Tatami báo không tìm thấy vùng đủ lớn. Đã chạy lại **20/20 ca tự động cỡ nhỏ và QA-01–03 đạt** và mở PES `2.png` ở 15 và 25 mm trong PE-DESIGN. Hình trong biên bản này cần tiếp tục đối chiếu trên vải thật.

## Kết quả theo kích thước, màu và loại mũi

**530/564 ca xuất và đọc lại PES.** Cả 530 file có 0 mũi dài 0 và mũi dài nhất ≤ 6,8 mm. Trong 34 ca không xuất, có 11 ca thiếu vùng đủ lớn, 22 ca có vùng Tatami không sinh được mũi hợp lệ và 1 ca không có mũi để ghi file. Chất lượng hình cỡ nhỏ còn mở do mất chi tiết, thiếu màu của vùng hoặc sai thứ tự lớp. Chưa duyệt sản xuất.

| Nhóm | Số ca xuất được | Kết quả màu |
| --- | --- | --- |
| Sáu mẫu, đủ dải kích thước | 350/384. Auto 94/96, Run 93/96, Satin 87/96, Tatami 76/96. | Có 5 ca SVG ép Satin ở 3, 5, 8, 10 và 12 mm mà màu xanh `#1B5A93` có trong kế hoạch nhưng không còn đoạn khâu màu đó khi đọc lại PES. |
| Bảng ô màu SVG | 144/144 | Đủ số màu có đoạn khâu ở cả 12 mức giới hạn với từng chế độ mũi. |
| Quét giới hạn màu trên `2.png` | 36/36 | Ở cả 15, 25 và 40 mm, yêu cầu 1–9 màu cho ra đúng số màu tương ứng. Giới hạn 10–12 vẫn cho 9 màu trong kế hoạch và PES. Giới hạn màu là trần theo nguồn. |

| Chiều rộng yêu cầu (mm) | 1 | 3 | 5 | 8 | 10 | 12 | 15 | 18 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Xuất được trên 24 ca mỗi cỡ | 11 | 23 | 23 | 23 | 21 | 24 | 23 | 23 |

| Chiều rộng yêu cầu (mm) | 20 | 25 | 30 | 35 | 40 | 50 | 65 | 80 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Xuất được trên 24 ca mỗi cỡ | 23 | 22 | 20 | 21 | 24 | 23 | 24 | 22 |

Loại mũi ở trên là chế độ yêu cầu. Chi tiết mảnh vẫn có thể chuyển sang Run, hoặc vùng hẹp có thể chuyển từ Satin sang Tatami khi lập kế hoạch. Vì vậy lỗi vùng Tatami rỗng cũng xuất hiện trong một số ca yêu cầu Satin. Kiểm loại mũi thực tế ở cấp vùng khi phân tích lỗi.

## Lỗi lặp lại trên thiết kế cỡ nhỏ

| Mẫu và cấu hình | Quan sát sau khi xuất | Trạng thái |
| --- | --- | --- |
| Dê dâu tây 8 mm Auto | Đọc lại đủ 9 màu chỉ trong các đoạn khâu. Một phần nét mắt, viền tai và viền mặt bị dính hoặc mất trong mô phỏng. | Chưa đạt hình ở cỡ này. |
| Dê phong thư 15 mm Auto | 9 màu, 980 mũi khi đọc PES. PE-DESIGN báo 949 mũi, khổ 14,6 × 14,6 mm. Phóng to thấy mắt và nét viền thô, phần nền hồng che nhiều chỗ của viền phong thư. | Chưa đạt hình. |
| Dê phong thư 18–20 mm Auto | Viền nâu `#5F341F` vẫn có mũi trên PES, nhưng được thêu trước lớp hồng `#FDC2C9`. Tình trạng viền bị che còn xuất hiện ở 20 mm. | Chưa đạt hình. |
| Dê phong thư 25 mm Auto | 9 màu, 3.227 mũi đọc từ PES. PE-DESIGN báo 3.188 mũi, khổ 25,2 × 31,1 mm. Viền và nét gấp phong thư hiện rõ hơn. Chi tiết mắt, bàn chân và các vùng mép còn cần xác nhận trên swatch. | Mốc đối chứng tốt hơn để thử tiếp cho mẫu này. |

Khổ đo có thể thay đổi khi nét rời sát đáy artwork được giữ ở một cỡ và bị lọc ở cỡ khác. Tách phần rời không chủ đích trong ảnh nguồn trước khi đánh giá tỷ lệ. Thiết kế đạt về file khi PES mở lại đúng và mũi nằm trong giới hạn. Thiết kế đạt hình khi giữ chi tiết mắt, miệng, nét viền, vùng màu nhỏ và khoảng trống cần thiết ở khổ đặt hàng.

## Cách sửa theo nguyên nhân

| Dấu hiệu | Việc cần làm |
| --- | --- |
| Vùng hoặc màu đã mất trong kế hoạch | Kiểm vùng màu gần nhau và chi tiết nhỏ trước khi bộ lọc bỏ vùng. Mốc lọc hiện là `0,24 mm²`. Phục hồi theo độ tương phản, bề rộng và ý nghĩa hình học ở khổ thêu. Dùng fixture mắt và miệng, vòng có lỗ, hai màu gần tông và ảnh thật. Khi một chi tiết không còn đủ khổ để khâu, báo vùng bị giản lược ngay trong app để người dùng duyệt bản tối giản. |
| Kế hoạch đủ màu nhưng nét bị lớp sau che | Tạo ràng buộc lớp phủ trước đường viền liên quan theo phần diện tích hoặc tuyến mũi thực sự giao nhau. Giữ ràng buộc khi Satin đổi thành Run ở cỡ nhỏ. Kiểm [phân vùng và xếp lớp](../native_shapes.py) tại `prepare_borders`, `overlap_pes_fills` và `_order_colors`. Tối ưu số lần đổi màu trong các nhóm có thể hoán đổi sau khi đã chốt thứ tự lớp. |
| Báo vùng Tatami không có mũi, hoặc file ra thiếu một màu đã có trong kế hoạch | Kiểm vùng trên lưới PES 0,1 mm theo loại mũi trước khi xuất. Nếu vùng là nét hẹp và còn đường tâm hợp lệ, thử Run giữ màu và đường đi. Nếu cần phủ kín, kiểm bề rộng để dùng Satin cục bộ hoặc yêu cầu tăng khổ. Báo rõ vùng và màu bị rơi, kể cả khi phần còn lại của file ghi thành công. |
| Vùng có hình nhưng mũi chỉ đi một đường hoặc không phủ kín | Dùng Run cho chi tiết dài mảnh, Satin cho cột hoặc mắt có bề rộng đủ phủ, Tatami cho mảng rộng. Chọn theo bề rộng vật lý từng vùng. Trên bản sao kế hoạch, dùng **Chỉnh thông số mũi** để thử chỉnh một vùng, giữ các vùng còn lại làm đối chứng. Ép một loại mũi cho cả ảnh chỉ dùng làm phép thử so sánh. |
| Mảng màu liền nhau dính mắt hoặc lỗ bị bít | Đo lề thực sau bù kéo, chồng mép và lượng tử hóa PES 0,1 mm. Giảm bù cục bộ hoặc thay kiểu mũi khi mảng đã hẹp. Kiểm cả hở vải và lem mép sau khi giảm. Mật độ và lớp lót phải kiểm lại trên đúng chỉ, vải và kim của xưởng. |
| Có chỉ nối chéo giữa các vùng rời | Theo [ca `2.png` đường chỉ chéo](NGHIEM_THU_WINDOWS_PHASE_ABC.md#ca-tái-hiện-đường-chéo-ở-đầu-dê), phân biệt lớp `STITCH` với `JUMP` và kiểm cắt chỉ trên đúng máy. Tách sai thứ tự lớp che viền khỏi lỗi sợi nối bắc ngang. |

### Thử A/B thứ tự lớp và thông số

Ở `2.png` 15, 18 và 20 mm, đường nâu và lớp phủ hồng cùng có mặt trong PES. Thử A/B chỉ dời nhóm nâu `#5F341F` xuống sau lớp hồng `#FDC2C9`, giữ nguyên hình học và preset. **Đường bao và chi tiết bàn chân hiện lại trong mô phỏng đọc PES**. So trực tiếp bản 15 mm trong Realistic của PE-DESIGN cũng thấy viền hiện lại, cả hai bản vẫn báo 949 mũi. Số đo trước–sau ở từng cỡ giữ nguyên.

| Chiều rộng yêu cầu | Mũi `STITCH` | Lần cắt chỉ | Lần đổi màu |
| --- | ---: | ---: | ---: |
| 15 mm | 980 | 28 | 8 |
| 18 mm | 1.207 | 35 | 8 |
| 20 mm | 1.315 | 34 | 8 |

Ở 25 mm, nền hồng vốn đã đứng trước nhóm nâu. Phép dời nguyên nhóm nâu thay đổi thứ tự với các màu bàn chân và làm đường viền ở đó kém hơn trong mô phỏng. Khi sửa bộ xếp lớp, thêm quan hệ nền–viền tại vùng có giao nhau, giữ các quan hệ đã đúng ở nơi khác. Nét gấp phong thư và hình mắt ở cỡ nhỏ vẫn cần xử lý riêng sau khi phục hồi viền.

Ở `2.png` 15 mm, hạ diện tích lọc từ 0,24 xuống 0,12 mm² làm số đối tượng tăng 29 → 31, cắt chỉ 28 → 30, số màu vẫn 9. Ở mẫu dê bình sữa 15 và 25 mm, ca giảm diện tích cho cùng số đối tượng, màu và mũi. Giảm bù kéo toàn mẫu từ 0,25 xuống 0,12 mm cũng giữ nguyên số đối tượng và màu. Đây là lý do cần sửa đúng công đoạn mất chi tiết hoặc thứ tự lớp trước khi cân nhắc thay ngưỡng toàn cục.

### Điều kiện mở lại duyệt mẫu cỡ nhỏ

1. Giữ từng bản PES đối chứng ở cùng chiều rộng, preset, chỉ và vải. Với mẫu dê phong thư, dùng 15 và 20 mm làm ca lỗi, 25 và 40 mm làm ca so sánh. Ghi mốc theo mẫu thay vì lấy một chiều rộng tối thiểu chung cho mọi logo.
2. Kiểm màu và vùng ở ba bước. Ở kế hoạch giữ màu/chi tiết có chủ đích hoặc hiển thị cảnh báo khi giản lược. Ở PES đọc lại kiểm số màu thực có mũi và thứ tự khối màu. Trong Realistic kiểm đúng viền, mắt, má và lỗ, ngay cả khi số màu trước–sau bằng nhau.
3. Giữ các cổng QA máy hiện có. 0 mũi dài 0, mũi dài nhất ≤ 6,8 mm, không khâu ngang vùng trống, đường lót được phủ kín, không rò lỗ, chồng mép và mật độ trong dung sai của fixture đã duyệt. Ghi riêng số cắt chỉ, màu và tổng chiều dài nhảy để tối ưu sau khi đạt hình.
4. Thêu swatch ở cỡ nhỏ nhất dự kiến nhận đơn và một cỡ cao hơn. Kiểm hai mặt vải, độ phủ, chi tiết mắt/miệng, biên và sợi nối. Cỡ thấp hơn cần duyệt bản artwork tối giản riêng hoặc tăng khổ trước khi sản xuất.

Bằng chứng nội bộ nằm tại `dist/nghiem-thu-abc-5369191-win-x64/co-nho/`. `ket-qua-564-ca.csv` ghi từng ca. `so-sanh-kich-thuoc.png`, `so-sanh-loai-mui.png` và `thu-doi-thu-tu-vien.png` là các bảng mô phỏng từ PES đọc lại với bề rộng sợi giả định 0,35 mm. Thư mục cũng có PES, số đo A/B và log chạy qua WinForms.
