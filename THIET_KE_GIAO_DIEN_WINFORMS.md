# Thiết kế giao diện WinForms mẫu thêu

**Trạng thái đề xuất cho Phase 2 · Đối chiếu tài liệu ngày 02/12/2026**

Màn hình chính phục vụ luồng **Chọn ảnh → Vẽ vào bản thiết kế đang mở**. Người dùng có thể bấm **Phân tích ảnh** để kiểm tra vùng trước, chỉnh khổ hoặc mở **Nâng cao** để chọn loại mũi và hướng. Luồng vẽ đã được thử trên PE-DESIGN 11. Wilcom e2 chờ kiểm tra trên máy xưởng.

Bản Phase 1 đặt toàn bộ trường nhập trong một cột, bảng vùng nằm dưới ảnh và cảnh báo nằm ở cuối cửa sổ. Phase 2 ưu tiên diện tích xem hình, đưa phản hồi đến gần thao tác phát sinh và giúp định vị vùng từ cả bảng lẫn khung xem.

## Bố cục đề xuất

| Khu vực | Nội dung và hành vi |
|---|---|
| **Thiết lập bên trái** | Chọn hoặc kéo thả một PNG/SVG. Hiện tên tệp và nút đổi ảnh. Nút chính **Vẽ vào bản thiết kế đang mở** bật khi có ảnh. Nút **Phân tích ảnh** dùng để xem trước. Giữ các ô phần mềm đích, chiều rộng mm và loại vải. Mục **Nâng cao** thu gọn mặc định và mở các ô loại mũi, hướng phủ. Mũi chạy tắt ô góc, có giải thích ngay cạnh trường. |
| **Xem trước ở giữa** | Hai chế độ **Ảnh gốc** và **Kế hoạch vùng**, cùng mức zoom và vị trí khi chuyển để dễ đối chiếu. Có vừa khung, phóng to, thu nhỏ, kéo khung nhìn và bật/tắt lớp hướng mũi. Giữ lỗ rỗng và đúng tỷ lệ. Chọn vùng trên hình sẽ cuộn bảng đến dòng tương ứng. Lớp hướng ưu tiên vùng đang chọn để ảnh chi tiết vẫn đọc được. |
| **Danh sách vùng bên phải** | Hiện mã vùng, ô màu kèm tên hoặc mã màu, **AI gợi ý** và **Mũi xem trước**. Chọn dòng sẽ viền các đối tượng thuộc vùng đó trên hình, kể cả khi một vùng PE-DESIGN được chia thành nhiều đối tượng. Nhóm theo màu để rà soát. Mục **Thứ tự thêu** chỉ xuất hiện khi có dữ liệu về thứ tự. |
| **Trạng thái và cảnh báo** | Hiện khổ, số vùng và số đối tượng bằng ba nhãn rõ nghĩa. Khi bộ phân tích giản lược ảnh, đặt cảnh báo gần bản xem trước để người dùng đối chiếu với ảnh gốc. Hiện lỗi ngay cạnh trường hoặc thao tác liên quan. Nút dừng hiển thị **Dừng phân tích** hoặc **Dừng vẽ** theo thao tác đang chạy. |

Ở cửa sổ rộng, đặt ba khu vực cạnh nhau và cho thay đổi độ rộng của danh sách vùng. Ở cửa sổ hẹp, đưa danh sách vùng xuống dưới khung xem dưới dạng tab **Vùng**, giữ nút chính trong tầm thấy. Kiểm tra bố cục theo kích thước vùng làm việc đã quy đổi theo DPI. Các chỉ số kích thước đề xuất và kết quả prototype được chốt ở Phase 2A.

Chế độ **Kế hoạch vùng** thể hiện biên, màu và hướng dự kiến. Sau khi bấm Vẽ, ứng dụng tự phân tích nếu cần và thêm dữ liệu mũi PES vào thiết kế đang mở. Khi phần mềm đích có nhiều cửa sổ, Mẫu thêu hiển thị hộp thoại chọn thiết kế. Trạng thái chuẩn bị, chuyển mẫu và kết quả nằm cạnh nút Vẽ. Người dùng kiểm tra mũi thực tế bằng trình mô phỏng của phần mềm đích rồi tự lưu. [Hướng dẫn vẽ](HUONG_DAN_WINDOWS.md#vẽ-vào-thiết-kế-đang-mở-trong-winforms)

## Quy chuẩn giao diện C#

- Dùng Segoe UI 10–11 pt cho nội dung, 14–16 pt cho tiêu đề khu vực. Thống nhất khoảng cách 4, 8, 12, 16 và 24 theo đơn vị ở 96 DPI. Mọi trường số có đơn vị hiện cạnh nhãn.
- Chọn nền xám sáng `#F4F6F7`, bề mặt trắng `#FFFFFF`, chữ `#17252C`, và xanh đậm `#14685D` cho thao tác chính hoặc viền vùng đang chọn. Duy trì bảng màu, font và khoảng cách tập trung trong project WinForms. Kiểm tra tương phản chữ thông thường đạt từ 4,5:1 và hỗ trợ bảng màu hệ thống khi Windows dùng chế độ tương phản cao. [Tiêu chí tương phản W3C](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum)
- Ưu tiên control WinForms chuẩn cho nút, ô số, danh sách và tab. Canvas dùng control riêng cho vẽ, zoom và chọn vùng. Đặt tab order, focus dễ thấy, `AccessibleName` khi cần và phím truy cập theo ngôn ngữ. Bảng vùng là đường thao tác bằng bàn phím tương đương thao tác chọn trên canvas. Trạng thái dùng chữ hoặc biểu tượng kèm chữ để phân biệt được khi màu khó nhìn. [Thuộc tính hỗ trợ tiếp cận của WinForms](https://learn.microsoft.com/en-us/dotnet/desktop/winforms/advanced/properties-on-windows-forms-controls-that-support-accessibility-guidelines)
- Kiểm tra `PerMonitorV2` bằng cấu hình MSBuild của .NET hiện tại. Dùng `AutoSize`, bố cục co giãn và kiểm tra khi kéo cửa sổ qua hai màn hình khác DPI. Giữ bố cục điều khiển WinForms độc lập với vùng tọa độ mm của thiết kế. [Cấu hình và scale WinForms .NET](https://learn.microsoft.com/en-us/dotnet/desktop/winforms/forms/autoscale)
- Toàn bộ chữ UI lấy từ `.resx`, gồm nhãn tab, lỗi, mô tả công cụ, tên vải và nội dung hỗ trợ tiếp cận. Tiếng Anh mặc định, tiếng Việt là lựa chọn trong Settings. Khi đổi ngôn ngữ giữ ảnh, thông số, zoom và vùng đang chọn. Ngôn ngữ app, ngôn ngữ phần mềm thêu và mã dùng trong model là các cấu hình riêng.
- Tách khối nhập, canvas và danh sách vùng thành các control có trách nhiệm rõ. Form điều phối trạng thái và gọi `PreviewService`. Danh sách và canvas cùng tham chiếu mã vùng trong kế hoạch. Logic phân tích, loại mũi và giao tiếp phần mềm đích thuộc các lớp hiện có. Chỉ cân nhắc ảo hóa dòng hoặc cache hình học khi đo thấy danh sách hoặc thao tác khung nhìn bị chậm.

## Đối chiếu phần mềm thêu

| Phần mềm và phiên bản tham chiếu | Quan sát từ tài liệu | Áp dụng vào giao diện Mẫu thêu |
|---|---|---|
| **Wilcom EmbroideryStudio e4 và 2026** | Color-Object List nhóm đối tượng theo khối màu. Workspace e4 có Object Properties và các chế độ xem khác nhau. Tài liệu 2026 có bảng tính năng theo edition. [Workspace e4](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/Basics/basics/Wilcom_Workspace_window.htm) · [Danh sách đối tượng e4](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/Summary/summary_-_edit/View_designs_with_the_Color-Object_List.htm) · [So sánh edition 2026](https://docs.wilcom.com/embroiderystudio/28/en/OnlineHelp/Release/product_comparison/product_comparison-1.htm) | Tận dụng liên kết giữa hình và danh sách vùng theo màu. Hiện khả năng đã xác nhận theo phiên bản và edition đã chọn. |
| **Brother PE-DESIGN 11** | Layout & Editing có Sewing Order và Stitch Simulator. Line sew type và Region sew type là hai nhóm thuộc tính. Fill Stitch và Satin Stitch thuộc nhóm vùng, Running Stitch thuộc nhóm đường. [Layout & Editing](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11.2_EN/pages/15_1161814.html) · [Sewing Order](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11_EN/pages/04_1827935.html) · [Sew types](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11_EN/pages/04_2106044.html) | Trong nhánh PE, ghi rõ mũi phủ thuộc **vùng**, mũi chạy thuộc **đường**. Khi tích hợp vẽ, kiểm tra riêng màu chỉ và kiểu mũi trên vùng kín. |
| **Hatch Embroidery 3 và 4** | Dockers tách thuộc tính và trợ giúp theo ngữ cảnh. Sequence cho duyệt và sắp xếp đối tượng. [Dockers v3](https://hatch.embroideryhelp.net/v3/en/OnlineHelp/Hints/hints_manage/Dockers.htm) · [Sequence v4](https://hatch.embroideryhelp.net/v4/en/OnlineHelp/Hints/hints_edit/Sequence.htm) | Đặt hướng dẫn ngắn cạnh thiết lập cần giải thích. Để chức năng rà soát đối tượng tách khỏi trường nhập chính. |
| **Ink/Stitch trên Inkscape** | Có chế độ xem kế hoạch cạnh hoặc chồng lên thiết kế và trình mô phỏng riêng có zoom, pan và tuỳ chọn hiển thị các lệnh. [Visualize](https://inkstitch.org/docs/visualize/) | Thiết kế chuyển qua lại giữa ảnh nguồn và hình học dự kiến ở cùng vị trí. Để mô phỏng trình tự thành khả năng riêng khi có dữ liệu phù hợp. |
| **Embird Studio** | Object Inspector quản lý danh sách đối tượng, Part Inspector giúp chọn thành phần bên trong đối tượng nhóm. [Object Inspector](https://embird.net/studio/manual/0300inspector.htm) | Một dòng vùng có thể trỏ tới nhiều phần trên canvas. Giữ thông tin lỗ và phần con khi kiểm tra hình học. |
| **BERNINA Embroidery Software 9** | Color Film cho duyệt khối màu và đối tượng. Stitch Player cho kiểm tra diễn tiến thêu. [Color Film](https://softwarehelp.bernina.com/en/downloads/ReferenceManual.pdf#page=106) · [Stitch Player](https://softwarehelp.bernina.com/en/downloads/ReferenceManual-print.pdf#page=96) | Khi bổ sung trình tự thêu, duyệt theo khối màu và cho xem một đoạn đã chọn. |

Giao diện sử dụng bố cục, màu và biểu tượng riêng của Mẫu thêu. Mỗi ý tưởng đối chiếu được chuyển thành một tác vụ cụ thể của người dùng. Từ vựng dùng mã chung `TATAMI`, `SATIN`, `RUN`. Nhãn của `TATAMI` hiển thị **Tatami** cho Wilcom và **Fill Stitch** cho PE-DESIGN. Việc đặt góc, khoảng cách hàng, lớp lót và bù co cần xác minh thuộc tính và đơn vị trên bản đích. [Các loại mũi Wilcom](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/Production/convert/Advanced_recognition_settings.htm) · [Các loại mũi PE-DESIGN 11](https://support.brother.com/g/s/hf/htmldoc/ped/im/ped11/en/PED11_EN/pages/04_2106044.html)

## Nghiên cứu theo phiên bản và từng phase

Có thể bổ sung nghiên cứu ở bất kỳ phase hoặc phiên làm việc nào. Mỗi lượt chọn một tác vụ, một tập mẫu chung và phiên bản cần đối chiếu. Các bản phần mềm cũ có giá trị khi xác minh máy xưởng. Các bản mới và phần mềm khác cung cấp cách tổ chức workflow để thử trên prototype.

| Nhóm | Phiên bản cần theo dõi | Bằng chứng để tiến tiếp |
|---|---|---|
| **Đích ưu tiên** | Wilcom e2 trên máy xưởng, tên gọi hiện có là “e2 fir”. PE-DESIGN 11 trên máy đích. | Đã thử luồng vẽ một nút trên PE-DESIGN 11. Wilcom e2 chờ thử trên bản cài thực tế. Khi nghiệm thu, ghi edition, build, ngôn ngữ, Windows và DPI. |
| **Wilcom bản khác** | e1 và các bản cũ hơn khi còn máy sử dụng, e3, e4.x, Digital Edition, 2025 và 2026. | So sánh menu, công cụ khép vùng, phần rỗng, góc và lệnh dừng theo edition/build. Bảng hệ điều hành của hãng và bản cài thực tế quyết định môi trường thử. [Các dòng phiên bản](https://help.wilcom.com/portal/en/kb/wilcom-international/embroiderystudio/general/how-to/articles/wilcom-technical-support-policy) · [Tương thích hệ điều hành](https://help.wilcom.com/portal/en/kb/wilcom-international/embroiderystudio/embroiderystudio-digital-edition/articles/operating-system-compatibility) |
| **Brother bản khác** | PE-DESIGN 10, NEXT, 8, Ver.7, Ver.6, Ver.5 và Ver.4/3/2 theo nhu cầu. Lite, PLUS và PLUS2 theo dõi như các dòng riêng. | Ưu tiên 10 và NEXT sau PE-DESIGN 11. Đối chiếu Layout & Editing, thuộc tính vùng, phần rỗng và quy trình tự lưu theo manual và bản cài. [Danh mục Brother](https://support.brother.com/g/b/sp/productseries.aspx?c=us&lang=en&pcatid=36) · [Hướng dẫn PE-DESIGN NEXT](https://download.brother.com/welcome/doch000656/pednext_ug01en.pdf#page=17) |
| **Phần mềm khác** | Hatch, Ink/Stitch, Embird và BERNINA trong bảng đối chiếu. Có thể thêm sản phẩm theo workflow cần kiểm tra. | Trạng thái **Tham chiếu giao diện**. Một đích vẽ mới cần bộ điều khiển và ca nghiệm thu riêng trước khi xuất hiện trong danh sách phần mềm đích. |

Mỗi phát hiện ghi ngày, sản phẩm, edition/build, hệ điều hành, ngôn ngữ, DPI, tác vụ, mẫu, kết quả và nguồn. Dùng ba mức bằng chứng **Tài liệu hãng**, **Đã thử trên máy**, **Đạt nghiệm thu**. Khi thử bản khác, lập mục riêng cho các khả năng **vẽ vùng kín**, **giữ lỗ rỗng**, **Run/Satin/Fill**, **góc**, **chọn màu**, **dừng**, **tự lưu rồi mở lại**. Các phép thử phụ thuộc bản cài được ghi theo tổ hợp đã chạy.

| Phase | Việc giao diện và nghiên cứu đi cùng |
|---|---|
| **0 · Khả thi thương mại** | Ghi rõ cửa sổ đích, bản cài, quyền chạy và DPI để thử luồng preview/vẽ với gói có package identity. |
| **1 · Preview** | Dùng W01–W09 làm mốc hiện tại. Lưu ảnh chụp các trạng thái chính trên Windows để so sánh khi duyệt giao diện mới. |
| **2A · Thiết kế và prototype** | Đối chiếu workflow, chốt bố cục rộng/hẹp, trạng thái và tên thuật ngữ. Dùng `vi_du.png`, `vi_du.svg` và `C05.PNG` làm dữ liệu thật trong prototype. |
| **2B · Triển khai WinForms và localization** | Làm khối nhập, khung xem và danh sách vùng, sau đó ghép resource EN/VI và nghiệm thu cùng model local. Việc đưa chuỗi vào resource có thể bắt đầu song song với 2A. |
| **3–4 · Vẽ và preset** | Thử chọn ảnh rồi bấm Vẽ trên từng phần mềm đích. Kiểm tra chọn cửa sổ, trạng thái nhập và dừng khi đang chuẩn bị. Khi có preset, hiển thị rõ giá trị tham khảo và giá trị đã áp dụng. |
| **5–6 · Chất lượng và bộ cài** | Thử luồng rà soát vùng dễ sai và ảnh nhiều chi tiết. Đo phản hồi khung xem và duyệt bộ cài Windows x64 bằng các mẫu thật. |
| **7–9 · Beta, Store và bảo trì** | Thử luồng cài, tài khoản và quyền dùng nếu áp dụng. Duyệt ảnh listing theo giao diện app. Mở rộng ma trận phiên bản theo bằng chứng đã có. [Lộ trình thương mại](KE_HOACH_WINFORMS.md#lộ-trình-và-tiêu-chí-nghiệm-thu) |

## Checklist nghiệm thu giao diện Phase 2

- [ ] Người mới dùng **Chọn ảnh → Phân tích** và xác định được mảng sẽ thêu, mũi được dùng và cảnh báo cần xem. Ghi số bước, thời gian và chỗ phải hỏi. Một người biết số hóa kiểm tra tiếp phần nâng cao.
- [ ] Thử **PNG và SVG có lỗ** ở cả hai nhánh. Đối chiếu ảnh gốc, zoom vừa khung, chọn từ hình và chọn từ bảng. Với một vùng PE-DESIGN có nhiều đối tượng, tất cả phần thuộc vùng được làm nổi bật.
- [ ] Thử **`C05.PNG` ở 80 mm** và một kế hoạch có trên 5.000 đối tượng. Bảng và canvas vẫn cuộn, zoom, đổi lựa chọn và vẽ lại được khi đổi kích thước. Ghi thời gian phản hồi thao tác trên máy đích để xác định điểm cần tối ưu.
- [ ] Thử ảnh lỗi, dữ liệu đang chạy, dừng, giản lược ảnh và phân tích lại. Trạng thái có hướng xử lý và các trường đã nhập còn dùng được.
- [ ] Thử **English** và **Tiếng Việt** ở 100%, 125% và 150% DPI, với cửa sổ rộng và thu hẹp. Chữ không bị cắt, tiếng Việt đủ dấu, focus dễ thấy, phím Tab đi đúng trình tự và dùng được luồng chính với Narrator và Windows High Contrast. Đổi ngôn ngữ giữ dữ liệu phiên làm việc.
- [ ] Chụp trạng thái rỗng, ảnh hợp lệ, cảnh báo và lỗi trên Windows. Đối chiếu với [checklist Phase 1](CHECKLIST_PHASE_1.md) để đảm bảo các luồng preview cũ vẫn chạy.
