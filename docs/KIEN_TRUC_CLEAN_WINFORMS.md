# Kiến trúc Clean Architecture cho Mẫu thêu

Solution `winforms/MauTheu.slnx` giữ C# WinForms, model local dùng chung và bộ điều khiển riêng cho phần mềm đích. Phân lớp theo trách nhiệm để có thể thay đổi giao diện, model, bộ điều khiển và kiểu đóng gói độc lập. Nguyên tắc là phụ thuộc mã nguồn hướng về quy tắc nghiệp vụ. [Clean Architecture trong hướng dẫn .NET](https://learn.microsoft.com/en-us/dotnet/architecture/modern-web-apps-azure/common-web-application-architectures#clean-architecture)

## Cấu trúc và hướng phụ thuộc

```mermaid
flowchart LR
    UI[WinForms] --> APP[Application]
    APP --> DOM[Domain]
    INF[Infrastructure] --> APP
    INF --> DOM
```

`Program.cs` là điểm ghép phụ thuộc. Nó tạo adapter thực và truyền vào use case. WinForms dùng trực tiếp các kiểu kế hoạch từ Domain khi hiển thị. Phần gọi adapter cụ thể tập trung ở điểm ghép phụ thuộc.

| Project | Trách nhiệm | Phần đang có hoặc triển khai tiếp |
|---|---|---|
| `MauTheu.Domain` | Kiểu dữ liệu và quy tắc thêu ổn định. Mã mũi, tọa độ mm, góc, vùng, hình biên, lỗ và quan hệ vùng–đối tượng. | Có `PreviewRequest`, `EmbroideryPlan` và các kiểu vùng. Bổ sung tham số mũi và preset ở Phase 4 khi quy tắc đã được thêu thử. |
| `MauTheu.Application` | Điều phối phân tích, chuẩn bị phiên vẽ, áp dụng khả năng của đích và trả kết quả cho UI. Định nghĩa interface tại nơi cần thay thế bên ngoài. | Có `PreviewService`, `IPreviewEngine`, `FabricCatalog`. Phase 3 thêm use case vẽ và hợp đồng điều khiển đích. Phase 7 chỉ thêm hợp đồng cấp quyền sử dụng nếu phương án thương mại cần kiểm tra trong app. |
| `MauTheu.Infrastructure` | Khởi chạy Python, kiểm tra và ánh xạ hợp đồng JSON, lưu cấu hình, điều khiển Windows và tích hợp Store nếu cần. | Có `PythonPreviewEngine` và `PythonPlanContract`. Bổ sung từng adapter Wilcom và PE-DESIGN cùng một worker nếu dùng chung giao thức. Giữ cấu hình khả năng theo phiên bản ở biên tích hợp. |
| `MauTheu.WinForms` | Nhập liệu, canvas, danh sách vùng, trạng thái và `.resx`. Dùng kết quả lỗi có mã để chọn thông báo theo ngôn ngữ. | `MainForm` và `PlanCanvas` là điểm bắt đầu. Phase 2 tách control theo khu vực và đưa lỗi tiến trình/JSON về biên Infrastructure. |
| `MauTheu.Tests` | Test quy tắc, use case, hợp đồng và adapter qua fixture. | Test .NET và tích hợp tiến trình Python chạy trên Mac. Test UI, đóng gói và gửi thao tác thật chạy trên Windows, dùng bản cài đối tác đã xác nhận. |

Một project cần interface khi có biên hệ điều hành, lưu trữ, Store hoặc nhiều implementation thực sự. Dùng constructor injection như hiện tại. Thêm container DI khi số cấu hình và vòng đời đối tượng vượt mức có thể theo dõi rõ ở `Program.cs`.

## Luồng dữ liệu và trạng thái

1. **Preview** · Form nhận PNG/SVG, khổ mm, đích, loại mũi và góc. `PreviewService` xác thực yêu cầu rồi gọi `IPreviewEngine`. Infrastructure gọi `ve_theu.py --plan` bằng `ArgumentList`, đọc JSON và kiểm tra hình học. Kết quả được hiển thị theo mã vùng. Preview có thể chạy lại với cùng input, có hủy và timeout.
2. **Duyệt** · UI hiển thị ảnh gốc, biên, lỗ, loại mũi, hướng dự kiến và cảnh báo giản lược nếu có. Dữ liệu thay đổi thì đánh dấu preview cũ cần phân tích lại. Một kế hoạch có thể chia thành số đối tượng khác theo từng đích.
3. **Vẽ** · Use case nhận một kế hoạch đã duyệt cùng thông tin phiên bản, cửa sổ và khung đã đo. Adapter kiểm tra cửa sổ đích, khả năng cần thiết và yêu cầu xác nhận thiết kế trống do người dùng mở. Luồng Phase 3 chuyển kế hoạch đã duyệt cho worker để tránh chạy lại model rồi vẽ một kết quả khác. Worker báo tiến độ theo vùng hoặc đối tượng và kết quả cuối.
4. **Dừng hoặc mất tiêu điểm** · Dừng gửi thao tác khi F10, cửa sổ đổi hoặc đóng, mức quyền không phù hợp, hoặc kết quả gửi input bất thường. Báo số đối tượng đã hoàn thành nếu biết. Giữ thiết kế đang mở để người dùng kiểm tra phần đã vẽ. Một lần vẽ lại cần hành động mới của người dùng và kiểm tra lại cửa sổ. Người dùng tự lưu `.EMB` hoặc `.PES` trong phần mềm đích.

Khi bổ sung điều khiển, dùng một phiên vẽ tại một thời điểm. Nhận diện lại cửa sổ đang có tiêu điểm trước nhóm thao tác và xử lý đóng ứng dụng giữa chừng. Lưu cấu hình hiệu chuẩn theo bản cài, chế độ cửa sổ và DPI đã thử. Khi thông số không khớp, hướng dẫn hiệu chuẩn hoặc chỉ dùng preview. Ghi thao tác ở mức mã lỗi, bước và phiên bản để hỗ trợ mà không đưa artwork, tài khoản hoặc đường dẫn khách hàng vào log mặc định. [Giới hạn Win32 SendInput](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput#remarks)

## Hợp đồng, cấu hình và kiểm thử

| Biên | Quy ước |
|---|---|
| Kế hoạch | JSON `schema_version = 1` hiện hành. Tọa độ mm theo tâm ảnh, góc hữu hạn trong `[0, 180)`, mã `RUN`, `SATIN`, `TATAMI`, ID vùng và số đối tượng phải khớp. Thêm field tùy chọn nếu tương thích. Thay đổi không tương thích dùng schema mới và fixture kiểm thử đọc các phiên bản được hỗ trợ. |
| Model | `version` của forest là phiên bản định dạng model độc lập với phiên bản kế hoạch. Lưu định danh và SHA-256 của model trong manifest phát hành. Bảo toàn thứ tự feature, lớp và cách áp dụng threshold khi thay backend. |
| Tiến trình | Dùng đường dẫn worker cố định từ gói. `--plan` in JSON trên stdout, lỗi kỹ thuật trên stderr. Giao thức tiến độ vẽ và mã lỗi có cấu trúc là phần thiết kế Phase 3. `.resx` dịch mã lỗi ở UI. Số CLI/JSON theo `InvariantCulture`, số hiển thị theo locale. |
| Lưu trên Windows | File của app, worker và model là nội dung chỉ đọc trong bản cài. Cấu hình, log và dữ liệu theo người dùng ghi ở vị trí ứng dụng được phép. Phase 0 phải xác nhận việc chuyển từ calibration HKCU hiện tại sang hoặc qua bản MSIX và bản cập nhật. |
| Kiểm thử | Unit cho quy tắc và use case. Test hợp đồng cho JSON, lỗi, điều kiện hủy và Unicode. Tích hợp `--plan` thật trên Mac và runtime đóng gói trên Windows. Nghiệm thu adapter trên bản phần mềm xưởng, có ca mất tiêu điểm, DPI, dừng và thiết kế có nội dung sẵn. |

Khi cân nhắc chuyển thuật toán từ Python sang C#, thêm implementation `IPreviewEngine` và chạy đối chiếu song song trên cùng tập chuẩn trước khi thay worker. Khi tích hợp thêm phần mềm, mã phiên bản và khả năng được dùng để hiển thị trường phù hợp. UI giữ cùng luồng chuẩn bị ảnh và duyệt vùng. Chốt thiết kế lớp hoặc biên giao tiếp ở cùng phase triển khai. [Quy tắc review](../REVIEWER.md) · [Lộ trình](../KE_HOACH_WINFORMS.md)
