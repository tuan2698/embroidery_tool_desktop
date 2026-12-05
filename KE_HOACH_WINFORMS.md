# Lộ trình Mẫu thêu từ WinForms đến Microsoft Store

Mục tiêu thương mại v1 là ứng dụng C# WinForms Windows x64 trên Microsoft Store. Người dùng chọn PNG/SVG rồi bấm **Vẽ vào bản thiết kế đang mở** để thêm mẫu bằng model local. Có thể chỉnh khổ và xem trước khi vẽ. Người dùng kiểm tra và tự lưu `.EMB` hoặc `.PES` trong phần mềm đích. App mặc định tiếng Anh và có tiếng Việt. Phạm vi v1 công bố theo các bản Windows, edition/build và tính năng đã nghiệm thu.

**Hiện tại · 04/12/2026.** WinForms có bản xem trước và luồng vẽ một nút dùng dữ liệu mũi thêu PES. Đã thử trên PE-DESIGN 11, gồm thêm mẫu vào thiết kế đã có nội dung. Wilcom e2 chờ thử trên bản cài thực tế. CLI số hóa gốc vẫn có hướng dẫn hiệu chuẩn riêng. Các ca W01–W09 dùng để xác nhận phần xem trước trên Windows. Model đang dùng có dữ liệu xưởng và Geneva. Cặp model–report và quyền sử dụng dữ liệu cần được xác nhận trước khi đóng gói thương mại. [Hướng dẫn vẽ](HUONG_DAN_WINDOWS.md) · [Checklist Phase 1](CHECKLIST_PHASE_1.md) · [Đối chiếu model và báo cáo](docs/HUONG_DAN_TRAIN_AI_LOCAL.md#đọc-báo-cáo-và-chọn-model-phát-hành)

## Lộ trình và tiêu chí nghiệm thu

| Phase | Đầu ra | Điều kiện chốt | Trạng thái |
|---|---|---|---|
| **0 · Khả thi thương mại và Store** | Thử MSIX tối thiểu với runner local, ghi edition/build của hai phần mềm và xác minh khả năng điều khiển khi chạy quyền chuẩn. Lập danh mục dữ liệu, giấy phép, bên đứng tên, các đích thử và phương án bộ cài. | Có bằng chứng trên Windows x64 cho khởi động gói, PNG/SVG, quyền ghi cấu hình và thao tác thử ở từng đích. Chốt MSIX hoặc ghi rõ giới hạn cần đánh giá với MSI/EXE. Xác định nguồn có quyền sử dụng và người duyệt cho từng nhóm. | Tài liệu đã có. Chờ thử trên Windows. |
| **1 · Nền tảng preview và AI local** | WinForms gọi `--plan`, hiển thị vùng, lỗ, màu và hướng. Có huỷ, lỗi ảnh chi tiết và gói test Windows. | Chạy checklist W01–W09 theo phạm vi từng mục. Ghi bản build, model hash, nền tảng và kết quả. | Có mã nguồn, kiểm thử Mac và ZIP. Chờ nghiệm thu Windows. |
| **2 · Giao diện và localization** | **2A** thử prototype rộng/hẹp bằng artwork thật. **2B** làm khung xem lớn, chọn vùng hai chiều, mục Nâng cao, lỗi rõ và `.resx` cho EN/VI. Tách UI và biên ứng dụng theo kiến trúc C#. | Người mới hoàn thành phân tích và rà vùng. Test bàn phím, 100%/125%/150% DPI, PNG/SVG có lỗ và ảnh nhiều chi tiết. Tiếng Anh mặc định, ghi nhớ lựa chọn, đổi ngôn ngữ giữ dữ liệu làm việc. | Có đặc tả. Chờ prototype và triển khai. |
| **3 · Vẽ vào Wilcom và PE-DESIGN** | Nút Vẽ tự phân tích khi cần, tạo PES và thêm mũi thêu vào cửa sổ thiết kế đích. | Xác nhận khổ, màu, lỗ và thứ tự thêu. Thử chọn cửa sổ, thêm vào thiết kế có nội dung, hủy, mất tiêu điểm và lưu mở lại trên các bản định phát hành. | Đã thử luồng một nút trên PE-DESIGN 11. Chờ kiểm tra Wilcom e2. |
| **4 · Preset theo vải** | Dùng khoảng cách hàng Tatami theo vải khi tạo mũi PES. Hiển thị giá trị đã dùng và hướng dẫn thử lớp lót, lớp ổn định, bù co. | Đối chiếu hướng, khoảng cách hàng và lỗ từ mũi đã nhập. Thêu thử cotton dệt thoi, polo piqué và jersey để chốt độ phủ, độ phẳng và độ khớp viền. | Đã nối preset với luồng vẽ một nút. Chờ nghiệm thu trên máy đích và thêu mẫu theo [checklist](HUONG_DAN_VAI_VA_MUI.md#nghiệm-thu-phase-4-trên-wilcom-e2-và-pe-design-11). |
| **5 · Chất lượng dữ liệu và model v1** | Chốt bộ dữ liệu thương mại cùng quyền sử dụng, bổ sung nhãn người số hóa, nhóm kiểm tra riêng, baseline và manifest tái lập. | Model–report đúng cặp. Chạy đối chiếu trên cùng tập giữ ngoài train, có số theo lớp, tỉ lệ vùng phải sửa, thời gian sửa và thêu thử. Duyệt model bằng kết quả nghiệp vụ. | Có pipeline manifest, đối chiếu và kiểm tra đóng gói. Giữ model thử nghiệm. Chờ bộ chuẩn được phép dùng, nhãn người số hóa và nghiệm thu nghiệp vụ. |
| **6 · Bộ cài sản xuất và dung lượng** | Pipeline build Windows, lock phụ thuộc, staging release, SBOM/notices, đo dung lượng và startup. Tạo MSIX nếu Phase 0 đạt. | Cài, cập nhật và gỡ được trên Windows sạch. Preview offline sau khi cài. Kiểm tra nội dung gói, nghiệm thu trên các bản đích và chạy WACK nếu dùng MSIX. Có số đo A/B và quyết định dung lượng. | Đã đo ZIP. Chờ build thương mại. |
| **7 · Beta và commerce** | Thiết lập phương án bán, giá, vùng, hỗ trợ/privacy và phân phối giới hạn. Tạo build beta có bản dịch và model đã duyệt. | Test mua/trial nếu áp dụng, cài lại, trạng thái offline và cập nhật. Người dùng thử trên hai đích xác nhận quy trình. Rà lỗi chặn, đóng hồ sơ beta. | Dự kiến. |
| **8 · Chứng nhận và phát hành v1** | Gửi release candidate, listing EN/VI, rating, privacy, Notes for certification và giải trình capability trong Partner Center. | Đạt chứng nhận Store, chủ sản phẩm duyệt ngày công bố, cài từ listing và chạy thử cả hai đích sau khi công bố. | Dự kiến. |
| **9 · Bảo trì và mở rộng** | Bản sửa, cập nhật SDK/model có kiểm soát, mở thêm bản Wilcom/Brother hoặc adapter khác theo ma trận. | Bản cập nhật giữ cài đặt và kết quả kỳ vọng, có ghi chú phát hành và kiểm thử tập hồi quy. Bản đích mới có bằng chứng trước khi công bố hỗ trợ. | Sau v1. |

Phase 0 và 1 có thể chạy song song với prototype 2A. Kết quả 0/1 mở đường nghiệm thu 3, còn xây dựng giao diện 2B tiếp tục theo thiết kế. Thu thập dữ liệu Phase 5 và chuẩn bị swatch Phase 4 có thể bắt đầu sớm. Chốt model và preset với kết quả thực tế của Phase 3 trước khi làm release candidate. Phase 6, 7 và 8 lần lượt chốt bộ cài, beta và phát hành. Dùng [REVIEWER.md](REVIEWER.md) ghi người kiểm tra, ngày, bản build và bằng chứng ở mỗi mốc.

## Tài liệu triển khai

| Công việc | Tài liệu |
|---|---|
| Ranh giới C# và luồng preview/vẽ | [Clean Architecture](docs/KIEN_TRUC_CLEAN_WINFORMS.md) |
| Bố cục, UI EN/VI và nghiên cứu phần mềm thêu | [Thiết kế WinForms](THIET_KE_GIAO_DIEN_WINFORMS.md) |
| Dữ liệu, lệnh train, đánh giá và phát hành model | [Huấn luyện AI local](docs/HUONG_DAN_TRAIN_AI_LOCAL.md) |
| Dung lượng gói, phụ thuộc và kiểm thử hiệu năng | [Tối ưu gói Windows](docs/TOI_UU_GOI_WINDOWS.md) |
| Bộ cài, quyền, giá, beta và chứng nhận | [Phát hành Microsoft Store](docs/PHAT_HANH_MICROSOFT_STORE.md) |
| Review code và nghiệm thu bản build | [REVIEWER.md](REVIEWER.md) |

## Giao diện Phase 1

Khối bên trái có **Chọn ảnh PNG/SVG**, **Phần mềm thêu**, **Chiều rộng (mm)** và **Loại vải**. Chuỗi thao tác mặc định là chọn ảnh, chọn vải rồi bấm **Phân tích ảnh**.

- **Loại mũi** mặc định là tự động theo từng vùng. Có thể yêu cầu Tatami/Fill, Satin hoặc mũi chạy cho bản xem trước. Bảng kết quả ghi cả loại AI đề xuất lẫn loại thực sự dùng trong bản xem trước.
- **Hướng phủ** mặc định chọn từ hình dáng. Có thể nhập góc cố định 0–179°. Mũi chạy đi theo đường nét nên ô góc bị tắt khi chọn loại này.
- **Loại vải** hiện khoảng cách hàng Tatami dùng khi tạo mũi PES và gợi ý lớp lót để thử theo vải.
- Khối xem trước hiển thị biên vùng, màu, lỗ và hướng mũi dự kiến. Bản xem trước xử lý offline và có nút dừng phân tích. Phase 3 bổ sung nút **Vẽ vào bản thiết kế đang mở**.

## Kiến trúc solution C#

Mở `winforms/MauTheu.slnx`. Bốn project có trách nhiệm và hướng phụ thuộc rõ ràng.

| Project | Trách nhiệm |
|---|---|
| `MauTheu.Domain` | Kiểu mũi, kiểu ứng dụng, tọa độ, kế hoạch thêu và quy tắc hợp lệ của yêu cầu. Không phụ thuộc WinForms hay Python. |
| `MauTheu.Application` | Luồng phân tích, danh mục preset thử và giao diện `IPreviewEngine`. |
| `MauTheu.Infrastructure` | Khởi chạy model Python local, xử lý hủy, chuẩn hóa tham số và đọc hợp đồng JSON có phiên bản. |
| `MauTheu.WinForms` | Màn hình nhập, xem trước và hiển thị kết quả. `Program.cs` ghép các lớp khi khởi động. |
| `MauTheu.Tests` | Kiểm thử hợp đồng, tọa độ lỗ, tham số theo vùng, lỗi dữ liệu và hủy. Chạy được trên Mac. |

`WinForms → Application → Domain`. `Infrastructure` triển khai adapter Python. Nút Vẽ dùng `DrawingService` để kiểm tra kế hoạch, `PythonDrawingEngine` để xuất PES và `EmbroideryTransfer` trong WinForms để chuyển mẫu. [Kiến trúc và luồng dữ liệu](docs/KIEN_TRUC_CLEAN_WINFORMS.md)

Hợp đồng hiện dùng JSON `schema_version = 1`, tọa độ mm với tâm artwork làm gốc, góc theo độ và mã mũi `RUN`, `SATIN`, `TATAMI`. Khi đổi schema, bổ sung bộ đọc hoặc tăng phiên bản và kiểm thử tương thích trước khi phát hành. Giữ model, preset, mã giao diện và bộ điều khiển thay đổi độc lập.

## Thiết kế giao diện và nghiên cứu phiên bản

Phase 2 ưu tiên khung xem lớn, so sánh ảnh gốc với kế hoạch vùng và liên kết danh sách vùng với hình. Chốt bố cục qua prototype bằng mẫu thật, sau đó triển khai bằng C# WinForms cùng localization. Bố cục, quy chuẩn giao diện và tiêu chí nghiệm thu chi tiết nằm trong [thiết kế giao diện WinForms](THIET_KE_GIAO_DIEN_WINFORMS.md).

Nghiên cứu có thể tiếp tục ở mọi phase và phiên làm việc. Ưu tiên nghiệm thu Wilcom e2 và PE-DESIGN 11 trên chính máy đích. Các bản Wilcom và Brother khác được đối chiếu theo edition/build. Hatch, Ink/Stitch, Embird và BERNINA cung cấp workflow tham chiếu. Khi chọn thêm phiên bản để tích hợp, ghi kết quả thử cho từng khả năng trong ma trận phiên bản. [Bảng đối chiếu và cách ghi bằng chứng](THIET_KE_GIAO_DIEN_WINFORMS.md#nghiên-cứu-theo-phiên-bản-và-từng-phase)

## Thiết kế localization

- **Resource và fallback.** Đặt tiếng Anh `en` trong `Strings.resx` làm resource gốc và tiếng Việt `vi` trong `Strings.vi.resx`. Khởi tạo `CurrentUICulture` từ lựa chọn đã lưu, mặc định `en` khi thiếu hoặc gặp ngôn ngữ chưa hỗ trợ. `vi-VN` dùng bản dịch `vi`. Một chuỗi tiếng Việt bị thiếu lấy giá trị tiếng Anh. [Resource và fallback trong .NET](https://learn.microsoft.com/en-us/dotnet/core/extensions/resources)
- **Phạm vi bản dịch.** Dùng mã resource có tên ổn định cho nhãn, nút, tooltip, phím truy cập, hộp thoại do app tạo, trạng thái, lỗi hiển thị, tên vải và hướng dẫn preset. Duy trì bảng thuật ngữ Anh–Việt cho Tatami/Fill, Satin, Run, Underlay và Pull Compensation. Lỗi Python đi qua mã lỗi và tham số có cấu trúc để WinForms chọn thông báo theo ngôn ngữ. Log kỹ thuật lưu chi tiết gốc để debug.
- **Dữ liệu và định dạng.** Giao diện nhập và hiển thị số theo định dạng vùng Windows. Biên giao tiếp Python dùng `InvariantCulture` cho CLI và JSON. Model, mã preset, mã ứng dụng và mã mũi dùng định danh ổn định, còn giao diện lấy tên từ resource. Ví dụ `80,5` mm trên máy dùng dấu phẩy được gửi tới Python là `80.5`.
- **Đổi ngôn ngữ.** Cung cấp mục **Settings → Language** với hai lựa chọn **English** và **Tiếng Việt** ngay trong app. Cập nhật Form từ resource, giữ ảnh và thông số đang nhập, rồi lưu lựa chọn theo tài khoản Windows. Khi bổ sung ngôn ngữ, thêm bộ resource, mục chọn ngôn ngữ và bài kiểm tra tương ứng.
- **Kiểm thử phát hành.** Kiểm tra đủ khóa và tham số định dạng giữa hai bản dịch. Thử lần chạy đầu, đổi qua lại, mở lại, thiếu khóa, mã ngôn ngữ chưa hỗ trợ, số thập phân và tiếng Việt có dấu. Kiểm tra cắt chữ và phím truy cập ở cả hai ngôn ngữ tại 100%, 125% và 150% DPI. Kiểm tra resource tiếng Việt trong bản publish Windows x64.

| English | Tiếng Việt |
|---|---|
| Tatami (Wilcom) / Fill Stitch (PE-DESIGN) | Tatami (Wilcom) / Mũi phủ (PE-DESIGN) |
| Satin / Satin Stitch | Satin / Mũi Satin |
| Run / Running Stitch | Mũi chạy |
| Underlay | Lớp lót |
| Pull Compensation | Bù co |

## Phân công giữa model, preset và ứng dụng

- **Model** dự đoán loại mũi theo vùng dựa trên hình dạng và kích thước. Model hiện học chủ yếu từ nhãn suy ra bằng đường kim PES, nên học các thuộc tính sâu hơn cần nhãn theo đối tượng.
- **Preset** chứa những giá trị đã thêu thử cho một tổ hợp vải, chỉ, lớp lót và nhóm hình. Khi mới có số tham khảo, hiển thị trạng thái **Thử nghiệm**.
- **Bộ chạy Python** sinh mũi theo kế hoạch WinForms. Phần mềm đích nhận mẫu dạng mũi thêu để kiểm tra và lưu. Các giá trị preset thử nghiệm tiếp tục hiển thị dưới dạng tham khảo.
- **Người dùng** mở thiết kế đích, chọn ảnh, bấm Vẽ và lưu sau khi kiểm tra. File nguồn PNG/SVG và model được xử lý tại máy.

## Resource cần chuẩn bị

| Resource | Dùng cho |
|---|---|
| MacBook M3, .NET 10 SDK macOS Arm64, VS Code hoặc trình soạn thảo C# | Viết WinForms bằng code, chạy kiểm tra Python và build/publish `win-x64`. |
| Windows 11 x64 hoặc bản Windows 10 còn được .NET hỗ trợ, có Wilcom e2 và PE-DESIGN 11 đang chạy | Thử nhập mẫu bằng nút Vẽ, kiểm tra thiết kế đích và lưu mở lại. Ưu tiên chính máy sẽ sản xuất. |
| Bộ chạy Python, model `loai-mui.json.gz` và bộ PNG/SVG thử | Tái sử dụng suy luận local và định dạng kế hoạch JSON của dự án. Bộ thử gồm hình kín, chữ có lỗ, viền RUN, satin cong và mảng rộng. |
| Mỗi loại vải thật, chỉ, kim, lớp ổn định và máy thêu dùng trong xưởng | Chạy swatch cùng điều kiện. Ghi lại kiểu vải, chỉ, backing, topping, hướng, mật độ, lớp lót và ảnh mặt trước. |
| Người có kinh nghiệm số hóa và một người mới | Người thứ nhất duyệt vùng và thông số. Người thứ hai thử quy trình từ giao diện tới bản lưu. |
| Máy Windows x64 sạch và máy xưởng có giấy phép phần mềm đích | Chạy WACK, cài/gỡ/cập nhật và test bộ điều khiển thật theo từng bản. |
| Chủ tài khoản phát hành và người phụ trách dữ liệu | Xác nhận hồ sơ Partner Center, quyền dùng mẫu, tài sản listing, giá và phạm vi phát hành. |

Microsoft hỗ trợ build đích Windows trên Mac bằng `EnableWindowsTargeting`. WinForms và Designer trực quan dùng Windows. .NET 10 là bản LTS. Hãy đối chiếu phiên bản Windows cụ thể bằng `winver` trước khi chọn máy nghiệm thu. [Build đích Windows từ Mac](https://learn.microsoft.com/en-us/dotnet/core/tools/sdk-errors/netsdk1100) · [SDK macOS Arm64](https://dotnet.microsoft.com/en-us/download/dotnet/10.0) · [Hỗ trợ .NET trên Windows](https://learn.microsoft.com/en-us/dotnet/core/install/windows)

## Chạy, build và debug

Xem [hướng dẫn macOS và Windows](HUONG_DAN_RUN_BUILD_DEBUG.md) để chạy model, đặt breakpoint, chạy test C#, publish và nạp bộ chạy local cho cấu hình Debug.

Xem [hướng dẫn train AI local](docs/HUONG_DAN_TRAIN_AI_LOCAL.md) để chọn rõ dữ liệu, tạo thư mục theo lần train, so sánh baseline và xác minh model–report trước khi staging.

Xem [hướng dẫn vẽ trong WinForms và CLI](HUONG_DAN_WINDOWS.md). Các lựa chọn mũi, hướng và mật độ thử nằm trong [hướng dẫn vải và mũi thêu](HUONG_DAN_VAI_VA_MUI.md).
