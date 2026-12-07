# Kiến trúc tính năng KEY: Đọc, Chỉnh sửa & Xuất đa định dạng file thêu (kèm giao diện thích ứng theo định dạng)

**Mục đích:** Đây là tính năng trọng tâm (KEY feature) biến ứng dụng từ công cụ chỉ xuất PES một chiều thành **phần mềm biên tập & chuyển đổi mẫu thêu đa định dạng hoàn chỉnh** cho xưởng thêu VN và quốc tế. Tài liệu này phân tích kỹ khả năng kỹ thuật thực tế của từng định dạng (bao gồm nghiên cứu sâu `.EMB` của Wilcom), kiến trúc dữ liệu chung, và quy tắc hiển thị giao diện thích ứng (Format-Aware UI).

---

## 1. Phân loại bản chất các định dạng file thêu trên thị trường

Trong ngành thêu vi tính, mọi định dạng file đều thuộc một trong **3 nhóm bản chất khác nhau hoàn toàn** — UI và engine **bắt buộc phải phân biệt 3 nhóm này** để không làm sai lệch kỳ vọng người dùng:

| Nhóm | Bản chất dữ liệu bên trong | Định dạng tiêu biểu | Khả năng đọc/ghi bằng thư viện mở |
|---|---|---|---|
| **Nhóm 1 · Project gốc tham số (Object / Parametric)** | Lưu **hình học vector + thông số tạo mũi** (loại mũi Tatami/Satin/Run, góc, mật độ, underlay, pull comp, ảnh nguồn, thứ tự lớp). Kéo giãn kích thước → **tự tính lại mật độ mũi chuẩn**. | **`.mtheu`** *(định dạng gốc đề xuất của app)*, `.svg` (có metadata thêu kiểu Ink/Stitch). | **100% toàn quyền đọc/ghi/chỉnh sửa mọi thuộc tính.** |
| **Nhóm 2 · Định dạng máy (Stitch File — Điểm kim)** | Chỉ lưu **tọa độ từng mũi kim `(x, y)` và lệnh máy (`STITCH`, `JUMP`, `TRIM`, `COLOR_CHANGE`, `STOP`, `END`)**. Chia làm 2 nhánh:<br>• **2A (Có màu):** lưu RGB hoặc mã chỉ hãng.<br>• **2B (Không màu — công nghiệp):** chỉ lưu lệnh dừng đổi chỉ (`STOP`), màu đi kèm qua file phụ `.EDR`/`.INF`. | **2A:** `.PES`, `.PEC`, `.JEF`, `.VP3`, `.VIP`, `.HUS`, `.XXX`, `.SEW`, `.PCS`<br>**2B:** `.DST` (Tajima), `.EXP` (Melco/Bernina), `.U01` (Barudan), `.TAP`, `.TBF`, `.DSB` | **Hỗ trợ rộng rãi qua `pyembroidery` (MIT)** — đọc ~46 định dạng, ghi ~20 định dạng máy phổ biến nhất! |
| **Nhóm 3 · Định dạng gốc độc quyền của hãng (Proprietary Object Master)** | Lưu đối tượng tham số, chữ vector, branching, mã hóa nhị phân nội bộ theo từng phiên bản phần mềm của hãng. | **`.EMB`** (Wilcom), `.ART` (BERNINA), `.PXF` (Tajima Pulse), `.OFM` (Melco), phần object nội bộ trong `.PES` v10/11. | **KHÔNG có thư viện mã nguồn mở nào đọc/ghi đầy đủ object.** Cần phân tích giải pháp hợp pháp riêng (xem Mục 2). |

---

## 2. Nghiên cứu chuyên sâu về `.EMB` (Wilcom) & Các định dạng độc quyền

### Sự thật kỹ thuật & pháp lý về `.EMB`
1. **Cấu trúc nội bộ:** File `.EMB` của Wilcom là định dạng nhị phân độc quyền đóng nguồn (dựa trên OLE Compound File Storage kết hợp khối đối tượng nén/mã hóa thay đổi liên tục giữa các đời `e1`, `e2`, `e3`, `e4`, `Digital Edition`, `2025`, `2026`). Wilcom **không công bố đặc tả `.EMB`**.
2. **Thư viện mã nguồn mở:** Cả **`pyembroidery`** (Python, MIT) lẫn **`libembroidery`** (C/C++, Zlib) đều **KHÔNG hỗ trợ đọc hay ghi file `.EMB` dạng đối tượng** ([EmbroidePy/pyembroidery](https://github.com/EmbroidePy/pyembroidery), [Embroidermodder/libembroidery](https://github.com/Embroidermodder/libembroidery)).
3. **Rủi ro nếu tự reverse-engineer `.EMB` để ghi file giả:**
   - Rất dễ gây crash hoặc lỗi mở file trên các phiên bản Wilcom khác nhau.
   - Vi phạm điều khoản bản quyền/EULA nếu bẻ khóa cấu trúc mã hóa thương mại của Wilcom.

### 3 Phương án xử lý thực tế, hợp pháp & hiệu quả cho khách dùng Wilcom `.EMB`

| Phương án | Cơ chế hoạt động | Mức độ khả thi | Giai đoạn triển khai |
|---|---|---|---|
| **Phương án 1 · Chuẩn công nghiệp `.DST` + `.EDR`/`.INF` & `.PES` v6 + `.SVG` (Khuyên dùng cho v1)** | Wilcom mở trực tiếp `.DST` (tự động đọc kèm `.EDR` để giữ nguyên màu chỉ!), `.PES` v6 (đủ màu RGB 24-bit), và `.SVG` (để chuyển thành đối tượng vector gốc trong Wilcom). Khi người dùng có file `.EMB` cũ muốn sửa bằng app ta: hướng dẫn 1 bước *File → Export Machine File (`.DST`/`.PES`)* hoặc mở qua cầu nối Wilcom. | **100% ổn định, 0 rủi ro pháp lý, chạy offline.** | **Phase ngay lập tức (v1)** |
| **Phương án 2 · Đọc phần Stitch/Preview nhúng hoặc gọi Wilcom TrueSizer / Wilcom EWA API (Nếu có bản quyền)** | • **Wilcom Embroidery Web API (EWA):** API thương mại chính thức của Wilcom cho phép chuyển đổi/sinh `.EMB` hợp pháp qua server (có phí license theo lượt/năm từ Wilcom).<br>• **Tích hợp máy đã cài Wilcom:** Nếu khách đang cài sẵn Wilcom trên máy Windows, hỗ trợ mở/nhập mẫu qua đường chính thức (Import `.PES`/`.DST`/`.SVG`) thay vì hack nhị phân `.EMB`. | Khả thi khi đã có doanh thu lớn để mua đối tác Wilcom API (v2/v3). | **Sau v1 (Enterprise / Pro tier)** |
| **Phương án 3 · Tái nhận diện đối tượng từ file mũi (`Stitch-to-Object`) khi mở `.DST`/`.PES`** | Khi người dùng mở file thêu có sẵn (`.PES`, `.DST`, `.JEF`...) để chỉnh sửa, app phân tách thành **Stitch Blocks** (theo màu & lệnh nhảy) và cung cấp nút **"Chuyển sang vùng chỉnh sửa (Re-digitize Block)"** để tái tạo hình học biên dạng + loại mũi (`Tatami`/`Satin`/`Run`) + góc, cho phép đổi mật độ, tăng độ dày, thêm underlay và xuất lại sạch sang bất kỳ định dạng máy nào! | **Khả thi cao, tạo lợi thế cạnh tranh lớn** (vì tận dụng chính engine phân tích & model AI của app). | **Phase 2 (v1.5)** |

---

## 3. Ma trận hỗ trợ định dạng file thêu mục tiêu (Full Format Support Matrix)

| Định dạng | Hãng / Dòng máy | Đọc (Import) | Chỉnh sửa trên UI | Ghi (Export) | Lưu màu chỉ | File màu phụ / Bảng màu chuẩn |
|---|---|:---:|:---:|:---:|:---:|---|
| **`.mtheu`** *(Mới)* | Định dạng dự án gốc của app (ZIP + JSON + ảnh nguồn) | Có | **Toàn bộ tham số đối tượng** | Có | Full RGB + mã chỉ | Lưu đầy đủ thông số từng vùng, ảnh gốc, preset vải, lịch sử sửa. |
| **`.pes`** (v6 / v1) | Brother, Baby Lock | Có | Stitch blocks / Re-object | Có | Có (v6: 24-bit RGB; v1: bảng 64 màu PEC) | Bảng màu **Brother** (tự ánh xạ hoặc giữ RGB v6). |
| **`.dst`** | Tajima & **90% máy thêu công nghiệp VN** | Có | Stitch blocks / Re-object | Có | **Không** (chỉ `STOP`) | **Bắt buộc hỗ trợ đọc/ghi kèm `.EDR` hoặc `.INF`** + xuất **Phiếu sản xuất PDF (Production Sheet)** in thứ tự màu chỉ cho thợ đứng máy! |
| **`.jef`** | Janome, Elna | Có | Stitch blocks / Re-object | Có | Có | Ánh xạ tự động sang **bảng chỉ Janome** (`pyembroidery` có sẵn palette). |
| **`.exp`** | Melco, BERNINA | Có | Stitch blocks / Re-object | Có | Không (hoặc qua `.INF`/`.EDR`) | Hỗ trợ kèm `.INF`/`.EDR` để giữ thứ tự màu khi mở lại. |
| **`.vp3`** | Husqvarna Viking, Pfaff | Có | Stitch blocks / Ước tính vùng | Có, có thể cần xác nhận thay đổi cách biểu diễn jump | RGB | Kiểm tra đọc lại phần di chuyển qua khoảng trống. |
| **`.hus`** | Husqvarna Viking | Có | Stitch blocks / Ước tính vùng | Chuyển sang định dạng khác | Bảng màu gốc | Thư viện upstream cung cấp bộ đọc. |
| **`.xxx`** | Singer, Compucon | Có | Stitch blocks / Re-object | Có | Có | RGB / Singer palette. |
| **`.u01`** | Barudan (máy công nghiệp phổ biến VN) | Có | Stitch blocks / Re-object | Có | Chỉ `STOP` / mã kim | Hỗ trợ lệnh máy Barudan, xuất kèm phiếu màu PDF. |
| **`.pec` / `.sew` / `.pcs`** | Brother cũ / Janome cũ / Pfaff cũ | Có | Stitch blocks | Có (`PEC`) | Có (bảng giới hạn) | Cảnh báo tự động khi số màu vượt giới hạn định dạng cũ. |
| **`.svg`** | Vector chuẩn (PE-DESIGN / Ink/Stitch / Corel / Illustrator) | Có | **Vector / Tham số đối tượng** | Có | Full RGB | Xuất đường bao sạch (lỗ theo `evenodd`) để mở sửa đối tượng trong PE-DESIGN / Wilcom. |
| **`.emb`** | Wilcom EmbroideryStudio | **Chưa hỗ trợ đọc object trực tiếp** *(xem Mục 2)* | Qua cầu nối `.DST`+`.EDR` / `.PES` / `.SVG` | **Không ghi giả nhị phân** *(tích hợp API chính hãng ở v2+)* | — | Hiển thị hướng dẫn rõ ràng trong hộp thoại mở/xuất khi người dùng chọn đích Wilcom. |

---

## 4. Thiết kế Giao diện thích ứng theo định dạng file (Format-Aware Adaptive UI)

Đây là yêu cầu then chốt: **giao diện chỉnh sửa phải tự động biến đổi tương ứng với loại file đang mở hoặc định dạng đích đang chọn**, giúp người dùng thấy rõ mình chỉnh được gì, cái gì sẽ được bảo toàn khi xuất, và không bị nhầm lẫn giữa chế độ đối tượng (Object Mode) với chế độ điểm kim (Stitch Mode).

### A. 3 Chế độ làm việc rõ ràng trên Workspace (Document Mode Badge)

Ngay trên thanh tiêu đề/toolbar của tài liệu đang mở, hiển thị huy hiệu trạng thái rõ ràng:

1. **Chế độ Đối tượng (`OBJECT MODE` — mở ảnh PNG/JPG/SVG hoặc file `.mtheu`):**
   - **Panel bên trái (Thiết lập mẫu):** Khổ rộng/cao (mm), Loại vải (tự động điền mật độ + underlay + pull comp), Chế độ tối giản ảnh (nếu ảnh nhiễu), Định dạng xuất đích (Target Format Profile).
   - **Canvas trung tâm:** 4 lớp bật/tắt nhanh: *Ảnh gốc* · *Kế hoạch vùng (Vector)* · *Mô phỏng sợi chỉ 3D (Realistic Stitch View)* · *Stitch Simulator (chạy tua đường kim theo thời gian thực để soi thứ tự phủ & phát hiện cắt chỉ)*.
   - **Panel bên phải (Inspector đầy đủ):**
     - Danh sách vùng nhóm theo khối màu (kéo thả đổi thứ tự thêu, nút ẩn/xóa vùng nền thừa).
     - Chỉnh chi tiết từng vùng: Loại mũi (`Tatami` / `Satin` / `Run`), Mật độ (mm), Chiều dài mũi, Góc mũi (hoặc tự động theo trục cong), Hướng tiến xuyên suốt (`Top→Bottom` / `Left→Right`), Lớp lót (`None` / `Center Run` / `Edge Run` / `Edge + Tatami` / `Double Zig-Zag`), Bù co (`Pull Comp mm`), Chồng mép (`Overlap mm`).
     - **Bảng quy đổi mã chỉ (Thread Chart Matcher):** Chọn hãng chỉ xưởng đang dùng (**Madeira Polyneon**, **Isacord**, **Brother**, **Janome**, **DMS/Sakura**) → tự hiện mã số cuộn chỉ gần nhất (theo Delta-E CIELAB).

2. **Chế độ Điểm kim có màu (`STITCH MODE · COLORED` — mở file `.PES`, `.JEF`, `.VP3`, `.HUS`, `.XXX`):**
   - **Banner thông báo rõ:** *"Đang mở file điểm kim (`.PES`). Chỉnh sửa trực tiếp áp dụng trên khối mũi; bấm **Tái dựng vùng đối tượng** để chỉnh mật độ/lớp lót lại từ đầu."*
   - **Các công cụ bật sẵn (Stitch-Level Tools):**
     - Danh sách **Khối màu & Thứ tự thêu (Color Blocks)**: kéo thả đổi thứ tự màu, đổi mã màu chỉ theo bảng màu hãng tương ứng với định dạng (ví dụ mở `.JEF` ưu tiên hiện bảng **Janome**, mở `.PES` hiện bảng **Brother**), gộp 2 khối màu liên tiếp.
     - **Chỉnh sửa mũi trực tiếp:** Xoay, lật gương, cắt/xóa khối mũi, xóa mũi nhảy/mũi ngắn vụn (`< 0.3 mm`), chèn/xóa lệnh `TRIM` (cắt chỉ), tối ưu hóa điểm nhảy.
     - **Đổi kích thước có cảnh báo mật độ:** Cho phép scale trong khoảng an toàn (`±15–20%`); nếu kéo quá `±20%`, hiện cảnh báo *"Đổi kích thước lớn trên file điểm kim sẽ làm thưa hoặc đóng cục chỉ — nên dùng tính năng Tái dựng vùng"*.
     - **Nút chuyển đổi (Convert & Re-Export):** Lưu đè hoặc xuất sang bất kỳ định dạng nào khác (`.DST`, `.PES`, `.JEF`, `.EXP`, `.U01`...).
   - **Các ô tham số bị ẩn hoặc khóa có chú thích:** Mật độ hàng Tatami / Underlay / Pull Comp được ẩn mặc định ở chế độ điểm kim, chỉ mở sáng sau khi người dùng chọn 1 khối và bấm **"Tái dựng vùng chỉnh sửa"** (Re-digitize).

3. **Chế độ Điểm kim công nghiệp không màu (`STITCH MODE · INDUSTRIAL` — mở file `.DST`, `.EXP`, `.U01`):**
   - **Tự động tìm file màu đi kèm:** Khi mở `mau.dst`, app tự kiểm tra có `mau.edr` hoặc `mau.inf` cùng thư mục không để nạp đúng màu gốc. Nếu không có, gán bảng màu tương phản dễ nhìn (`Stop #1, Stop #2...`) và hiển thị nhãn *"Chưa có file màu `.EDR` — đang dùng màu hiển thị tạm"*.
   - **UI đặc thù cho xưởng công nghiệp:**
     - Hiển thị rõ **Số hiệu kim / Color Stop (#1..#15)**, tổng số mũi, số lần cắt chỉ (`TRIM`), số lần nhảy (`JUMP`), kích thước khung (Hoop boundary check).
     - Cho phép người dùng gán lại màu chỉ thực tế cho từng `Stop` để xem mô phỏng thật → khi xuất lưu `.DST` sẽ **tự động xuất kèm file `.EDR`** (tùy chọn bật mặc định) + **nút In/Xuất Phiếu Thêu PDF (Production Worksheet)** chứa hình xem trước, kích thước mm, tổng mũi, và bảng thứ tự chỉ `#1 → #N`.

### B. Panel "Cài đặt theo Định dạng xuất đích" (Target Format Profile)

Khi người dùng chọn định dạng xuất đích trước khi bấm Xuất, panel xuất tự động đổi các tùy chọn tương thích:

| Đích xuất đang chọn | Tùy chọn hiển thị riêng trên UI | Kiểm tra ràng buộc tự động trước khi ghi file |
|---|---|---|
| **Brother `.PES`** | Phiên bản PES (`v6 - RGB chuẩn` mặc định / `v1 - Máy đời cũ`), Khung thêu Brother (`100×100`, `130×180`, `160×260`, `200×300 mm`), Ánh xạ bảng chỉ Brother. | Cảnh báo nếu vượt khung đã chọn; với PES v1 cảnh báo lượng tử hóa màu sang 64 màu PEC. |
| **Tajima `.DST`** | Tùy chọn `Xuất kèm file màu .EDR`, `Xuất Phiếu Thêu PDF`, Ngưỡng chèn `TRIM` (mặc định `1.8 mm`, tối ưu cho máy cắt chỉ tự động hay cắt tay), Số mũi nhảy kích hoạt cắt chỉ (thường 3 jump cho máy Tajima). | Cảnh báo nếu một mũi đơn dài vượt `12.1 mm` (giới hạn phần cứng khung mã hóa byte của Tajima DST). |
| **Janome `.JEF`** | Khung thêu Janome (`Hoop A / B / Giga`), Bảng chỉ Janome. | Kiểm tra giới hạn số màu và kích thước khung Janome. |
| **Barudan `.U01`** | Ngưỡng cắt chỉ máy Barudan, Xuất kèm Phiếu Thêu PDF. | Kiểm tra giới hạn bước kim Barudan. |
| **Wilcom Workflow (`.DST`+`.EDR` / `.PES` / `.SVG`)** | Chọn xuất **File mũi sẵn thêu** (`.DST`+`.EDR` hoặc `.PES` v6) hay **Đường bao vector để số hóa tiếp trong Wilcom** (`.SVG` tách lớp theo màu). | Ghi chú rõ sự khác nhau giữa mở file mũi và mở vector trong Wilcom. |
| **Dự án gốc `.mtheu`** | Lưu kèm ảnh gốc độ phân giải đầy đủ (Embedded Artwork) + toàn bộ vùng & cài đặt. | Không giới hạn khổ/màu; mở lại trên mọi máy đều sửa tiếp được 100%. |

---

## 5. Kiến trúc dữ liệu đề xuất cho Domain (`MauTheu.Domain`)

Để Clean Architecture hỗ trợ mượt cả 3 chế độ mà không viết rối code UI:
- Tách rõ **`EmbroideryDocument`** làm root model chung, chứa:
  - `DocumentMode`: `ParametricObject` | `ColoredStitch` | `IndustrialStitch`
  - `SourceFormat`: enum đầy đủ (`Mtheu`, `Image`, `Svg`, `Pes`, `Dst`, `Jef`, `Exp`, `Vp3`, `Hus`, `Xxx`, `U01`...)
  - `ObjectPlan` (nullable — có khi ở `ParametricObject` hoặc đã Re-digitize)
  - `StitchBlocks` (danh sách khối mũi thực tế đã giải mã/sinh ra: danh sách điểm `(x, y, cmd)`, màu, mã chỉ hãng, thống kê `StitchCount`, `TrimCount`, `JumpCount`, `BoundsMm`)
  - `FormatCapabilities`: đối tượng mô tả quyền chỉnh sửa của định dạng hiện tại (`CanEditRegionParams`, `HasNativeColors`, `RequiresCompanionColorFile`, `SupportedThreadCharts`, `MaxStitchLengthMm`) → **UI bind trực tiếp vào `FormatCapabilities`** để tự ẩn/hiện control chính xác, không viết `if (ext == ".dst")` rải rác khắp UI!

## 6. Hành vi Phase C trong WinForms

- **Tệp → Mở ảnh hoặc file thêu** mở ảnh, dự án và file điểm kim. Sau khi phân tích ảnh, **Mở mũi thêu đã tạo** đưa kết quả vào cùng bộ chỉnh mũi. Bộ chỉnh mũi giữ thứ tự khối, gán màu, kiểm tra mũi nhảy và xuất phiếu PDF. Các định dạng đích có mất dữ liệu hoặc thay đổi lệnh máy yêu cầu xác nhận ngay trước khi xuất.
- **Lưu dự án** ghi ZIP gồm `project.json` phiên bản 1 và `assets/original` nếu có ảnh gốc. Manifest giữ kiểu nguồn, hình học, cài đặt và chỉnh sửa theo vùng, thứ tự/lớp hiển thị, khung, bảng chỉ và khối mũi. Tọa độ mũi là mm tuyệt đối, X sang phải, Y xuống dưới. Giới hạn JSON 64 MiB, ảnh 128 MiB. Ứng dụng vẫn đọc JSON kế hoạch phiên bản 1 và JSON kế hoạch .NET cũ.
- **Wilcom** nhận mũi từ DST kèm EDR hoặc PES v6, và nhận đường bao để số hóa qua SVG. Với bản gốc EMB, xuất qua Wilcom trước.
- Khung và màu gốc giữ trạng thái chưa rõ khi nguồn thiếu dữ liệu. Bảng màu hãng và tệp màu đi kèm giữ nguồn thông tin riêng. Ước tính vùng từ khối mũi giữ nguyên lệnh mũi gốc.
- Nhập artwork `PNG`, `JPG/JPEG`, `WebP`, `BMP`, `TIFF`, `GIF` (khung đầu), `PDF` (trang đầu), `AI` có PDF tương thích, `DXF` hình học 2D, và `SVG` thuần vector (dùng `skia-pathops` BSD-3-Clause + `svgelements` MIT mặc định, không dùng GEOS; chỉ rasterize SVG phức tạp có filter/gradient qua `resvg-py`) đều được hỗ trợ. Bộ codec đọc đường bao SVG qua `svgelements` và xuất SVG độc lập với GEOS. AVIF, HEIC và EPS chưa bật.
- [Kiểm toán runtime Windows x64 và những quyết định còn mở](PHASE_C_RUNTIME_AUDIT.md).

## 7. Tài liệu tham khảo chuẩn

- [EmbroidePy / pyembroidery — Format Support & API Specification](https://github.com/EmbroidePy/pyembroidery) (MIT License)
- [Embroidermodder / libembroidery — Format Notes](https://github.com/Embroidermodder/libembroidery)
- [Ink/Stitch — Supported File Formats & Color Files (EDR/INF)](https://inkstitch.org/docs/file-formats/)
- [Wilcom Embroidery Web API (EWA) Overview](https://www.wilcom.com/en-us/products/embroidery-web-api.aspx)
- [Tajima DST Format Specification (EduTechWiki)](https://edutechwiki.unige.ch/en/Embroidery_format_DST)
