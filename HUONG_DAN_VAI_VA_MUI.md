# Chọn mũi, độ dày, lớp lót và thông số thêu theo vải

**Cập nhật sau nghiệm thu thực tế trên Windows · 07/12/2026.** Tài liệu này điều chỉnh lại mật độ phủ, lớp lót (Underlay), bù co (Pull Compensation) và độ chồng mép (Overlap) dựa trên 3 lỗi thực tế đã phát hiện khi test file thêu gốc (`QA-01`: cắt chỉ lung tung không xuyên suốt, `QA-02`: file thêu quá mỏng, `QA-03`: hở khe giữa các mảng màu bị lòi vải).

Các ngưỡng dưới đây được đối chiếu từ tài liệu chuẩn của **Wilcom EmbroideryStudio**, **Madeira USA**, **Brother PE-DESIGN 11** và **Ink/Stitch** cho chỉ polyester 40 wt (kim 75/11).

## 1. Kết quả kiểm thử thực tế & Nguyên nhân phải điều chỉnh thông số

| Vấn đề ghi nhận trên mẫu thực tế | Thông số cũ (Chưa đạt) | Hướng điều chỉnh chuẩn (V2) | Dẫn chứng kỹ thuật ngành |
|---|---|---|---|
| **File thêu quá mỏng (`QA-02`)** | Tatami `0.38–0.50 mm`; chỉ lót mảng `≥ 65 mm²` với khoảng lót rất thưa `2.8 mm`; không có Edge Run. | Tăng độ dày phủ: Tatami mặc định **0.34–0.38 mm** (cotton **0.35 mm**, cho phép chỉnh dày tới **0.30 mm**); hạ ngưỡng có lót xuống **≥ 25 mm²**; siết khoảng hàng lót Tatami xuống **1.8–2.2 mm** + thêm **Edge Run** lùi mép `0.5–0.7 mm`. | Wilcom quy định mật độ Tatami chuẩn ở mức `0.38–0.40 mm` nhưng **bắt buộc đi kèm Double Underlay** (Edge Run + Tatami/Zig-Zag) mới đạt độ phủ kín; nếu không có lót đủ dày hoặc chỉ mỏng thì phải giảm spacing xuống `0.34–0.36 mm`. [Wilcom Tatami Density](https://docs.wilcom.com/embroiderystudio/27/en/OnlineHelp/Digitizing/stitches/stitches-14.htm) · [Madeira Stitch Density Guide](https://www.madeirausa.com/resources/stitch-density-guide/) |
| **Hở bố cục lòi vải giữa các mảng màu (`QA-03`)** | `PullCompensationMm = 0` mặc định; chồng mép chỉ `~0.38 mm` và chỉ áp cục bộ. | Bật **Pull Compensation mặc định theo loại vải** (`0.25–0.45 mm` mỗi cạnh theo phương kéo của sợi chỉ) **kết hợp** mở rộng vùng thêu trước chui dưới vùng/viền thêu sau (`overlap = 0.45–0.65 mm`). | Wilcom & Madeira nêu rõ: lực căng chỉ luôn kéo co biên vải vào trong dọc theo hướng mũi thêu (Push/Pull effect); không bật Pull Compensation sẽ chắc chắn hở vải giữa hai mảng tiếp giáp. [Wilcom Pull Compensation](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/Quality/underlays/Compensating_for_fabric_stretch.htm) |
| **Cắt chỉ lung tung, không chạy xuyên suốt (`QA-01`)** | Nối block bị giới hạn travel ngắn; nhảy giữa underlay và cover gây trim; không chạy xuyên suốt 1 chiều. | Ép hướng tiến xuyên suốt (Top→Bottom hoặc Left→Right) theo từng mảng liên thông; dùng **Edge-Travel ẩn dưới lớp phủ** để đi vòng qua lỗ và đi thẳng từ cuối Underlay vào điểm đầu Cover mà **không cắt chỉ**. | Chuẩn số hóa Wilcom / Ink/Stitch (Auto-Route / Closest Join + Travel Run): mọi đường di chuyển bên trong vùng chưa phủ đều dùng mũi chạy ẩn (2.0–2.5 mm) lùi mép, tránh tối đa lệnh TRIM giữa các đoạn cùng một mảng. [Ink/Stitch Fill & Underlay](https://inkstitch.org/docs/stitches/fill-stitch/) |

## 2. Hiểu đúng các thông số cốt lõi

- **Tatami / Fill Stitch (Mũi phủ mảng rộng):** Dùng cho mảng rộng (`> 6–7 mm` hoặc có lỗ). Khoảng cách hàng (`row spacing`) càng nhỏ thì mặt chỉ càng dày. Cần chọn độ lệch bậc (stagger/offset, ví dụ chu kỳ 3 hoặc 4) để mặt chỉ đều như dệt, tránh rãnh dọc.
- **Satin (Mũi bắc ngang cột/chữ/viền):** Dùng cho cột, chữ và viền có bề rộng khoảng `1.2–6.5 mm`. Mật độ chuẩn với chỉ 40 wt là **0.36–0.40 mm** (cần đặc hơn nếu vải tối màu thêu chỉ sáng). Nếu nhịp ngang `> 6.5–7.0 mm`, phải dùng **Auto-Split so le** hoặc chuyển sang Tatami để tránh tuột/mắc sợi.
- **Run (Mũi chạy nét mảnh):** Chiều dài mũi `1.8–2.5 mm` ở đoạn thẳng, tự rút ngắn xuống `1.0–1.5 mm` ở góc cua gắt để đường cong không bị gãy khúc. Dùng **Triple Run / Bean Stitch** khi cần nét mảnh nhưng nổi bật trên vải.
- **Underlay (Lớp lót bên dưới — CỰC KỲ QUAN TRỌNG cho độ dày và độ phẳng):**
  - *Center Run:* Cột Satin hẹp `1.5–2.5 mm`.
  - *Edge Run (Contour):* Cột Satin `2.5–6.5 mm` và **mọi mảng Tatami `≥ 25 mm²`** — chạy dọc bên trong mép `0.5–0.7 mm` để ghim vải vào lớp ổn định (backing) trước khi thêu phủ, chống co hở biên.
  - *Zig-Zag / Double Zig-Zag:* Cột Satin rộng `> 3.5 mm` hoặc vải có lông (Fleece, Terry) để nâng sợi chỉ phủ lên trên mặt lông.
  - *Tatami Underlay (Lót lưới vuông góc `90°` hoặc chéo `45°` so với lớp phủ):* Khoảng hàng **1.8–2.2 mm**, chiều dài mũi `3.0–3.5 mm`, lùi mép `0.6–0.8 mm` — tạo nền vững và tăng đáng kể độ dày/độ kín mặt thêu.
- **Pull Compensation (Bù co) & Overlap (Chồng mép):**
  - *Pull Compensation* mở rộng biên theo **phương song song với sợi chỉ phủ** (nơi vải bị kéo thụt vào) từ `0.20 mm` (vải không giãn) đến `0.45 mm` (vải thun/nỉ).
  - *Overlap tiếp giáp màu* cho phép mảng thêu trước nới nhẹ `0.45–0.65 mm` chui xuống dưới mảng thêu sau hoặc viền Satin, triệt tiêu triệt để khe lòi vải.

## 3. Bảng 6 preset vải đề xuất mới (V2 — Đã điều chỉnh tăng độ dày & khóa mép)

> [!IMPORTANT]
> Bảng dưới là mốc kỹ thuật **V2** thay thế bảng cũ (vốn quá mỏng và `pull = 0`). Khi nâng cấp engine ở Phase tiếp theo, **cả 4 thông số** (Tatami spacing, Satin spacing, Underlay profile, Pull Compensation) phải được nối tự động vào `FabricPreset` thay vì chỉ nối mỗi Tatami spacing như hiện tại.

| Loại vải | Tatami phủ (mm) | Satin phủ (mm) | Pull Comp mặc định (mm) | Chồng mép tiếp giáp (mm) | Cấu hình Underlay bắt buộc | Lớp ổn định gợi ý (Backing / Topping) |
|---|---:|---:|---:|---:|---|---|
| **Cotton dệt thoi** (Kaki, sơ mi, canvas) | **0.35** *(cũ: 0.40)* | **0.36** | **0.25** | **0.45** | Tatami: Edge Run + Tatami lót `2.0 mm` (`90°`). Satin: Center Run (`<3 mm`) hoặc Edge Run (`≥3 mm`). | Tear-away vừa hoặc Cut-away mỏng. |
| **Polo / Piqué** (Vải cá sấu) | **0.36** *(cũ: 0.45)* | **0.38** | **0.35** | **0.55** | Tatami: Edge Run + Tatami lót `1.8 mm` (`90°`). Satin: Edge Run + Zig-Zag. | Cut-away trung bình (khuyên dùng 2 lớp mỏng đặt chéo hoặc 1 lớp 70–80g). |
| **Jersey / Thun co giãn** | **0.38** *(cũ: 0.45)* | **0.38** | **0.40** | **0.60** | Tatami: Edge Run + Tatami lót `1.8 mm` (góc chéo `45°` so với chiều giãn). Satin: Edge Run + Zig-Zag nhẹ. | No-show mesh / Cut-away mềm, không kéo căng vải quá mức trên khung. |
| **Denim / Twill dày** | **0.36** *(cũ: 0.45)* | **0.38** | **0.20** | **0.45** | Tatami: Edge Run + Tatami lót `2.2 mm`. Hạn chế chồng quá 3 lớp chỉ dày. | Tear-away dày hoặc không cần lót dày nếu vải rất cứng. |
| **Fleece / Nỉ lông** | **0.38** *(cũ: 0.50)* | **0.38** | **0.40** | **0.60** | Tatami: Edge Run + Double Tatami / Tatami lót dày `1.6 mm` để đè lông. Satin: Edge Run + Double Zig-Zag. | Cut-away dưới + **Topping tan trong nước** (Solvy) phía trên. |
| **Terry / Khăn bông** | **0.38** *(cũ: 0.50)* | **0.38** | **0.45** | **0.65** | Tatami: Knockdown/Lót lưới dày `1.5 mm` + Edge Run. Satin: Double Zig-Zag. | Tear-away/Cut-away + **Topping tan trong nước dày** phía trên. |

> [!TIP]
> **Nguyên tắc chống đứt chỉ khi tăng độ dày:** Tăng độ dày **không có nghĩa là nén quá sát dưới `0.28 mm`** (dễ cứng vải, đứt chỉ, gãy kim). Cách làm chuẩn của thợ số hóa lâu năm là giữ mật độ phủ ở mức **`0.34–0.38 mm` kết hợp Underlay chuẩn (Edge Run + Lót lưới `1.8–2.0 mm`)** — mặt thêu vừa dày dặn, bóng đẹp, nổi khối, vừa êm máy và không nhăn vải.

## 4. Quy trình kiểm thử & Nghiệm thu lại trên máy thêu thật (Swatch Protocol)

Dùng cùng một bộ mẫu chuẩn (gồm mảng rộng có lỗ, hai mảng màu giáp mí không có viền, mảng có viền Satin và chữ mảnh) ở khổ 75–80 mm, chỉ polyester 40 wt, kim 75/11:

| Mã Swatch | Vải thử | Thông số V2 kiểm chứng | Kết quả đợt 1 (07/12/2026) | Trạng thái sau sửa engine |
|---|---|---|---|---|
| **SW-01** | Cotton dệt thoi | Tatami `0.35 mm`, lót Edge+`2.0 mm`, Pull `0.25 mm`, Overlap `0.45 mm`, 1 chiều xuyên suốt | **FAIL** (`QA-01`, `QA-02`, `QA-03`) | Chờ sửa engine (`pes_export.py`) |
| **SW-02** | Polo / Piqué | Tatami `0.36 mm`, lót Edge+`1.8 mm`, Pull `0.35 mm`, Overlap `0.55 mm`, 1 chiều xuyên suốt | **FAIL** (`QA-01`, `QA-02`, `QA-03`) | Chờ sửa engine (`pes_export.py`) |
| **SW-03** | Jersey / Thun | Tatami `0.38 mm`, lót Edge+`1.8 mm`, Pull `0.40 mm`, Overlap `0.60 mm`, 1 chiều xuyên suốt | **FAIL** (`QA-01`, `QA-02`, `QA-03`) | Chờ sửa engine (`pes_export.py`) |

### Mẫu biên bản ghi kết quả mỗi lần thêu thử
```text
Mã Swatch / Ngày / Người test:
Phiên bản App / Commit / Engine version:
Vải / Chỉ / Kim / Backing / Topping / Máy thêu:
Định dạng file xuất (PES / DST / JEF...) & Phần mềm mở kiểm tra:
1. Số lần TRIM thực tế & thứ tự chạy Underlay→Cover (Có xuyên suốt không?):
2. Độ dày mặt phủ (Kín vải chưa? Có bị cứng hay đứt chỉ không?):
3. Độ khít bố cục giữa các mảng màu & viền (Còn hở lòi vải ở vị trí nào?):
4. Ảnh mặt trước, mặt sau & quyết định (PASS / FAIL + thông số cần chỉnh):
```
