# Tối giản vùng và nối viền satin trên mẫu dê 74 mm

## Mẫu duyệt

Ảnh PNG nền trong, mẫu dê cầm bình, chiều rộng 74 mm. Ảnh chụp của người dùng cho thấy PE-DESIGN 11, cotton dệt thoi, 150 vùng và 330 đối tượng. Dùng PNG đính kèm để chạy lại tại commit e30fff9. Bản so sánh dưới đây giữ cùng ảnh, kích thước và chế độ tự động. Ảnh duyệt thể hiện từng đoạn kim của viền, phần phủ được minh họa theo hình học và góc của kế hoạch.

| Chỉ số trên kế hoạch | PE-DESIGN 11 | Wilcom e2 |
|---|---:|---:|
| Đối tượng trước sửa | 299 | 295 |
| Đối tượng sau sửa | 26 | 21 |
| Khối chỉ liên tiếp | 6 | 6 |
| Nhóm vùng hiện trong bảng | 10 | 10 |
| Đối tượng phủ kem | 6 | 2 |
| Đối tượng viền chính | 1 | 1 |
| Đường viền rời quanh miệng và lá | 1 | 1 |

10 nhóm phân theo màu, cách phủ và việc có đường kim định sẵn. Một nhóm có thể chứa nhiều đối tượng. Sáu đối tượng nâu nhạt là hai sừng và bốn móng ở các vị trí riêng biệt. Hai mắt cũng là hai đảo rời. Đếm khối chỉ bằng các dãy cùng màu liên tiếp trong thứ tự thực thi. Chỉ số máy cắt chỉ cần đọc từ thiết kế sau khi phần mềm đích sinh mũi.

## Quyết định hình học

1. Khi ảnh raster vượt giới hạn 150 vùng, tìm màu từ các mảng trong ít biến thiên. Dùng khoảng cách màu cùng khoảng cách tới vùng có bằng chứng màu để gán pixel mép. Các sắc xanh của khăn và bình dùng chung một chỉ. Giữ màu lá, mắt, má và nền trong.
2. Với viền hẹp nhiều nhánh, dựng đồ thị đường tâm, đi vào dọc tâm mỗi nhánh rồi phủ satin trên đường trở về. Đường tâm và từng bờ được làm mượt không co rút (lọc Taubin), lấy giới hạn bán kính dưới pixel và phân bố bước kim theo độ dài cung bờ ngoài (mục tiêu 0,20 mm mỗi nửa chu kỳ / 0,40 mm mỗi chu kỳ đầy đủ) để triệt tiêu khoảng hở ở khúc cua. Các mũi dồn quá sát ở bờ trong (`< 0,22 mm`) được rút ngắn vào trong theo nguyên lý Shortening. Một mạng liên thông tạo một đường kim, mỗi mắt đứng riêng. Thiết lập góc cố định hoặc ép loại mũi toàn mẫu có ưu tiên riêng.
3. Mở mép mảng phủ vào mặt nạ viền, giới hạn bởi bề rộng viền thật. Mức mở thử gồm 0,22 mm làm tròn theo pixel và một pixel để bù khoảng cách giữa hai đường bao rời rạc. Mảng lớn được nối tới mảng cùng chỉ qua một cầu ngắn tối đa 2 mm nếu toàn bộ phần thêm nằm dưới viền thêu sau. Đường qua nền hoặc qua một màu lộ trên mặt bị loại.
4. Phủ trước, thêu viền sau, cùng màu đi thành một lượt. Với mẫu này bộ lập kế hoạch giữ 5.549 điểm trong đường viền chính và 305 điểm quanh miệng/lá (tổng điểm toàn mẫu 7.735 trên PE và 7.729 trên Wilcom, dưới ngưỡng 10.000 điểm của bộ vẽ tự động). Các đoạn liên tiếp trong đường viền chính dài nhất 3,33 mm. Mô phỏng chưa đo được co rút, độ dày ở nút giao và số lần máy tự cắt chỉ.

## Làm mượt bờ viền, rút ngắn góc cua và so sánh độ dày viền satin (74 mm)

Ở bản trước (baseline), dù đã gom thành một đường viền chính, kết quả rà soát độc lập và đo trực tiếp trên `needle_path` cho thấy ba lỗi hình học gây cảm giác răng cưa và mảnh ở khúc cua:

1. **Hở bờ ngoài tại khúc cua:** phân bố bước đều 0,20 mm dọc đường tâm làm khoảng cách hai chân kim liên tiếp cùng bờ ngoài giãn rộng trên đoạn cong (`8,98% > 0,55 mm`, lớn nhất `0,94 mm`), tạo dạng răng lược ở đầu núm bình, đốt tay và tai.
2. **Dồn kim bờ trong:** bờ trong của khúc cua gấp bị nén sát xuống tối thiểu `0,007 mm` (`4,5% < 0,15 mm`), dễ cắt sợi vải và đóng cục chỉ trên cotton.
3. **Đoạn thắt hẹp và nhấp nhô pixel:** `18,3%` đoạn viền chính có bề rộng thực dưới `1,15 mm` (nhỏ nhất `0,78 mm`, `p10 = 1,07 mm`), kết hợp đường tâm bậc thang pixel và giới hạn bán kính lấy theo tọa độ nguyên làm độ nhám bờ trung bình đạt `0,073 mm` (`p95 = 0,161 mm`, `12,4%` góc bẻ bờ `> 30°`).

Bảng dưới đo trực tiếp bằng mm trên tọa độ `needle_path` thực tế (không thay đổi nét vẽ mô phỏng `0,30 mm`) trên cùng mẫu dê 74 mm cho 5 phương án (cả PE-DESIGN 11 và Wilcom e2 dùng chung chính xác hai đường kim viền này):

| Phương án trên viền chính (74 mm) | Điểm viền chính | Bề rộng p10 / TV / TB / p90 (mm) | Đoạn thắt <1,15 mm | Hở bờ ngoài >0,55 mm | Bờ trong nhỏ nhất (mm) | Độ nhám bờ TB / p95 (mm) | Góc bẻ bờ >30° | Đoạn >2,0 mm (rủi ro PE) | Nhịp tối đa (mm) | Khe miệng–núm (mm) |
|---|---:|---|---:|---:|---:|---|---:|---:|---:|---:|
| Baseline (bản trước) | 5.328 | 1,07 / 1,48 / 1,55 / 2,18 | 18,3% | 8,98% | 0,007 | 0,073 / 0,161 | 12,4% | 14,4% | 3,50 | 0,05 |
| Chỉ làm mượt + rút ngắn bờ trong | 5.541 | 1,09 / 1,54 / 1,58 / 2,18 | 15,4% | 0,00% | 0,221 | 0,019 / 0,047 | 0,9% | 13,2% | 3,33 | 0,12 |
| **Bản chọn: Mượt + rút ngắn + nâng thắt 1,25 mm** | **5.549** | **1,24 / 1,54 / 1,62 / 2,18** | **0,5%** | **0,00%** | **0,221** | **0,019 / 0,047** | **0,8%** | **13,1%** | **3,33** | **0,12** |
| Thử nghiệm: Nâng 1,30 + dày nhẹ có vuốt (+0,18 mm) | 5.570 | 1,30 / 1,70 / 1,72 / 2,19 | 0,4% | 0,00% | 0,220 | 0,020 / 0,047 | 1,0% | 14,0% | 3,33 | 0,05 |
| Thử nghiệm: Dày đồng đều (+0,35 mm, không vuốt) | 5.628 | 1,44 / 1,87 / 1,90 / 2,41 | 0,0% | 0,00% | 0,220 | 0,020 / 0,049 | 1,4% | 31,5% | 3,33 | 0,05 |

Trên đường viền mũi–miệng–lá (`305` điểm so với `292` điểm cũ, sàn chọn lọc `1,15 mm` có khóa khoảng hở): hở bờ ngoài `> 0,55 mm` giảm từ `3,61% → 0,00%`, bờ trong nhỏ nhất tăng từ `0,055 → 0,239 mm`, độ nhám bờ trung bình giảm từ `0,076 → 0,023 mm`, trung vị bề rộng tăng nhẹ `1,17 → 1,20 mm`, độ phủ chóp mũi giữ nguyên `97,2%`.

**Bảo vệ chi tiết và vỏ mặt nạ trên bản chọn:**
- **Mắt và má hồng:** giữ nguyên `100%` diện tích, không xâm lấn.
- **Khe hở và khoang nhỏ:** khóa khoảng hở cứng sau làm mượt (`min_gap = 0,95 mm`, `gap_frac = 0,16`) giữ khe giữa miệng và núm bình thoáng hơn bản cũ (`0,05 → 0,12 mm`), lòng núm bình mở `88,3%` (bản cũ `89,4%`), lòng lá xanh mở `75,0%` (bản cũ `80,4%`), khe khăn xanh bên trái mở `60,9%` (bản cũ `68,5%`).
- **Vỏ mặt nạ và khung thiết kế:** khoảng cách các điểm `needle_path` ra ngoài mặt nạ viền gốc giữ ở `p50 = 0,000 mm`, `p95 = 0,171 mm` (bản cũ `0,160 mm`), toàn bộ tọa độ kẹp chặt trong khung `74,00 × 89,61 mm` (`max |x| = 36,89/37,00 mm`, `max |y| = 44,70/44,80 mm`).
- **Thứ tự chỉ và số đối tượng:** giữ nguyên `6` khối màu liên tiếp, `10` nhóm vùng, `26` đối tượng trên PE-DESIGN 11 và `21` đối tượng trên Wilcom e2.

**Căn cứ theo tài liệu chính thức Brother / Wilcom và quyết định tách bù co vải:**
- **Wilcom** dùng *Satin Auto Spacing* để giữ mật độ đều theo bề rộng, *Stitch Shortening* để rút ngắn mũi ở bờ trong khúc cua tránh dồn kim, *Edit → Smooth Curves* để giảm gấp khúc nút, và *Pull Compensation / Double-sided Pull Comp* (thường `0,20–0,40 mm` tùy độ giãn vải) làm bước hiệu chỉnh theo chất liệu.
- **Brother PE-DESIGN 11** cung cấp *Zigzag width*, *Density* và *Pull compensation* trong *Sewing Attributes* (kèm *Fabric Selector*), trong đó hãng khuyến nghị chỉ điều chỉnh *Pull compensation* sau khi thêu thử mẫu vải thật.
- Vì vậy bản mặc định ưu tiên **làm mượt Taubin + bước cung bờ ngoài + rút ngắn bờ trong + nâng chọn lọc đoạn thắt `< 1,15 mm` lên sàn `1,25 mm`** (giữ tỷ lệ đoạn `> 2,0 mm` giảm xuống `13,1%` thay vì phình lên `31,5%` như phương án tăng dày `+0,35 mm`), và để phần bù co vải cho bước hiệu chỉnh sau khi thêu mẫu cotton. Nếu sau khi duyệt ảnh người dùng vẫn muốn viền đậm hơn nữa về mặt thị giác, phương án thử nghiệm `+0,18 mm` có vuốt ngưỡng là bước tăng dự phòng gần nhất (`trung vị 1,70 mm`, đoạn `> 2,0 mm` ở mức `14,0%`).

**Giới hạn còn lại cần theo dõi:**
1. **Bước chạy Running Stitch trên PE-DESIGN 11:** vì đường viền nhiều nhánh đang vẽ qua `Open Straight Line → Running Stitch`, `13,1%` đoạn ngang satin vẫn dài hơn `2,0 mm` (tối đa `3,33 mm`). Khi chạy thật trên PE-DESIGN 11 cần tăng *Run Pitch* lớn hơn `3,5 mm` (hoặc thử *Manual Punch*) để phần mềm không tự chia đôi mũi satin.
2. **Chỉnh sửa tham số trên Wilcom e2:** đường `Manual → Single stitch` giữ đúng toàn bộ tọa độ làm mượt và rút ngắn bờ trong, nhưng không tự tái sinh mật độ nếu người dùng kéo đổi tỷ lệ sau khi vẽ; cần đối chiếu thêm với `Input A/B/C + Branching` trên bản cài Windows.
3. **Độ nổi, co rút vải và cắt chỉ:** `5,7%` số mũi viền chính được rút ngắn bờ trong và sàn `1,25 mm` mới được kiểm chứng hình học trên kế hoạch; vẫn cần thêu mẫu thật trên cotton dệt thoi để chốt mức bù co cuối cùng và đếm trims thực tế.

## Duyệt satin theo chi tiết ở khổ 74 mm

| Chi tiết | Quyết định trong kế hoạch hai đích | Căn cứ hình học |
|---|---|---|
| Hai mắt | Hai vùng satin đặc, mũi gần ngang | Mỗi mắt rộng khoảng 5,8 mm và cao 6,6–6,8 mm. Hai mắt cách nhau qua màu kem. |
| Hai má hồng | Satin theo chiều ngắn, gần dọc | Mỗi má khoảng 7,7 × 5,1 mm. Đổi hướng sẽ làm đoạn chỉ dài hơn. Phần hồng trong tai cũng có thể phủ satin ngang bề ngắn. |
| Chóp mũi | Satin đặc theo bề ngắn rồi nối sang miệng | Phần đặc khoảng 6,4 × 3,0 mm. Bản cũ cho các chân mũi tỏa từ đường tâm ở đầu nét. Bản mới xác định cổ hẹp và phủ hai nửa chóp về cổ. |
| Miệng và viền lá | Satin đổi hướng theo nét | Giữ khoảng xanh bên trong lá. Chóp mũi, miệng và viền lá dùng chung một đường liên tục. Phần xanh bên trong lá dùng tatami trong bản này. |
| Viền thân, đầu và tai | Satin theo hai bờ | Làm mượt độ rộng mỗi bờ riêng, đo giao điểm ở tọa độ dưới pixel. Giới hạn độ vươn tại nút giao theo độ dày tại chỗ để chân mũi bớt xòe. |
| Hai sừng và hai móng trước nhỏ | Satin | Các nhịp ngang bề ngắn ước tính khoảng 5–7 mm ở khổ này. Hai móng chân dưới lớn dùng tatami. |
| Đầu, thân, phần chính của bình và khăn | Tatami ở mảng lớn | Mảng kem phụ có đoạn cắt theo hướng satin cũ khoảng 7,6 mm. Với ảnh cần gom mạnh, kiểm tra lại đoạn liên tục dài nhất trên mặt nạ theo đúng góc trước khi duyệt satin, dùng 7 mm làm ngưỡng thiết kế thử. |

Phép đo chóp mũi dùng cùng mặt nạ artwork cho các bản, bỏ dải biên ngoài khoảng 0,04 mm, vẽ từng đoạn kim với nét giả định 0,30 mm và đếm tỷ lệ diện tích có chỉ. Tỷ lệ tăng từ 68,3% lên 96,8% (đo trên mặt nạ đầy đủ ở đợt làm mượt đạt 97,2% và giữ nguyên ở bản chọn). Nhịp dài nhất trên viền chính giảm từ 6,59 mm xuống 3,50 mm ở bản baseline trước làm mượt và xuống 3,33 mm ở bản chọn hiện tại. Ảnh duyệt có phóng to trước–sau ở cùng tỷ lệ. Độ nổi, ánh chỉ, hở nền sau co vải và các mũi phụ do PE sinh thêm cần thêu thử để kết luận.

## Công cụ theo phiên bản

| Bản phần mềm | Công cụ và quyết định cho vùng tối giản |
|---|---|
| Wilcom EmbroideryStudio e2, đích hiện tại | Bảng tính năng theo level liệt kê Input A/B/C, Manual và Complex Fill. Bộ vẽ dùng Complex Fill cho vùng có lỗ và dùng Manual để đặt đường kim của mạng viền theo thứ tự đã tính. Khi cần giữ cột satin chỉnh sửa được, thử Input C cho viền đều, Input A/B cho đoạn biến thiên và Branching trên đúng level. Xác nhận công cụ từ About và màn hình xưởng. [Ma trận e2](https://www.corel.com/content/pdf/wilcom/Wilcom_e2_Product_Comparison_EN.pdf) · [Wilcom hướng dẫn Branching trên dòng e2/e3](https://help.wilcom.com/portal/en/kb/wilcom-international/embroiderystudio/general/faq-for-legacy-es-e2-e3/articles/reducing-the-number-of-trims-for-lettering-30-10-2023) |
| Wilcom e3 | Hãng mô tả Branching để đặt đầu vào/ra và giảm cắt chỉ trên chữ. Với mạng viền con dê, cần chạy thử cột chạm nhau, vòng kín và ngã ba trước khi áp dụng cùng cách nối. [Hướng dẫn e2/e3](https://help.wilcom.com/portal/en/kb/wilcom-international/embroiderystudio/general/faq-for-legacy-es-e2-e3/articles/reducing-the-number-of-trims-for-lettering-30-10-2023) |
| Wilcom e4.x | Thử Continuous Input trên Column A để giữ nhiều đoạn trong một đối tượng. Dùng Column C cho viền đều và Complex Fill cho mảng lớn có lỗ. [Preset và Continuous Input](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/Setup/settings/Digitizing_presets.htm) · [Định nghĩa công cụ](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/glossary/glossary.htm) |
| Wilcom Digital Edition | Thử Arrange → Branching, nhập điểm đầu/cuối và kiểm bằng mô phỏng. Closest Join chỉ đổi điểm nối trong phạm vi công cụ hỗ trợ. [Branching](https://docs.wilcom.com/embroiderystudio/26/en/OnlineHelp/Quality/connectors/Apply_automatic_branching.htm) · [Giới hạn Closest Join](https://docs.wilcom.com/embroiderystudio/26/en/OnlineHelp/Quality/connectors/Closest_join_limitations.htm) |
| Wilcom 2025 | Bản phát hành thay đổi cách tái tạo nhóm Branching, có sửa lỗi hở satin. Nghiệm thu cả trước và sau khi mở lại EMB và regenerate. [Ghi chú phát hành, trang 30](https://docs.wilcom.com/embroiderystudio/27/en/downloads/ReleaseNotes.pdf#page=30) |
| Wilcom 2026 | Khả năng Branching phụ thuộc edition. Đối chiếu quyền tính năng, thử bù co riêng từng bên tại chỗ tiếp giáp. [Ma trận edition](https://docs.wilcom.com/embroiderystudio/28/en/OnlineHelp/Release/product_comparison/product_comparison-1.htm) · [Bù co hai bên](https://docs.wilcom.com/embroiderystudio/28/en/OnlineHelp/Release/rn-28-notes/rn-28-notes-14.htm) |
| Brother PE-DESIGN 11, đích hiện tại | Line Zigzag dành cho đường, Region Satin dành cho vùng. Manual Punch tạo nhiều hướng phủ. Bộ vẽ hiện biểu diễn viền phân nhánh bằng một Open Straight Line qua lần lượt các điểm hai bờ với Running Stitch. PE có thể chia nhỏ đoạn dài theo thuộc tính Line. Với mảng có lỗ, bộ vẽ tách thành đa giác kín. Để giảm tiếp sáu đối tượng kem, thử Set Hole Sewing và so vị trí các lỗ sau khi lưu lại. Brother ghi rằng vùng đã áp dụng Hole Sewing có hạn chế thêm đường hướng mũi. [Sew types](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11_EN/pages/04_2106044.html) · [Manual Punch và hướng mũi](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11_EN/pages/04_1869360.html) · [Sewing Order](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11_EN/pages/04_1827935.html) |
| PE-DESIGN 10 | Block Manual Punch chỉnh như outline, hỗ trợ Remove Overlap/Merge và Set Hole Sewing. Thử gộp mảng cùng màu trước, giữ lỗ riêng, kiểm đầu/cuối ở Sewing Order. [Tính năng PE 10](https://support.brother.com/g/b/sp/faqend.aspx?c=vn&faqid=faqh00100052_000&lang=en&prod=hf_design10eas) |
| PE-DESIGN NEXT, PLUS, Lite | NEXT có Manual Punch. PLUS và Lite thiếu công cụ này trong bảng so sánh của Brother. Cần profile riêng cho từng edition. [Bảng so sánh của Brother](https://support.brother.com/g/b/faqend.aspx?c=gb&faqid=faqh00000594_000&lang=en&pfs=1&prod=hf_designliteeuk) |
| Wilcom e1 và cũ hơn, PE 8 trở về trước, PLUS2 | Chưa xác minh chuỗi thao tác giảm vùng trên các bản này. Khi mở rộng, ghi đúng product/edition/build, lấy manual đúng bản và tái chạy mẫu vòng, nhánh chữ T và hai đảo. [Danh mục Brother](https://support.brother.com/g/b/sp/productseries.aspx?c=us&lang=en&pcatid=36) · [Danh mục hỗ trợ Wilcom](https://help.wilcom.com/portal/en/kb/wilcom-international/embroiderystudio/general/how-to/articles/wilcom-technical-support-policy) |

## Xuất file máy thực tế (Brother PES v6) và kiểm chứng đọc lại đa mẫu

Để đóng khoảng trống giữa bản xem trước JSON và file máy thêu thật mà không cần adapter chỉ dùng cho test, sản phẩm đã bổ sung module [pes_export.py](../pes_export.py) và cờ CLI `--export-pes <duong-dan.pes>` trong [ve_theu.py](../ve_theu.py). Đường xuất này nhận trực tiếp danh sách `Shape` do `create_shapes()` sinh ra cho cả hai đích `pe-design` và `wilcom`:

- **Định dạng và đơn vị:** xuất chuẩn **Brother PES v6** (`#PES0060`) bằng `pyembroidery.write_pes(..., {"version": 6})`, lưu chính xác màu chỉ RGB 24-bit (khắc phục lỗi PES v1 lượng tử hóa bảng 64 màu PEC khiến màu kem `#FCEDD6` bị lệch sang hồng nhạt `#FDD9DE`), tọa độ đơn vị `0,1 mm`.
- **Sinh lệnh mũi theo từng loại đối tượng:** `needle_path` xuất nguyên tọa độ viền đã làm mượt và rút ngắn bờ trong; `SATIN` phủ ngang theo `shape.angle` có lót tâm; `TATAMI` cắt quét chính xác đa giác trừ mọi lỗ theo **lưới hàng thẳng hàng toàn cục** (`k × 0,40 mm`) để các mảnh `pe_polygons` giáp mí không tạo khe hở, nối hành trình bên trong vùng phủ khi tránh được lỗ và chặn tuyệt đối mọi mũi vượt `6,8 mm`; `RUN` chia bước `1,9 mm`.
- **Phân định rõ phạm vi đã kiểm chứng cục bộ so với Windows-only:**
  - *Đã kiểm chứng cục bộ trên macOS bằng đường sản phẩm thật:* kế hoạch JSON (`ve_theu.py --plan`), file máy `.PES` v6 (`ve_theu.py --export-pes`) và giải mã ngược bằng `pyembroidery.read_pes()` (đối chiếu phủ, lỗ, màu RGB/thứ tự, jumps, trims, tọa độ viền và kích thước mm).
  - *Vẫn thuộc phạm vi Windows-only (chưa chạy xác minh cục bộ trên macOS):* điều khiển chuột giao diện desktop Windows (`windows_apps.py` trên PE-DESIGN 11 / Wilcom e2), sinh/tái tạo `.EMB` nội sinh trong Wilcom và thêu mẫu thật trên vải cotton.

### Kết quả kiểm chứng đọc lại `.PES` trên bộ 11 mẫu sạch rò rỉ (ngoài huấn luyện)

Chạy đầy đủ cả hai đích `pe-design` và `wilcom` qua `ve_theu.py --plan` và `ve_theu.py --export-pes`, mở lại từng file `.PES` bằng `pyembroidery.read_pes()`, và tách rõ hai mẫu số: **IoU-vs-Kế hoạch** (`PES` so với hình học `--plan`) và **IoU-vs-Ảnh gốc / độ phủ ảnh gốc** (`PES` so với mặt nạ artwork nguồn — giải trình rõ chênh lệch `0,95` so với `0,572` ở lượt đầu trên `ref_sfd_logo` trước khi sửa gộp gradient và nâng chữ satin). Khi xuất `--export-pes`, PE-DESIGN không kế thừa bước tách lỗ chỉ phục vụ vẽ chuột GUI, nên file `.PES` giữa PE và Wilcom đồng nhất về số mũi và số trim. Ảnh đối chiếu 3 cột lưu tại artifact `bang-kiem-chung-pes-da-mau.png`:

| Mẫu sạch rò rỉ (khổ mm) | Nhóm | Màu → Khối (`CC`) | Đối tượng (`PE/Wil`) | Kích thước PES (mm) | Mũi / Trim / `z0` | Max mũi (mm) | IoU-Plan | **IoU-Ảnh gốc (Phủ gốc)** | Tràn ngoài | Rò lỗ |
|---|---|---:|---:|---|---:|---:|---:|---|---:|---:|
| `ctrl_goat_74mm` (74) | Đối chứng | 6 → 6 (`5`) | 26 / 21 | 73,8×89,4 | 10.440 / 67 / `0` | 6,63 | 0,976 | **0,982 (99,9%)** | 1,7% | 0,0% |
| `ref_inkstitch_logo` (94,6) | Tham chiếu ngoài | 4 → 4 (`3`) | 24 / 13 | 94,4×85,2 | 7.556 / 67 / `0` | 6,80 | 0,987 | **0,988 (99,7%)** | 0,9% | 0,0% |
| `ref_sfd_logo` (100) | Tham chiếu ngoài | 6 → 6 (`5`) | 31 / 30 | 98,6×24,2 | 2.612 / 31 / `0` | 6,71 | 0,848 | **0,839 (96,2%)** | 13,2% | 0,0% |
| `ref_embryoid_star` (52) | Tham chiếu ngoài | 1 → 1 (`0`) | 1 / 1 | 51,7×50,3 | 1.107 / 7 / `0` | 4,18 | 0,967 | **0,968 (99,9%)** | 3,1% | 0,0% |
| `stress_cc0_owl` (80) | Web CC0 | 5 → 5 (`4`) | 12 / 11 | 79,7×60,4 | 3.796 / 35 / `0` | 5,64 | 0,982 | **0,979 (99,3%)** | 1,4% | 0,0% |
| `stress_cc0_butterfly` (85) | Web CC0 | 9 → 9 (`8`) | 22 / 20 | 84,9×51,0 | 2.591 / 37 / `0` | 5,51 | 0,977 | **0,976 (99,6%)** | 2,0% | 0,0% |
| `stress_cc0_deer_shield` (80) | Web CC0 | 1 → 1 (`0`) | 3 / 1 | 79,5×85,5 | 3.676 / 25 / `0` | 4,20 | 0,971 | **0,969 (99,9%)** | 3,0% | 0,0% |
| `stress_cc0_tulip_leaf` (90) | Web CC0 (nét `RUN`) | 1 → 1 (`0`) | 1 / 1 | 89,4×99,8 | 2.575 / **0** / `0` | 1,97 | 0,870 | **0,625 (88,7%)** | 32,1% | 0,0% |
| `stress_cc0_emblem_stars` (90) | Web CC0 (sao nhọn) | 2 → 2 (`1`) | 6 / 6 | 89,6×27,2 | 2.935 / 10 / `0` | 4,10 | 0,941 | **0,940 (100,0%)** | 5,9% | 0,0% |
| `stress_fixture_vidu` (85) | Fixture cục bộ | 3 → 3 (`2`) | 4 / 3 | 84,3×56,1 | 1.915 / 5 / `0` | 4,32 | 0,973 | **0,964 (98,5%)** | 2,1% | 0,0% |
| `stress_fixture_texture` (70) | Fixture cục bộ | 4 → 4 (`3`) | 9 / 6 | 69,8×57,0 | 2.715 / 13 / `0` | 5,71 | 0,988 | **0,988 (99,9%)** | 1,1% | 0,0% |

**Đối chiếu trước–sau khi xử lý các lỗi từ kiểm định độc lập:**
- **Gom khối màu toàn cục (`11/11` mẫu `khối == màu`, `0` đổi chỉ thừa):** `ref_sfd_logo` giảm từ `40 → 6` khối (`39 → 5` lần đổi chỉ); `cc0_butterfly` giảm `15 → 9` khối (`14 → 8`); `inkstitch_logo` giảm `6 → 4`; `cc0_owl` giảm `6 → 5`.
- **Chữ gradient `ref_sfd_logo`:** gộp dải gradient đơn sắc kết hợp nâng nét đặc `typical ≥ 0,70 mm, wide ≥ 1,15 mm` từ `RUN` sang cột `SATIN` có hướng giúp **IoU-Ảnh gốc tăng từ `0,572 → 0,839`**, độ phủ ảnh gốc tăng **`58,6% → 96,2%`**, trims giảm `89 → 31`, mũi `< 0,3 mm` giảm `24,0% → 0,9%`.
- **Nối mạch `RUN` (`cc0_tulip_leaf`):** giảm từ `294` đối tượng / `284` trims / `4.260,7 mm` nhảy chỉ xuống còn **`1` đường liên tục / `0` trim / `0,0 mm` nhảy chỉ**, mũi `< 0,3 mm` giảm `23,7% → 2,7%`.
- **Xuất PES v6 & bảo vệ đầu nhọn:** `0` mũi `0,0 mm` trùng tọa độ trên `11/11` mẫu; bỏ đường nối nội bộ dài trên `vi_du.svg` (giới hạn `≤ 4,0 mm`); `cc0_emblem_stars` giảm tràn ngoài từ `12,4% → 5,9%` và tăng `IoU-Ảnh gốc` từ `0,876 → 0,940`.

**Kiểm tra riêng thuộc họ dữ liệu huấn luyện / giới hạn thực tế (không gộp vào tập holdout sạch):**
- *Mẫu cùng họ `mau_theu_geneva` (`bus-twemoji`, `butterfly-twemoji`):* chỉ dùng làm kiểm tra cận miền (`training-adjacent`), đạt `IoU-Plan 0,97–0,98`, `0,0%` rò lỗ, đúng màu RGB.
- *Giới hạn tái lập cần ghi nhận:* (1) ảnh chụp/mô phỏng thêu 3D nổi sợi như `CUTE133.PNG` (không phải artwork phẳng) làm vỡ phân vùng (`150` vùng, `826` trim, `10,9%` rò lỗ so với `CUTE133.PES` gốc `5` màu / `3` trim); (2) trên `ref_inkstitch_logo`, vùng nền trắng kín `#FFFFFF` bên trong vòng khung vẫn được phủ (`~59%` mũi) vì chế độ tự động không coi vùng kín màu trắng là nền trong suốt trừ khi tách nền thủ công; (3) trên `cc0_tulip_leaf`, nét vẽ gốc mỏng hơn nét chỉ thực `0,30 mm` nên `IoU-Ảnh gốc = 0,625` với `bleed = 32,1%` là giới hạn vật lý của sợi chỉ 40wt; (4) `ref_sfd_logo` còn `4` viền chống răng cưa mảnh màu cam–nâu nhỏ (`< 1,1 mm²`) và `bleed = 13,2%` ở mép chữ satin cao `7–8 mm`.

## Huấn luyện, kiểm toán rò rỉ nhóm và chọn mô hình

Kiểm toán lại `train_pes.py` và `models/loai-mui.json.gz` phát hiện hai lỗ hổng ở báo cáo trước:
1. **Rò rỉ in-sample trên Geneva ở bản báo cáo trước:** tệp `models/loai-mui.json.gz` cũ đã được huấn luyện trên đủ **407 file PES (3.625 vùng, gồm cả 84 mẫu Geneva)** trong khi `models/bao-cao-train.txt` vẫn ghi số liệu cũ `323` file. Do đó điểm `0,96311` khi chấm mô hình lưu sẵn trên Geneva thực chất là chấm trên chính dữ liệu đã học.
2. **Rò rỉ 11 họ biến thể giữa train và test:** `group_designs` cũ tạo `387` nhóm, chưa gộp hậu tố `-hatch`/`-inkstitch`/`-simple`, các bản đánh số cùng thiết kế (`conngua` 7 bản, `BE02..BE37`, `Panda/panda2`, `dinosaurio 2/3`), hình bóng lật gương (`FlipIoU ≥ 0,97`) và chữ ký đặc trưng vùng trùng lặp. Sau khi siết trong `train_pes.py`, tập dữ liệu gom sạch còn **359 nhóm độc lập** (`269` train / `90` kiểm tra ở phép chia giữ lại).

Bảng so sánh kiểm tra chéo **5 lượt GroupKFold hoàn toàn không rò rỉ** trung bình trên **3 seed (`42, 101, 2026`)** với đủ 407 file PES (3.625 vùng: `RUN 196, SATIN 2.313, TATAMI 1.116`):

| Ứng viên mô hình | Local CV5 (3 seed) | Geneva CV5 (3 seed) | Tổng CV5 (3 seed) | F1 từng lớp (RUN / SATIN / TATAMI) |
|---|---:|---:|---:|---|
| Baseline cũ (`RF 100, sâu 9, lá 3, w=0,50`) | 0,95670 ±0,0006 | 0,94199 ±0,0013 | 0,95578 ±0,0003 | 0,9940 / 0,9567 / 0,9166 |
| `RF 150, sâu 10, lá 2, w=0,75` | 0,95772 ±0,0011 | 0,94607 ±0,0001 | 0,95534 ±0,0008 | 0,9949 / 0,9562 / 0,9149 |
| `RF 150, sâu 11, lá 2, w=0,75` | 0,95632 ±0,0003 | 0,94607 ±0,0010 | 0,95554 ±0,0004 | 0,9949 / 0,9566 / 0,9152 |
| `RF 200, sâu 11, lá 2, w=0,75` | 0,95614 ±0,0004 | 0,94522 ±0,0016 | 0,95606 ±0,0004 | 0,9949 / 0,9571 / 0,9162 |
| **`RF 150, sâu 10, lá 3, w=0,75` (đã chọn lưu)** | **0,95708 ±0,0007** | **0,94576 ±0,0006** | **0,95607 ±0,0011** | **0,9940 / 0,9571 / 0,9170** |
| `RF 150, sâu 11, lá 3, w=1,00` | 0,95474 ±0,0019 | 0,94569 ±0,0006 | 0,95544 ±0,0010 | 0,9932 / 0,9568 / 0,9163 |

Đã huấn luyện và lưu mô hình thắng **`RF 150, sâu 10, lá 3, w_geneva=0,75`** vào `models/loai-mui.json.gz` cùng báo cáo mới tại `models/bao-cao-train.txt` (`Macro F1 = 0,951` trên 90 nhóm giữ lại / 989 vùng sạch rò rỉ). Kiểm tra đối chiếu kế hoạch cuối cùng xác nhận mô hình mới giữ nguyên 100% quyết định mũi trên mẫu dê 74 mm, `inkstitch_logo`, `cc0_owl_bored` và `mau_co_texture`, đồng thời chuyển một dải cánh mảnh của `cc0_butterfly` sang `SATIN` hợp lý hơn.

## Kế hoạch nghiệm thu

| Công việc | Phép kiểm | Trạng thái |
|---|---|---|
| Đo tách vùng và thứ tự | Chạy cùng PNG 74 mm cho cả hai đích. Đếm đối tượng, khối màu, đường viền và giữ mắt/má/lá. | Có ảnh và số đo để duyệt |
| Xuất & đọc lại file `.PES` v6 | Chạy `ve_theu.py --export-pes` trên 14 mẫu (cục bộ + web) cho cả PE và Wilcom, mở lại bằng `pyembroidery.read_pes()`, đối chiếu phủ/lỗ/màu/nhịp/tọa độ viền. | Hoàn tất cục bộ (57/57 test đạt) |
| Kiểm toán rò rỉ & huấn luyện lại | Siết `group_designs` (387 → 359 nhóm), đánh giá đa-seed không rò rỉ và cập nhật `models/loai-mui.json.gz`. | Hoàn tất |
| Duyệt hình & file `.PES` mẫu | Xem `duyet-duong-theu.png`, `bang-kiem-chung-pes-da-mau.png` và mở thử `mau-de-74mm-pe.pes` / `mau-de-74mm-wilcom.pes`. | Chờ người dùng duyệt |
| PE-DESIGN 11 trên Windows | So đường zigzag đã lập với Manual Punch chỉnh được hướng và mở thử `.PES` v6 đã xuất. Ghi số đối tượng, điểm kim chèn thêm, jumps/trims trong Sewing Order và Stitch Simulator. | Chờ thử bản cài Windows |
| Wilcom e2 trên Windows | Kiểm Manual với Input A/B/C + Branching trên cùng mạng viền và đối chiếu mở file `.PES` v6. Ghi level/build, mật độ nút giao, trims và đường đi sau khi regenerate `.EMB`. | Chờ thử bản cài Windows |
| Thêu mẫu cotton | Cố định khổ, chỉ, kim và lớp ổn định. Đối chiếu mép viền ở cằm, bình, chân. Ghi chiều dài đoạn hở và độ lệch lớn nhất theo mm, hiệu chỉnh bù co theo vải thật. | Chờ thêu mẫu |

Từ gốc repo, có thể chạy lại kế hoạch JSON hoặc xuất thẳng file máy Brother PES v6 trên cả Mac và Windows:

```sh
python ve_theu.py mau-de.png --width-mm 74 --app pe-design --plan
python ve_theu.py mau-de.png --width-mm 74 --app wilcom --plan
python ve_theu.py mau-de.png --width-mm 74 --app pe-design --export-pes mau-de-pe.pes
python ve_theu.py mau-de.png --width-mm 74 --app wilcom --export-pes mau-de-wilcom.pes
```
