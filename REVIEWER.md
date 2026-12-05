# Review thay đổi và bản phát hành Mẫu thêu

Dùng checklist này khi review diff, PR hoặc release candidate. Chọn mục theo phần thay đổi và ghi `PASS`, `FAIL`, `PENDING` hoặc `N/A` kèm lý do. Mỗi kết quả cần lệnh, mã bản build, log hoặc ca thử đủ để người khác kiểm tra lại. Khi đưa dự án lên GitHub có thể chuyển phần **Mẫu ghi kết quả** vào PR template. [PR template trên GitHub](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/creating-a-pull-request-template-for-your-repository) · [CI build và test .NET](https://docs.github.com/en/actions/tutorials/build-and-test-code/net)

## Kiểm tra mọi thay đổi

- [ ] Thay đổi khớp phase và tiêu chí nghiệm thu. Hành vi lúc lỗi, khi hủy, thử lại hoặc đổi cài đặt đã được xác định.
- [ ] Domain và Application độc lập với WinForms, Python và Store SDK. Adapter và lỗi kỹ thuật thuộc Infrastructure. Tên tài nguyên, đường dẫn và mã đầu vào đi qua biên đã kiểm tra.
- [ ] Dữ liệu cũ, schema và cấu hình người dùng được kiểm thử nếu phần liên quan thay đổi. Tài liệu tương ứng mô tả hành vi thật.
- [ ] Thay đổi có bằng chứng phù hợp với nền tảng. Test unit hoặc build trên Mac xác nhận logic và cross-build. Kết quả chạy WinForms, adapter và installer ghi trên Windows.
- [ ] Diff, ảnh chụp, fixture, log và gói phát hành dùng dữ liệu được phép. Đường dẫn khách hàng, artwork riêng, thông tin thanh toán, secret và khóa ký được giữ ngoài bằng chứng chia sẻ.

## Kiểm tra theo nhóm thay đổi

| Nhóm | Bằng chứng cần xem |
|---|---|
| **Giao diện và localization** | Ảnh Windows thực tế theo ngôn ngữ và DPI ảnh hưởng. Ca tab/focus, đổi ngôn ngữ giữ dữ liệu, cảnh báo rõ, phòng hồi quy PNG/SVG có lỗ và ảnh nhiều vùng. |
| **Preview và hợp đồng JSON** | Test dữ liệu hợp lệ/lỗi và hủy. Chạy PNG/SVG với cả hai đích. Thử góc, Unicode và định dạng số theo locale. Có mẫu nhiều vùng và đối chiếu dữ liệu đã giản lược. |
| **Điều khiển Wilcom / PE-DESIGN** | Ghi edition/build và kết quả chọn ảnh rồi bấm Vẽ. Kiểm tra khổ, màu, lỗ, thứ tự thêu, chọn cửa sổ, thêm mẫu khi thiết kế đã có nội dung, hủy, tiêu điểm và lưu mở lại. Khi thay đổi CLI số hóa gốc, thử thêm hiệu chuẩn và F10 trên thiết kế trống. |
| **Model và dữ liệu** | Rà SHA-256, nguồn, quyền theo mục đích và nguồn gốc nhãn. Kiểm tra họ thiết kế giữa train/dev/nghiệm thu, so baseline và ứng viên trên cùng vùng, và xác minh `run.json` ghép đúng model–report. Hồ sơ đóng gói thương mại cần gắn checksum nghiệm thu và bằng chứng về quyền, công sửa, Windows và mẫu thêu. |
| **Runtime và bộ cài** | Kích thước trước/sau, startup, nghiệm thu trên Windows sạch, cập nhật/gỡ, test offline, kiểm tra phụ thuộc native, danh mục thành phần phần mềm và notices. Với MSIX có kết quả WACK và kiểm thử từ kênh test thích hợp. |
| **Store và cấp quyền** | Notes for certification, privacy, thị trường/giá xác nhận, quyền mua hoặc dùng thử theo phương án đã chọn, test kết nối và gián đoạn. Kiểm tra listing khớp bản cài được hỗ trợ và file test chia sẻ được. |

Lỗi mất hoặc ghi đè thiết kế, thao tác sai cửa sổ, vi phạm điều kiện nguồn dữ liệu, hoặc lỗi cài/mua/chạy luồng chính là lỗi chặn phát hành. Một ca bắt buộc còn `PENDING` thì phase tương ứng chờ nghiệm thu. Ghi rõ phần bị chặn và bằng chứng còn thiếu. Chủ sản phẩm xác nhận phạm vi, giá và quyết định phát hành công khai. [Tiêu chí phase](KE_HOACH_WINFORMS.md#lộ-trình-và-tiêu-chí-nghiệm-thu)

## Mẫu ghi kết quả

```text
Phase / phạm vi:
Phiên bản app / mã commit hoặc SHA-256 gói:
Phiên bản model và schema, nếu liên quan:
Máy / Windows build / DPI / locale:
Phần mềm thêu / edition / build, nếu liên quan:
Lệnh hoặc ID ca thử / kết quả / nơi lưu bằng chứng:
Thay đổi dữ liệu, kích thước hoặc chính sách có liên quan:
Lỗi chặn / mục PENDING / người xử lý:
Kết luận và người review:
```

Tham chiếu [checklist Phase 1](CHECKLIST_PHASE_1.md), [kiểm thử giao diện](THIET_KE_GIAO_DIEN_WINFORMS.md#checklist-nghiệm-thu-giao-diện-phase-2), [đánh giá model](docs/HUONG_DAN_TRAIN_AI_LOCAL.md) và [phát hành Store](docs/PHAT_HANH_MICROSOFT_STORE.md).
