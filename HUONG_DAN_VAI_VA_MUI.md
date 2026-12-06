# Chọn mũi và thông số thêu theo vải

Dùng bảng này để chuẩn bị mẫu thử với chỉ polyester 40 wt và artwork logo phẳng. WinForms dùng **Tatami thử** làm khoảng cách hàng phủ khi vẽ bằng PES hoặc xuất file PES. Madeira nêu mốc 0,40 mm cho **Satin** với Polyneon 40 và lưu ý vải có thể làm thay đổi thông số phù hợp. Wilcom mô tả cách điều chỉnh theo từng nhóm vải. [Bảng mật độ Madeira](https://www.madeirausa.com/resources/stitch-density-guide/) · [Auto Fabrics của Wilcom](https://docs.wilcom.com/embroiderystudio/28/en/OnlineHelp/Digitizing/properties/properties-9.htm)

## Hiểu các thông số

- **Tatami / Fill Stitch** dùng cho mảng rộng. Khoảng cách hàng nhỏ hơn làm mũi phủ dày hơn. Chiều dài mũi trong một hàng là giá trị riêng. [Tatami density](https://docs.wilcom.com/embroiderystudio/27/en/OnlineHelp/Digitizing/stitches/stitches-14.htm)
- **Satin** dùng cho cột, chữ và viền tương đối hẹp. Mũi bắc ngang cột, đổi hướng dần khi cột cong. Ưu tiên Auto Spacing hoặc thiết lập satin đã duyệt. Nếu nhịp bắc ngang quá dài, thử chia cột, dùng Auto Split trên Wilcom nếu có hoặc chuyển mảng rộng sang Tatami. [Các loại mũi của Wilcom](https://docs.wilcom.com/embroiderystudio/27/en/OnlineHelp/glossary/glossary.htm) · [Chia mũi satin dài](https://docs.wilcom.com/embroiderystudio/27/en/OnlineHelp/Quality/quality/quality-17.htm)
- **Run** chạy dọc nét hoặc đường nối. Dùng ô chiều dài mũi, gọi là Run pitch trong PE-DESIGN. Thử rút ngắn ở đường cong gắt khi thấy đường cong bị gãy. [Run và độ dài biến thiên](https://docs.wilcom.com/embroiderystudio/27/en/OnlineHelp/glossary/glossary.htm) · [Line sewing attributes của Brother](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11_EN/pages/16_1293378.html)
- **Hướng phủ** nói về hướng sợi phủ trong vùng. Trong hình xem trước, 0° là ngang và 90° là dọc. Tatami có thể thử 45° và 135° trên cùng một swatch. Đây là hai hướng đối chiếu, còn góc chọn sau cùng dựa vào hình dáng, độ co kéo và độ khớp với vùng kề. Brother cho chỉnh hướng trong **Direction** của **Sewing Attributes** cho các mũi phủ tương ứng. [Hướng mũi trong PE-DESIGN](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11_EN/pages/04_1869360.html) · [Góc và hiệu ứng kéo đẩy của Wilcom](https://docs.wilcom.com/embroiderystudio/27/en/OnlineHelp/glossary/glossary.htm)
- **Underlay** là mũi lót bên dưới mũi phủ. **Backing** là vật liệu ổn định đặt dưới vải. **Topping** đặt trên bề mặt, hữu ích khi bề mặt có lông hoặc vòng sợi. Với cột hẹp cỡ 2–3 mm, Center Run là một lựa chọn thử. Mảng lớn có thể cần Edge Run kết hợp lớp Zigzag hoặc Tatami lót. [Run underlay của Wilcom](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/Quality/underlays/Run_stitch_underlay_settings.htm) · [Backing và topping của Madeira](https://www.madeirausa.com/resources/embroidery-backing.aspx)
- **Pull compensation** bù phần bị kéo vào ở hai cạnh mũi. Chỉ tăng khi mẫu thêu cho thấy thiếu bề rộng hoặc hở mép ở hướng bị kéo. Wilcom khuyến nghị phối hợp khoảng cách hàng, bù co và lớp lót theo hình và vải. [Bù độ co theo vải](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/Quality/underlays/Compensating_for_fabric_stretch.htm) · [Underlay và Pull Compensation](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/Quality/underlays/Underlay_Pull_Compensation.htm)

## Mũi lót trong file PES

- Mảng Tatami từ 65 mm² có đủ phần lõi rộng được lót bằng các hàng thưa cách nhau 2,8 mm. Đường lót chạy vuông góc hướng phủ, lùi khoảng 0,8 mm trở lên từ mép và tránh lỗ trong mảng. Lớp lót dùng cùng màu chỉ và được thêu trước lớp phủ của vùng.
- **Loại vải** chỉnh khoảng cách hàng phủ. Lớp lót có khoảng cách hàng riêng. Với mẫu thực tế, kiểm tra độ giữ vải và bù co bằng swatch trên đúng vải và lớp ổn định.
- Khoảng chồng mép màu tự động khi lập kế hoạch PES xấp xỉ 0,38 mm ở ảnh đủ phân giải. Khoảng này được giới hạn trong phần có màu thêu kề bên và giữ vùng hở thật của artwork.

### Kiểm tra thứ tự phủ thân

1. Trong **PE-DESIGN 11 → Layout & Editing**, mở PES rồi tua **Stitch Simulator** tới màu của thân. Các hàng lót thưa xuất hiện trước. Tiếp tục tua đến khi mũi phủ bắt đầu.
2. Theo dõi mép của phần đã phủ qua ít nhất hai vị trí trong mô phỏng. Một lượt phủ liền tiến dần theo một hướng, chẳng hạn từ phải sang trái. Mảng có lỗ hở thật hoặc các phần rời cần được kiểm tra riêng ở chỗ nối.
3. Ở mẫu nhân vật xanh cao **70,1 mm** đã số hóa lại, mũi phủ thân chạy từ phải sang trái với **1.753 mũi liên tục**. Mũi lót chạy trước. Mắt, má và bóng đậm được thêu sau thân, nên các vùng được che có thể dùng chung một lượt phủ. Giữ lỗ hở thật và kiểm tra độ dày ở chỗ chồng lớp khi thêu thử.
4. Ở khổ nhỏ, ưu tiên Satin cho mắt, mũi và đường miệng có đủ bề rộng. Chi tiết cực mảnh cần kiểm tra cự ly kim và hình dạng sau khi phóng to. Kiểm tra cả thứ tự màu và mép tiếp giáp khi mở lại PES.

## Sáu preset thử đầu tiên

| Vải | Tatami thử | Mũi, hướng và lớp lót để bắt đầu | Dấu hiệu cần xem trên mẫu thêu |
|---|---:|---|---|
| Cotton dệt thoi | **0,40 mm** | Tatami cho nền, Satin cho chữ hẹp, Run cho nét. Thử hướng chéo cho nền. Dùng lót theo bề rộng, bắt đầu nhẹ nếu vải ổn định. | Nhăn quanh mảng, hở giữa viền và nền, hoặc lớp lót lộ ở mép. |
| Polo / piqué | **0,45 mm** | Tatami cho nền, Satin cho chữ. Thử lót viền cho mảng và thêm zigzag nếu bề mặt dệt tổ ong làm mũi chìm. Bắt đầu với cut-away phù hợp trọng lượng áo. | Nét bị chìm, biên co vào và độ rõ khi áo được mặc. |
| Jersey / thun co giãn | **0,45 mm** | Tatami thoáng cho mảng, Satin cho cột hẹp. Thử hai hướng so với trục co giãn của vải. Dùng cut-away mềm và kiểm tra lớp lót hoặc bù co trước khi tăng mật độ. | Vải gợn sau tháo khung hoặc hình biến dạng khi thả vải về tự nhiên. |
| Denim / twill dày | **0,45 mm** | Tatami thoáng cho mảng, Satin hoặc Run cho chi tiết. Thử hướng chéo nếu cần phân biệt với vân twill. Hạn chế nhiều lớp phủ và lót đè lên đường may dày. | Mảng cứng, chỉ đứt, vết kim dồn hoặc lỗi qua nhiều lớp vải. |
| Fleece / nỉ lông | **0,50 mm** | Thử Tatami với lớp lót đủ đỡ mặt, Satin cho nét rộng vừa, cut-away và topping tan trong nước. Chọn góc theo mảng rồi xem mũi sau khi bỏ topping. | Chỉ chìm vào lông hoặc mép phủ trông răng cưa. |
| Terry / khăn bông | **0,50 mm** | Ưu tiên mảng rõ, Satin cho chữ đủ bề rộng. Thử topping tan trong nước và lớp đè lông nhẹ nếu vòng sợi xuyên lên mặt. Chọn góc sau khi kiểm tra độ phủ thực tế. | Vòng sợi xuyên qua, chữ nhỏ bị nuốt hoặc khăn quá cứng quanh mẫu. |

Hướng dẫn về lót, mật độ tương đối và đệm vải dựa trên nguyên tắc của nhà cung cấp. Với vải nỉ, khăn, lụa mỏng, nylon và nón có kết cấu khác nhau, dùng mẫu swatch riêng trước khi nhân rộng. Lụa, nylon và nón chưa có preset số trong app xem trước. [Wilcom Auto Fabrics](https://docs.wilcom.com/embroiderystudio/28/en/OnlineHelp/Digitizing/properties/properties-9.htm) · [Chọn backing và topping theo vải của Madeira](https://www.madeirausa.com/e-zee-backing-and-topping-guide/) · [Lớp đè lông trong Wilcom](https://docs.wilcom.com/be-embroiderystudio/27/en/OnlineHelp2/Quality/stabilizing/stabilizing-14.htm)

## Thử và duyệt preset

1. Dùng một mẫu thử gồm mảng phủ, chữ có lỗ, cột satin và đường run. Giữ cùng khổ, cùng cách căng khung, cùng chỉ và kim giữa các lượt.
2. Thử khoảng cách trong bảng và thử thêm một bước thoáng hơn. Nếu cần kiểm tra hướng, đổi hướng ở lượt riêng để biết thay đổi nào tạo khác biệt. Khi có hở mép, kiểm tra lớp lót và bù co trước khi tăng mật độ toàn hình.
3. Soi mặt trước sau khi tháo khung. Kiểm tra độ phủ, độ rõ của chữ, lỗ còn mở, lệch biên, độ nhăn và số lần đứt chỉ. Với hàng áo, kiểm tra thêm khi vải trở lại độ giãn bình thường.
4. Với thiết kế số hóa theo đối tượng, ghi cách bản cài biểu thị mật độ. Wilcom Tatami dùng khoảng cách hàng theo mm. PE-DESIGN hiển thị thông số trong **Sewing Attributes**. Dùng đối tượng chuẩn để kiểm tra đơn vị trước khi quy đổi. Với luồng WinForms nhập mũi PES, đo khoảng cách trên các hàng mũi phủ. [Cài mật độ Wilcom](https://docs.wilcom.com/embroiderystudio/27/en/OnlineHelp/Digitizing/stitches/stitches-14.htm) · [Bài thực hành Sewing Attributes của Brother](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11_EN/pages/04_1823453.html)

Mỗi preset đã duyệt nên có tên vải, mã chỉ, kim, backing/topping, khổ, loại mũi, hướng, khoảng cách hàng hoặc chiều dài Run, lớp lót, bù co, ứng dụng/phiên bản và ảnh thêu thử. Dữ liệu này giúp phân biệt lỗi dự đoán mũi với lỗi do vải hoặc thiết lập máy.

### Nghiệm thu Phase 4 trên Wilcom e2 và PE-DESIGN 11

Chạy mỗi lượt từ một thiết kế thử riêng theo [hướng dẫn vẽ](HUONG_DAN_WINDOWS.md). Dùng `vi_du.svg` trong gói WinForms hoặc `winforms/tests/MauTheu.Tests/fixtures/vi_du.svg` trong mã nguồn. Ở chiều rộng 80 mm và chế độ mũi tự động, bản xem trước có mũi Run, một cột Satin và vùng phủ có lỗ.

1. Chọn đúng đích và vải trong WinForms. Đối chiếu khoảng cách hàng và gợi ý vải ở ô **Loại vải**. Sau khi phân tích, đổi vải rồi bấm **Vẽ** để kiểm tra rằng ứng dụng tự phân tích lại và thông báo thành công dùng đúng thông số của vải mới. Thử cả giao diện EN và VI.
2. Thử hướng phủ 45° cho mảng Tatami. Sau khi bấm **Vẽ**, kiểm tra khu vực đã thêm trong trình xem mũi của phần mềm đích. So hướng với bản xem trước, đo vuông góc qua nhiều hàng thẳng rồi chia theo số khoảng cách để giảm ảnh hưởng của lưới PES 0,1 mm. Đối chiếu kích thước, thứ tự màu và lỗ trong bản lưu mở lại. Kết quả WinForms được nhập dưới dạng điểm kim. Các thuộc tính số hóa đối tượng có thể được kiểm tra riêng bằng luồng CLI gốc.
3. Thêu đối chứng theo bảng dưới. Giữ khổ, loại chỉ, kim và cách căng khung giữa các lượt cùng vải. Ghi lớp ổn định và phương án lót, bù co nếu đã chỉnh. Mỗi lượt bổ sung chỉ đổi một thông số. Ghi độ phủ, độ phẳng sau tháo khung, độ khớp viền và lỗ còn mở. Với polo và jersey, kiểm tra thêm khi vải thả về độ giãn tự nhiên.

| Swatch | Vải | Khoảng cách Tatami khi tạo PES | Wilcom e2 | PE-DESIGN 11 |
|---|---|---:|---|---|
| P4-01 | Cotton dệt thoi | 0,40 mm | PENDING | PENDING |
| P4-02 | Polo piqué | 0,45 mm | PENDING | PENDING |
| P4-03 | Jersey | 0,45 mm | PENDING | PENDING |

Ghi một bản kết quả cho từng tổ hợp đích và vải. Chỉ đánh dấu `PASS` sau khi đã đối chiếu mũi trên bản lưu mở lại và người duyệt xác nhận mẫu thêu.

```text
Ca thử / kết quả / người duyệt:
Build WinForms / Windows / edition và build phần mềm thêu:
Vải, chỉ, kim, backing, topping, máy / khổ và hướng căng:
ID vùng / loại mũi / góc và khoảng cách hàng khi tạo PES:
Góc và khoảng cách hàng đo trên mẫu đã nhập sau khi mở lại:
Lớp lót, bù co hoặc thông số chỉnh thêm trước khi thêu:
Độ phủ / độ phẳng / độ khớp viền / lỗ / đứt chỉ:
File lưu và ảnh mặt trước, mặt sau / thông số cần thử lại:
```
