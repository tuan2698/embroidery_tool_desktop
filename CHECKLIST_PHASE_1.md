# Kết quả nghiệm thu thực tế trên Windows (Phase 1 → Phase 4)

**Trạng thái cập nhật · 07/12/2026.** Chủ dự án đã build trên macOS và **chạy kiểm thử thực tế trên máy Windows + kiểm tra file thêu xuất ra**. Các hạng mục trước đây để `PENDING` đã được chuyển sang kết quả thực tế kèm 3 lỗi chặn chất lượng thêu cần sửa trước khi đóng gói thương mại.

> [!CAUTION]
> **Kết luận nghiệm thu hiện tại: `FAIL` (Chưa đạt chuẩn chất lượng thêu sản xuất).** Luồng phân tích ảnh, hiển thị WinForms và xuất PES chạy được trên Windows, nhưng **file thêu thực tế chưa đạt** do 3 lỗi cốt lõi về thứ tự chạy mũi/cắt chỉ, độ dày phủ và khe hở giữa các mảng màu.

## 1. Kết quả nghiệm thu thực tế trên Windows (Đã test)

| Mã lỗi | Hạng mục đã test trên Windows | Kết quả thực tế ghi nhận | Trạng thái | Nguyên nhân gốc trong engine hiện tại |
|---|---|---|---|---|
| **QA-01** | **Mũi lót (Underlay) & thứ tự thêu chính (Cover)** | Phần mũi lót và phần thêu chính **cắt chỉ lung tung**, **không thêu xuyên suốt** một chiều liên tục từ trên xuống dưới hoặc từ trái sang phải. | **FAIL (Chặn phát hành)** | `pes_export.py` tách các hàng quét thành nhiều block rời khi gặp lõm/lỗ (`_group_monotone_blocks`), nối bằng `_chain_blocks_inside_polygon` chỉ cho travel tối đa `6 mm` (underlay) hoặc nhảy cắt chỉ (`TRIM_THRESHOLD_MM = 1.8 mm`), và `progression` mặc định là `"auto"` nên không ép thứ tự chạy xuyên suốt một chiều + thiếu thuật toán travel-stitch ẩn dọc biên (running-edge travel) để đi vòng qua lỗ mà không cắt chỉ. |
| **QA-02** | **Độ dày phủ của file thêu gốc (Original density)** | File thêu xuất ra **quá mỏng, chưa đủ dày** khi kiểm tra/thêu thực tế → cần **tăng độ dày mũi phủ và lớp lót**. | **FAIL (Chặn phát hành)** | `DEFAULT_ROW_STEP_MM = 0.38 mm` (và preset vải `0.40–0.50 mm`) kết hợp với việc nhiều vùng `< 65 mm²` hoặc hẹp `< 5 mm` **không có underlay**, cộng thêm lớp lót Tatami quá thưa (`UNDERLAY_ROW_MM = 2.8 mm`, không có Edge Run) khiến tổng độ phủ quá mỏng trên vải thật. |
| **QA-03** | **Độ liền kề bố cục giữa các mảng màu (Overlap & Pull Comp)** | Các bố cục/mảng màu **chưa liền kề khít nhau**, dẫn tới **hở khe giữa các mảng thêu, bị lòi vải lên**, nhìn không đẹp. | **FAIL (Chặn phát hành)** | (1) `PullCompensationMm` đang mặc định bằng **`0`** ở toàn bộ chế độ tự động (vải bị kéo co vào theo chiều sợi chỉ `0.20–0.45 mm` ở mỗi bên); (2) khoảng chồng mép tự động `~0.38 mm` trong `overlap_pes_fills` chỉ áp dụng hạn chế và bị triệt tiêu khi làm mượt đường bao `approxPolyDP` hoặc khi mảng bên cạnh co kéo ngược chiều; (3) thiếu **Edge Run underlay** để khóa biên vải trước khi thêu lớp phủ. |

## 2. Trạng thái chi tiết các hạng mục nền tảng (W01–W10)

| Nhóm kiểm tra | Trạng thái | Ghi chú thực tế |
|---|---|---|
| **Khởi chạy WinForms & phân tích offline trên Windows** (`W01–W06`, `W09–W10`) | **Đạt chức năng cơ bản (Cần nâng cấp UI)** | Mở được `MauTheu.exe`, chọn PNG/SVG, phân tích và xuất PES trên Windows. Tuy nhiên giao diện WinForms hiện tại chưa đủ chỉn chu để phát hành thương mại → xem [THIẾT KẾ GIAO DIỆN & UI ENGINE](THIET_KE_GIAO_DIEN_WINFORMS.md). |
| **Chất lượng đường kim, mũi lót, độ dày và độ khít bố cục** | **FAIL (`QA-01`, `QA-02`, `QA-03`)** | Phải sửa triệt để trong `pes_export.py` và `native_shapes.py` theo đặc tả [Cải thiện bộ phân tích và sinh mũi](docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md) trước khi test lại. |
| **Vẽ 1 nút vào PE-DESIGN 11** | **Đạt bước chuyển mẫu (Phụ thuộc sửa QA-01..03)** | Đã thêm được mẫu vào thiết kế đang mở trên PE-DESIGN 11, nhưng chất lượng mũi phụ thuộc trực tiếp việc sửa `QA-01..03`. |
| **Vẽ 1 nút vào Wilcom e2** | **Chưa nghiệm thu (Tách khỏi điều kiện chặn v1)** | Wilcom e2 không còn được hỗ trợ chính thức trên Windows 10/11 và dễ gặp chặn UIPI; xem phương án xử lý đa định dạng file ở [Hỗ trợ đa định dạng file thêu](docs/HO_TRO_DA_DINH_DANG_FILE_THEU.md). |
| **Bộ test tự động macOS/Windows (C# + Python)** | **PASS kỹ thuật (Cần bổ sung test hồi quy QA-01..03)** | Đã pass test hợp đồng JSON & hình học cũ, nhưng bộ test cũ chưa bắt được lỗi mỏng/hở/cắt chỉ nhiều của `QA-01..03`. Cần bổ sung tiêu chí đo tự động mới trong [WORKER.md](docs/WORKER.md). |

## 3. Tiêu chí Kiểm chứng Tự động (Track 1 — Dev/AI hoàn thiện & chứng minh trước)

Worker & Reviewer dùng các mốc đo định lượng tự động sau để xác nhận đã sửa triệt để `QA-01..03` ngay trên máy dev (đọc lại trực tiếp bằng `pyembroidery` + ảnh mô phỏng đường kim) và **được phép chuyển tiếp sang các Phase sau ngay khi đạt Track 1**:

1. **Đạt `QA-01` (Không cắt chỉ lung tung, thêu xuyên suốt):**
   - Trong cùng một vùng phủ liên thông (kể cả có lỗ), tọa độ hàng phủ tiến đơn điệu theo **1 chiều xuyên suốt** (trên → dưới hoặc trái → phải), dùng đường chạy ẩn (edge-travel) để vòng qua lỗ.
   - **`0` lần cắt chỉ (`TRIM`)** giữa lớp lót (Underlay) và lớp phủ (Cover) của cùng một vùng.
   - Giảm tối thiểu **60–80% tổng số lệnh `TRIM`** trên bộ mẫu chuẩn nhiều chi tiết so với bản ngày 07/12/2026.
2. **Đạt `QA-02` (Độ dày phủ đạt chuẩn sản xuất):**
   - Mật độ Tatami thực đo khớp bảng preset V2 (**0.35–0.38 mm** ± `0.02 mm`), kết hợp **Edge Run + Underlay lưới `1.8–2.2 mm`** kích hoạt tự động từ ngưỡng **≥ 25 mm²**.
   - Tỷ lệ độ phủ mô phỏng sợi chỉ thực `0.35 mm` đạt **≥ 99.5%** trên toàn bộ lõi mảng phủ (0 điểm hở nền).
3. **Đạt `QA-03` (Khít bố cục, không hở lòi vải):**
   - Bật **Pull Compensation mặc định theo loại vải** (`0.25–0.45 mm`) + **chồng mép chủ động `0.45–0.65 mm`** tại ranh giới tiếp giáp màu.
   - Test đo hình học trên cặp mảng ghép sát cạnh (`gap = 0 mm` trên ảnh gốc): độ chồng thực đo giữa hai lớp đường kim **`≥ 0.40 mm`** và **`0.0%` rò lỗ / không tràn nền ngoài**.

## 4. Danh mục Chủ dự án tự nghiệm thu riêng trên máy thật (Track 2 — KHÔNG chặn tiến độ code)

Danh mục dưới đây được tách riêng để **Chủ dự án chủ động kiểm tra trên máy Windows & máy thêu thật theo lịch riêng** (team dev/AI không cần chờ danh mục này mới làm tiếp các tính năng khác):

- [ ] **HW-01 · Soi Stitch Simulator trên PE-DESIGN 11 / TrueSizer (Windows):** Tua lại vùng thân/nền có lỗ để xác nhận lớp lót chạy trước → mũi phủ chạy xuyên suốt 1 chiều, không cắt chỉ lung tung (`QA-01`).
- [ ] **HW-02 · Thêu thật Swatch Cotton (`SW-01`), Polo (`SW-02`), Jersey (`SW-03`):** Kiểm tra mặt vải thật sau tháo khung về độ dày kín (`QA-02`), độ khít giữa các mảng màu không lòi vải (`QA-03`), độ phẳng không nhăn và không đứt chỉ.
- [ ] **HW-03 · Thử nút Vẽ 1-click trên PE-DESIGN 11 (Windows):** Kiểm tra thêm mẫu vào thiết kế đang mở có nội dung sẵn và lưu mở lại.
- [ ] **HW-04 · Thử file đa định dạng trên máy thêu xưởng (`.DST`+`.EDR`, `.PES`, `.JEF`, `.U01`):** Nạp USB trực tiếp vào máy thêu thật xem đúng khung, đúng thứ tự dừng đổi chỉ và phiếu thêu PDF.
- [ ] **HW-05 · Thử bộ cài `MauTheu-Setup-x64.exe` trên Windows 10/11 sạch (ngắt mạng):** Cài 1-click, kích hoạt key Ed25519 offline, kiểm tra DPI 100%/125%/150% và nâng cấp Delta Velopack.

## 5. Liên kết tài liệu xử lý

- Chi tiết kỹ thuật & dẫn chứng cách sửa `QA-01`, `QA-02`, `QA-03`: [docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md](docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md)
- Cập nhật bảng thông số vải và mật độ mới: [HUONG_DAN_VAI_VA_MUI.md](HUONG_DAN_VAI_VA_MUI.md)
- Lộ trình tổng thể đã làm sạch: [KE_HOACH_WINFORMS.md](KE_HOACH_WINFORMS.md)
- Quy trình kiểm duyệt: [REVIEWER.md](REVIEWER.md)
