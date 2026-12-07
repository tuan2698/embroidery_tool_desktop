# Kiến trúc Clean Architecture cho Mẫu thêu

Solution `winforms/MauTheu.slnx` giữ C# WinForms, model local dùng chung và bộ điều khiển riêng cho phần mềm đích. Phân lớp theo trách nhiệm để có thể thay đổi giao diện, model, bộ điều khiển và kiểu đóng gói độc lập. Nguyên tắc là phụ thuộc mã nguồn hướng về quy tắc nghiệp vụ. [Clean Architecture trong hướng dẫn .NET](https://learn.microsoft.com/en-us/dotnet/architecture/modern-web-apps-azure/common-web-application-architectures#clean-architecture)

## Cấu trúc và hướng phụ thuộc

```mermaid
flowchart LR
    UI[WinForms] --> APP[Application]
    UI --> INF[Infrastructure]
    APP --> DOM[Domain]
    INF[Infrastructure] --> APP
    INF --> DOM
```

`Program.cs` tạo các adapter Python và truyền vào màn hình chính. WinForms dùng các kiểu kế hoạch từ Domain để hiển thị. `MainForm` điều phối luồng và gọi bộ xuất PES cùng adapter cửa sổ.

| Project | Trách nhiệm | Phần đang có hoặc triển khai tiếp |
|---|---|---|
| `MauTheu.Domain` | Kiểu dữ liệu và quy tắc thêu ổn định. Mã mũi, tọa độ mm, góc, vùng, hình biên, lỗ, `EmbroideryDocument`, `FormatCapabilities` và preset vải. | Có `PreviewRequest`, `EmbroideryPlan` và các kiểu vùng. Mở rộng `EmbroideryDocument` và `FormatCapabilities` cho đa định dạng file thêu (Phase C) và preset V2 (Phase A). |
| `MauTheu.Application` | Điều phối phân tích, đọc/sửa/xuất đa định dạng, tối giản ảnh và kiểm tra kế hoạch trước khi xuất hoặc vẽ. | Có `PreviewService`, `IPreviewEngine`, `DrawingService` và `FabricCatalog`. Bổ sung `IEmbroideryFileCodec` và `IImageSimplifier`. |
| `MauTheu.Infrastructure` | Khởi chạy Python worker, đọc/ghi `.mtheu`, kiểm tra hợp đồng JSON, xác minh license Ed25519 và auto-update Velopack. | `PythonPreviewEngine`, `PythonPlanContract` và `PythonDrawingEngine`. Nâng cấp lên persistent worker + đọc/ghi đa định dạng. |
| `UI Layer` (`MauTheu.WinForms` → `MauTheu.Desktop` Avalonia) | Nhập liệu, canvas GPU SkiaSharp (3D TrueView + Stitch Simulator), danh sách vùng thích ứng định dạng, bản dịch EN/VI và tích hợp cửa sổ Windows (tách sau guard `OperatingSystem.IsWindows()`). | Hiện đang chạy trên `MauTheu.WinForms`; kế hoạch Phase D nâng cấp tầng UI sang **Avalonia UI + SkiaSharp** mà giữ nguyên 100% `Domain`/`Application`/`Infrastructure`. |
| `MauTheu.Tests` | Test quy tắc, use case, hợp đồng và adapter qua fixture. | Test .NET và tích hợp tiến trình Python chạy trên Mac. Test UI, đóng gói và gửi thao tác thật chạy trên Windows, dùng bản cài đối tác đã xác nhận. |

Một project cần interface khi có biên hệ điều hành, lưu trữ, cấp phép/cập nhật `.EXE` hoặc nhiều implementation thực sự. Dùng constructor injection như hiện tại. Thêm container DI khi số cấu hình và vòng đời đối tượng vượt mức có thể theo dõi rõ ở `Program.cs`.

## Luồng dữ liệu và trạng thái

1. **Preview** · Form nhận PNG/SVG, khổ mm, đích, loại mũi và góc. `PreviewService` xác thực yêu cầu rồi gọi `IPreviewEngine`. Infrastructure gọi `ve_theu.py --plan` bằng `ArgumentList`, đọc JSON và kiểm tra hình học. Kết quả được hiển thị theo mã vùng. Preview có thể chạy lại với cùng input, có hủy và timeout.
2. **Duyệt** · UI hiển thị ảnh gốc, biên, lỗ, loại mũi, hướng dự kiến và cảnh báo giản lược nếu có. Dữ liệu thay đổi thì đánh dấu preview cũ cần phân tích lại. Một kế hoạch có thể chia thành số đối tượng khác theo từng đích.
3. **Chuẩn bị mẫu** · Nút Vẽ tìm cửa sổ đích, dùng lại kế hoạch khớp với thông số hiện tại hoặc tự phân tích ảnh. `PythonDrawingEngine.ExportAsync` gửi hình học, thứ tự và mã màu qua stdin cho `approved_drawing.py --export-pes`. Worker dựng mũi từ kế hoạch, ghi PES v6 vào thư mục tạm và trả kết quả qua stdout.
4. **Thêm vào thiết kế** · `EmbroideryTransfer` mở PES trong một cửa sổ PE-DESIGN tạm rồi chuyển mũi sang thiết kế đích qua clipboard của ứng dụng. Adapter dùng số mũi và thứ tự thêu để xác nhận. Với Wilcom, adapter gọi lệnh nhập mẫu và theo dõi hộp thoại. Nhánh Wilcom e2 còn chờ kiểm tra trên bản cài thực tế.
5. **Kết thúc** · Ứng dụng báo kết quả nhập và dọn tệp tạm. Người dùng có thể hủy trong giai đoạn chuẩn bị và nên kiểm tra thiết kế trước khi thử lại nếu trạng thái nhập chưa rõ. Người dùng tự lưu trong phần mềm đích.

WinForms chạy từng lượt vẽ và kiểm tra lại cửa sổ trước khi gửi lệnh. Hồ sơ hiệu chuẩn trong Registry và phím F8/F9/F10 thuộc bộ chạy CLI số hóa gốc. [Hướng dẫn WinForms và CLI](../HUONG_DAN_WINDOWS.md)

## Hợp đồng, cấu hình và kiểm thử

| Biên | Quy ước |
|---|---|
| Kế hoạch | JSON `schema_version = 1` hiện hành. Tọa độ mm theo tâm ảnh, góc hữu hạn trong `[0, 180)`, mã `RUN`, `SATIN`, `TATAMI`, ID vùng và số đối tượng phải khớp. Thêm field tùy chọn nếu tương thích. Thay đổi không tương thích dùng schema mới và fixture kiểm thử đọc các phiên bản được hỗ trợ. |
| Model | `version` của forest là phiên bản định dạng model độc lập với phiên bản kế hoạch. Lưu định danh và SHA-256 của model trong manifest phát hành. Bảo toàn thứ tự feature, lớp và cách áp dụng threshold khi thay backend. |
| Tiến trình | Dùng đường dẫn worker cố định từ gói. `ve_theu.py --plan` trả kế hoạch JSON. `approved_drawing.py --export-pes` trả kết quả xuất có cấu trúc. `.resx` dịch mã lỗi ở UI. Số CLI/JSON theo `InvariantCulture`, số hiển thị theo locale. |
| Lưu trên Windows | Bản cài chứa app, worker, model và thư viện xuất PES. WinForms ghi tệp PES tạm cho mỗi lượt. Bộ chạy CLI lưu thiết lập hiệu chuẩn theo tài khoản Windows. |
| Kiểm thử | Kiểm tra hợp đồng JSON, màu và dữ liệu đọc lại từ PES. Trên Windows, thử chọn ảnh rồi bấm Vẽ, chọn cửa sổ khi có nhiều thiết kế, kiểm tra thiết kế có nội dung sẵn, hủy hoặc mất tiêu điểm và lưu mở lại theo từng bản phần mềm đích. |

Khi cân nhắc chuyển thuật toán từ Python sang C#, thêm implementation `IPreviewEngine` và chạy đối chiếu song song trên cùng tập chuẩn trước khi thay worker. Khi tích hợp thêm phần mềm, mã phiên bản và khả năng được dùng để hiển thị trường phù hợp. UI giữ cùng luồng chuẩn bị ảnh và duyệt vùng. Chốt thiết kế lớp hoặc biên giao tiếp ở cùng phase triển khai. [Quy tắc review](../REVIEWER.md) · [Lộ trình](../KE_HOACH_WINFORMS.md)
