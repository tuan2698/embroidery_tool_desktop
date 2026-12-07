# Thiết kế giao diện & Đánh giá UI Engine thương mại

**Cập nhật · 07/12/2026.** Tài liệu này đánh giá thực trạng giao diện WinForms hiện tại, phân tích chuyên sâu việc lựa chọn **UI Engine** để nâng tầm ứng dụng lên chuẩn thương mại chuyên nghiệp, và mô tả bố cục màn hình mới hỗ trợ đầy đủ: **Chỉnh vùng chi tiết**, **Đọc/Sửa/Xuất đa định dạng file thêu**, và **Tối giản ảnh sang mẫu thêu**. *(Đã loại bỏ toàn bộ nội dung liên quan đến Microsoft Store/MSIX.)*

---

## 1. Đánh giá thực trạng giao diện hiện tại

Mã nguồn WinForms (`winforms/src/MauTheu.WinForms`) đã triển khai được các chức năng nền tảng (bố cục 3 cột, `PlanCanvas`, `RegionList`, `RegionSettingsDialog`, đa ngôn ngữ EN/VI), **nhưng chưa đủ chỉn chu để bán thương mại** vì 4 giới hạn cốt lõi của WinForms thuần (`USER32/GDI+`):

1. **Thẩm mỹ cổ điển, thiếu độ sắc nét & cảm giác phần mềm thiết kế hiện đại:** Control chuẩn của WinForms (Button, ListView, ComboBox, NumericUpDown) vẫn mang phong cách Windows cũ, khó tùy biến bo góc, shadow nhẹ, icon vector sắc nét, dark/light theme hoặc thanh thuộc tính gọn gàng kiểu Photoshop/Hatch/Wilcom.
2. **Hiệu năng Canvas GDI+ bị giới hạn bởi CPU:** Khi hiển thị **mô phỏng sợi chỉ 3D thực tế** (hàng chục nghìn đoạn mũi thêu có ánh sáng bóng chỉ) hoặc **Stitch Simulator** chạy tua 60 fps ở mức zoom lớn, GDI+ rất dễ giật lag và răng cưa.
3. **Bất tiện lớn khi dev trên macOS:** Chủ dự án phát triển trên **MacBook M3**, nhưng WinForms không thể chạy/mở cửa sổ trên macOS — mỗi lần chỉnh giao diện vài pixel lại phải build gửi sang máy Windows test, làm tốc độ đánh bóng UI cực kỳ chậm!
4. **Chưa có bố cục thích ứng đa định dạng & chế độ tối giản ảnh:** Cần thêm thanh chuyển chế độ `Object / Stitch`, hộp thoại quy đổi bảng màu chỉ (Madeira/Isacord/Brother), nút 1-click **"Tối giản sang mẫu thêu"**, và trình phát mô phỏng đường kim (**Stitch Player**).

---

## 2. Nghiên cứu & So sánh các UI Engine cho .NET 10 (Phần 4)

Dựa trên kiến trúc Clean Architecture hiện tại (`MauTheu.Domain` và `MauTheu.Application` **độc lập 100% với WinForms**), dự án có thể nâng cấp hoặc thay thế tầng UI mà **giữ nguyên toàn bộ lõi nghiệp vụ C# và Python Engine**.

| Tiêu chí | Phương án 1: **Avalonia UI + SkiaSharp** *(Khuyên dùng mạnh nhất)* | Phương án 2: **WinForms + AntdUI / Krypton + SkiaSharp** *(Nâng cấp ngắn hạn)* | Phương án 3: **WPF + WPF-UI (Fluent) + SkiaSharp** | Phương án 4: **Tauri / Electron (Web UI React/Vue)** |
|---|---|---|---|---|
| **Thẩm mỹ & Độ chỉn chu thương mại** | **Rất cao** (Fluent/Semi/SukiUI theme hiện đại, Dark/Light mode, icon SVG sắc nét, dock panels giống app CAD/Hatch). | **Khá** (AntdUI/Krypton làm WinForms đẹp hơn rõ rệt, nhưng vẫn dính giới hạn layout/DPI của Win32). | **Rất cao** (Fluent Design chuẩn Windows 11). | **Rất cao** (CSS/Tailwind không giới hạn). |
| **Chạy & Debug UI trực tiếp trên MacBook M3** | **CÓ (Native 100% qua Metal/Skia!)** — sửa UI và xem ngay lập tức trên Mac, publish `.exe` cho Windows! | **KHÔNG** (chỉ chạy trên Windows). | **KHÔNG** (chỉ chạy trên Windows). | **CÓ** (chạy cả Mac & Windows). |
| **Render 3D sợi chỉ & Stitch Simulator (60fps)** | **Xuất sắc** — `SkiaSharp` tích hợp sẵn GPU (DirectX trên Win / Metal trên Mac), vẽ mượt 50.000+ mũi thêu. | **Tốt** nếu nhúng `SKGLControl` (SkiaSharp) thay cho `PlanCanvas` GDI+. | **Xuất sắc** (SkiaSharp / DirectX). | **Tốt** (Canvas 2D / WebGL), nhưng tốn RAM hơn. |
| **Tái sử dụng code C# `Domain` / `Application` / `Infrastructure`** | **100%** (giữ nguyên toàn bộ solution `.NET 10` và P/Invoke Win32 trong `EmbroideryTransfer` cho Windows!). | **100%** (ít phải viết lại nhất). | **100%**. | **0%** (phải viết lại toàn bộ C# sang Rust/TypeScript hoặc bọc IPC phức tạp). |
| **Giấy phép thương mại** | **MIT** (miễn phí 100% cho thương mại, kể cả `SkiaSharp` MIT & `Semi.Avalonia` MIT). | `AntdUI` (Apache-2.0), `Krypton` (BSD-3), `SkiaSharp` (MIT). *(Tránh DevExpress/Syncfusion nếu chưa muốn trả phí bản quyền hàng năm).* | `WPF-UI` (MIT), `SkiaSharp` (MIT). | MIT/Apache-2.0. |
| **Dung lượng & RAM khi chạy** | Nhẹ (~60–80 MiB .NET self-contained, RAM thấp). | Nhẹ nhất. | Nhẹ (~70 MiB). | Nặng hơn với Electron; Tauri nhẹ nhưng đổi hoàn toàn stack công nghệ. |

### Khuyến nghị lộ trình UI thực tế (2 bước an toàn)

1. **Bước đi chiến lược cho bản Thương mại v1.0 — Chuyển tầng UI sang `Avalonia UI (v11+) + SkiaSharp` (dùng bộ theme MIT như `Semi.Avalonia` hoặc `FluentAvalonia`):**
   - **Lý do quyết định:**
     - **Giải phóng tốc độ phát triển trên MacBook M3:** Dev, tinh chỉnh pixel, test dark/light mode, test Stitch Simulator 3D và kiểm tra UI song ngữ EN/VI **ngay trực tiếp trên macOS**, rồi build `.exe` Windows x64 sạch sẽ (chỉ phần `EmbroideryTransfer` gọi Win32 API được bảo vệ bằng `OperatingSystem.IsWindows()`).
     - **Đạt chuẩn thẩm mỹ phần mềm thiết kế chuyên nghiệp** (tương đương Hatch Embroidery / Affinity / Figma) mà **0 đồng phí bản quyền** (MIT).
     - **Tận dụng 100% `MauTheu.Domain`, `MauTheu.Application`, `MauTheu.Infrastructure` và toàn bộ bộ test xUnit hiện có.**
     - Dễ dàng mở rộng bản **macOS thương mại** sau này nếu khách hàng có nhu cầu!
2. **Phương án dự phòng cực nhanh (nếu muốn giữ WinForms để ra bản thử nghiệm xưởng trong 1–2 tuần):**
   - Giữ `MauTheu.WinForms`, thay `PlanCanvas` GDI+ bằng **`SkiaSharp.Views.WindowsForms` (`SKGLControl`)** để render sợi chỉ 3D mượt, và khoác giao diện mới bằng **`AntdUI`** (Apache-2.0 — bộ control hiện đại, bo góc, hỗ trợ DPI & dark/light cho WinForms). Tuy nhiên vẫn không chạy/debug UI được trên MacBook M3.

> [!TIP]
> **Nguyên tắc Clean Architecture:** Dù chọn **Avalonia UI** (khuyến nghị) hay nâng cấp WinForms, tuyệt đối không viết logic tính toán thêu hay gọi Python trong tầng View/Code-behind. Toàn bộ state đi qua **ViewModel (`CommunityToolkit.Mvvm`) → `MauTheu.Application` → `MauTheu.Domain`**.

---

## 3. Thiết kế bố cục Workspace chuyên nghiệp (Chuẩn phần mềm thêu hiện đại)

Lấy cảm hứng workflow từ **Wilcom Workspace**, **Hatch Embroidery 4**, **Embird Studio** và **BERNINA 9** nhưng tối giản cho người mới vẫn dùng được trong 3 bước:

### Các khu vực chức năng trên màn hình chính

| Khu vực | Nội dung & Trải nghiệm người dùng |
|---|---|
| **1. Thanh Top Command Bar (Gọn, 1 dòng)** | • **Mở file** (Hỗ trợ cả Ảnh `PNG/JPG/WebP/SVG/PDF...` lẫn File thêu `PES/DST/JEF/EXP/VP3/U01/MTHEU`)<br>• **Huy hiệu Chế độ (`OBJECT` / `STITCH` / `INDUSTRIAL`)** tự động đổi theo file đang mở<br>• Nút nổi bật **"Tối giản sang mẫu thêu"** (tự sáng lên kèm badge gợi ý khi AI phát hiện ảnh mờ/nhiều màu/ảnh chân dung)<br>• Nút chính **"Xuất file thêu…"** (chọn đa định dạng + Phiếu thêu PDF) & Nút phụ **"Vẽ vào PE-DESIGN / Wilcom"** (chỉ hiện trên Windows khi phát hiện phần mềm đích)<br>• Chuyển ngôn ngữ nhanh `VI / EN`, Chế độ Sáng/Tối, nút **Hỗ trợ & Báo lỗi (1-click Diagnostic)**. |
| **2. Panel Trái (Thiết lập đầu vào & Vật liệu)** | • Thẻ thông tin file nguồn + Cảnh báo chất lượng ảnh (Độ phân giải, Số màu phát hiện, Độ phức tạp)<br>• **Kích thước thêu** (Rộng/Cao mm, khóa tỷ lệ, chọn nhanh khung thêu chuẩn `100×100`, `130×180`, `200×300`)<br>• **Loại vải** (6 preset V2 — hiện rõ 4 thông số thực tế sẽ áp dụng: Mật độ phủ, Lớp lót, Bù co, Chồng mép)<br>• **Độ dày tổng thể** (`Thoáng` / `Chuẩn xưởng` / `Dày đậm`)<br>• **Bảng màu chỉ & Quy đổi hãng chỉ** (`Madeira`, `Isacord`, `Brother`, `Janome`, gộp màu nhanh). |
| **3. Canvas Trung tâm (SkiaSharp GPU 60fps)** | • 4 chế độ xem chuyển mượt, giữ nguyên zoom/pan:<br>&nbsp;&nbsp;1. **Ảnh gốc** · 2. **Kế hoạch vùng (Vector + Hướng mũi)** · 3. **Mô phỏng sợi chỉ 3D (TrueView)** · 4. **So sánh trượt Đôi (Split Before/After)**<br>• **Thanh công cụ nhanh nổi trên Canvas:** Zoom, Fit, Bật/tắt Lưới mm, Bật/tắt Đường nhảy/Cắt chỉ (`JUMP`/`TRIM`), Bật/tắt Khung thêu, Công cụ **Click ẩn/xóa vùng nền thừa**.<br>• **Thanh Stitch Simulator ở đáy Canvas:** Nút Play/Pause, thanh trượt tốc độ, tua từng mũi hoặc từng màu để thợ kiểm tra trực quan **mũi lót chạy trước → mũi phủ xuyên suốt** ngay trong app trước khi xuất ra máy thêu! |
| **4. Panel Phải (Thứ tự thêu & Thuộc tính — Format-Aware)** | • **Tab 1 · Thứ tự thêu (Color-Object Sequence):** Nhóm theo khối màu, kéo thả đổi thứ tự thêu, hiện số mũi & số lần cắt chỉ của từng khối, mắt ẩn/hiện từng vùng.<br>• **Tab 2 · Thuộc tính vùng / khối (Inspector):** Tự động thích ứng theo `FormatCapabilities` ([HO_TRO_DA_DINH_DANG_FILE_THEU.md](docs/HO_TRO_DA_DINH_DANG_FILE_THEU.md#4-thiết-kế-giao-diện-thích-ứng-theo-định-dạng-file-format-aware-adaptive-ui)) — hiện đầy đủ thông số mũi ở `Object Mode`, và hiện nút *"Tái dựng vùng đối tượng"* + công cụ sửa mũi ở `Stitch Mode`. |
| **5. Thanh trạng thái đáy (Status Bar)** | Hiển thị tức thời: **Kích thước (mm)** · **Tổng số mũi** · **Số màu / Số lần đổi chỉ** · **Số lần cắt chỉ (`TRIM`)** · **Ước tính thời gian thêu** (tính theo tốc độ 700–800 mũi/phút). |

---

## 4. Quy chuẩn thị giác & Thiết kế (Design System)

- **Chế độ màu:** Hỗ trợ cả **Light Mode** (mặc định cho xưởng nhiều ánh sáng: nền `#F4F6F8`, bề mặt `#FFFFFF`, nhấn `#0F766E`) và **Dark Mode** (cho thợ thiết kế làm lâu ban đêm: nền `#16191D`, bề mặt `#1F242B`, canvas xám trung tính `#2A2F38` để nổi bật cả chỉ trắng lẫn chỉ đen!).
- **Typography & Spacing:** `Segoe UI Variable` / `Inter` (hỗ trợ đầy đủ dấu tiếng Việt), thang khoảng cách `4 / 8 / 12 / 16 / 24 px`, mọi ô nhập số đều có đơn vị (`mm`, `°`, `%`) rõ ràng.
- **Hiển thị 3D Sợi chỉ (Realistic Stitch Rendering bằng SkiaSharp):** Mỗi đoạn mũi thêu được vẽ có độ rộng thực `0.35–0.40 mm` theo tỷ lệ zoom, có chuyển sắc sáng giữa thân sợi và đổ bóng tối nhẹ hai đầu lỗ kim (simulated cylindrical thread shading) + màu chỉ sáng hơn ở lớp phủ trên cùng — giúp người dùng nhìn vào là thấy ngay **độ dày, hướng ánh chỉ và chỗ bị hở vải** trước khi đem đi thêu thật!

## 5. Tài liệu tham khảo UI Engine & Stitch Rendering

- [Avalonia UI — Cross-Platform .NET UI Framework (MIT)](https://avaloniaui.net/)
- [Semi.Avalonia — Modern Commercial-Ready Theme for Avalonia (MIT)](https://github.com/irihitech/Semi.Avalonia)
- [SkiaSharp — 2D GPU Graphics for .NET (MIT)](https://github.com/mono/SkiaSharp)
- [AntdUI — Modern WinForms UI Library (Apache-2.0, phương án dự phòng WinForms)](https://github.com/AntdUI/AntdUI)
- [Ink/Stitch Realistic Preview Rendering Technique](https://inkstitch.org/docs/visualize/)
