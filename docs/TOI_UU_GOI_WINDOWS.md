# Đóng gói, Dung lượng và Hiệu năng Bộ cài Windows `.EXE`

**Cập nhật · 07/12/2026.** Tài liệu này thay thế bản cũ (vốn còn ghi nhầm *"không kèm pyembroidery"* và đặt mục tiêu tự biên dịch OpenCV / đóng gói MSIX cho Store). Bản mới đồng bộ 100% với thực tế đóng gói bộ cài trực tiếp **`.EXE` (Velopack / Inno Setup)** cho máy Windows x64 chạy offline.

## 1. Mốc đo thực tế & Thực trạng phụ thuộc hiện tại

Số đo tham chiếu từ gói thử nghiệm ZIP WinForms `win-x64` (02/12/2026) và phần bổ sung thực tế:

| Thành phần trong gói Windows x64 | Đã nén (ước tính) | Sau giải nén | Ghi chú thực tế hiện nay |
|---|---:|---:|---|
| UI Desktop .NET 10 self-contained (`WinForms` hoặc `Avalonia + SkiaSharp`) | ~48–60 MiB | ~120–145 MiB | Chạy độc lập không cần khách cài .NET SDK/Runtime. |
| Python embeddable + `numpy` + `opencv-python-headless` + `resvg-py` | ~70 MiB | ~190 MiB | Dùng wheel chuẩn PyPI khóa SHA-256. |
| **`pyembroidery==1.5.1`** *(đã đóng gói bắt buộc)* | ~0.5 MiB | ~2 MiB | **Bắt buộc có** cho tính năng đọc/ghi đa định dạng file thêu (`.PES`, `.DST`, `.JEF`, `.EXP`, `.VP3`, `.U01`...). *(Đính chính bản cũ ghi thiếu `pyembroidery`.)* |
| Thư viện mở rộng mới (Đa định dạng ảnh & Vector: `Pillow`, `svgelements`, `shapely`, `vtracer`, `pypdfium2`) | ~12–18 MiB | ~35–50 MiB | Toàn bộ dùng giấy phép sạch (MIT / Apache-2.0 / BSD-3). |
| Model phân loại mũi (`loai-mui.json.gz`) + Model Quality Gate | ~0.3 MiB | ~0.3 MiB | Siêu nhẹ, suy luận thuần NumPy/C# `< 50 ms`. |
| Gói AI tách nền offline (`onnxruntime` + `U²-Netp` Apache-2.0) | ~25–30 MiB | ~60–75 MiB | **Đóng gói sẵn** (chỉ ~30 MiB) cho chế độ Tối giản cơ bản; model nặng hơn (`BiRefNet-lite` MIT ~50 MiB) có thể để dạng **tải thêm tùy chọn (Optional Add-on)** trong app để giữ bộ cài chính gọn nhẹ! |
| **Tổng bộ cài Full Offline `.EXE` (ước tính v1.0)** | **~155–180 MiB** | **~400–460 MiB** | **Hoàn toàn hợp lý cho phần mềm đồ họa/thêu chuyên ngành trên Windows.** (Các phần mềm thêu đối thủ như Hatch/Wilcom/PE-DESIGN đều nặng 1.5–4 GB.) |

## 2. Quyết định kỹ thuật quan trọng về Tối ưu (Tránh lãng phí công sức)

1. **KHÔNG tự biên dịch (custom compile) OpenCV từ mã nguồn trên Windows ở v1:**
   - Bản tài liệu cũ đề xuất tự build OpenCV tắt FFmpeg chỉ để giảm ~16 MiB file nén (cố ép xuống `< 100 MiB`). Điều này tốn rất nhiều công bảo trì và dễ lỗi DLL/ABI mỗi khi nâng cấp Python.
   - **Quyết định mới:** Dùng wheel `opencv-python-headless` chính thức từ PyPI (khóa SHA-256 trong `requirements.lock`) để đảm bảo độ ổn định tuyệt đối và CI/CD tái lập 100%.
2. **Dùng Delta Auto-Update (Velopack) thay vì ép dung lượng bộ cài đầu tiên:**
   - Khách chỉ tải ~160 MiB **đúng 1 lần đầu tiên** khi cài đặt (khoảng 15–30 giây với mạng cáp quang VN).
   - Mọi bản cập nhật sửa lỗi/nâng cấp thuật toán/model về sau chỉ cần tải gói vá **Delta 2–8 MiB** tự động qua Velopack ([PHAT_HANH_VA_VAN_HANH_EXE.md](PHAT_HANH_VA_VAN_HANH_EXE.md)).
3. **Tối ưu hiệu năng phản hồi (quan trọng hơn dung lượng ổ cứng):**
   - Giữ tiến trình Python worker chạy nền dạng **persistent worker (stdin/stdout JSON-RPC hoặc named pipe)** thay vì mỗi lần bấm Phân tích lại khởi động `python.exe` + import `cv2`/`numpy` tốn 1.5–3 giây cold-start!
   - Chuyển bản vẽ canvas sang **SkiaSharp GPU** để zoom/pan/tua Stitch Simulator đạt 60 fps với mẫu `> 50.000` mũi thêu.

## 3. Ngưỡng đo hiệu năng mục tiêu trên máy Windows xưởng (RAM 8 GB, CPU Core i5 không GPU rời)

| Chỉ số hiệu năng | Mục tiêu v1.0 | Cách đo |
|---|---:|---|
| Thời gian mở app (Cold startup đến khi sẵn sàng) | **≤ 2.5 giây** | Đo trung vị 5 lần trên máy Windows 10/11 sạch. |
| Phân tích ảnh logo phẳng 80 mm (warm worker) | **≤ 1.5 giây** | Dùng persistent worker, không spawn lại Python. |
| Phân tích ảnh phức tạp / JPG nhiều chi tiết | **≤ 3.5 giây** | Kèm thanh tiến trình & nút Hủy phản hồi `< 300 ms`. |
| Chạy nút **Tối giản sang mẫu thêu** (có tách nền `U²-Netp` CPU) | **≤ 4.0 giây** | Chạy nền có preview Trước/Sau mượt. |
| Mở & hiển thị file `.DST` / `.PES` có 30.000 mũi | **≤ 1.0 giây** | Render 3D sợi chỉ bằng SkiaSharp ở 60 fps. |
| Dung lượng gói vá Delta Update thông thường | **≤ 10 MiB** | Đo trực tiếp từ output lệnh `vpk pack`. |

## 4. Checklist kiểm tra gói phát hành trước khi đẩy lên kênh cập nhật

- [ ] Khóa toàn bộ phiên bản & SHA-256 của `.NET SDK`, `Python embeddable`, và toàn bộ wheel Python (không cài trượt phiên bản mới bất ngờ).
- [ ] Kèm đủ `LICENSE.txt` và `ThirdPartyNotices.txt` / SBOM (xác nhận 0 thư viện GPL/AGPL/Non-Commercial).
- [ ] Loại bỏ sạch `.pdb`, dữ liệu test nội bộ, thư mục cách ly bản quyền (`mau_theu*`) và model experimental khỏi bộ cài bán.
- [ ] Ký số toàn bộ file `.exe` / `.dll` chính bằng Code Signing (kiểm tra không bị cảnh báo đỏ SmartScreen).
- [ ] Test cài mới, mở offline (ngắt mạng hoàn toàn), cập nhật từ bản `N-1` lên bản `N` (giữ nguyên license & preset vải khách đã tạo), và gỡ cài đặt sạch trên máy Windows 10/11 x64 không có Python/SDK.
