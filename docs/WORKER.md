# Quy tắc Thực thi Kỹ thuật cho Developer / AI Agent (WORKER)

**Bắt buộc đọc trước khi viết bất kỳ dòng code hoặc chạy bất kỳ lệnh train model nào.** Tài liệu này quy định các tiêu chuẩn kỹ thuật, ranh giới kiến trúc và bẫy cần tránh để code mới không làm hỏng tính năng cũ và không đi chệch thiết kế sản phẩm.

---

## 1. Kỷ luật phạm vi & Quy tắc An toàn

1. **Tôn trọng chỉ thị pha làm việc:** Nếu yêu cầu hiện tại là phân tích/viết docs/lập plan → **tuyệt đối không sửa file code** (`.py`, `.cs`, `.csproj`, `.axaml`).
2. **Giữ sạch Clean Architecture (.NET 10):**
   - `MauTheu.Domain`: **KHÔNG** tham chiếu WinForms, Avalonia, SkiaSharp, Python, hay Win32 P/Invoke. Chỉ chứa model thuần (`EmbroideryDocument`, `EmbroideryPlan`, `FormatCapabilities`, `StitchSettings`, `FabricPreset`).
   - `MauTheu.Application`: Chứa use-case, service điều phối, validation, interface (`IPreviewEngine`, `IEmbroideryFileCodec`, `IImageSimplifier`).
   - `MauTheu.Infrastructure`: Chứa adapter chạy Python worker, đọc/ghi file `.mtheu`, mã hóa/xác minh license Ed25519, auto-update Velopack, cấu hình locale.
   - `UI Layer` (`MauTheu.WinForms` hiện tại / `MauTheu.Desktop` Avalonia tương lai): Chỉ làm nhiệm vụ hiển thị, bind `FormatCapabilities`, render SkiaSharp và tách riêng Win32 `EmbroideryTransfer` sau guard `OperatingSystem.IsWindows()`.
3. **Quản lý Culture & Đường dẫn:**
   - Mọi số thập phân truyền qua CLI/JSON/SVG/mtheu **bắt buộc dùng `CultureInfo.InvariantCulture`** (tránh lỗi dấu phẩy `0,35` trên máy Windows vùng Việt Nam).
   - Hỗ trợ đầy đủ đường dẫn tiếng Việt có dấu Unicode (UTF-8) ở cả C# và Python (`-X utf8`, `cv2.imdecode(np.frombuffer(...))` thay vì `cv2.imread` vốn lỗi đường dẫn Unicode trên Windows).

---

## 2. Danh sách Trắng / Đen về Giấy phép Thư viện & Dữ liệu

| Trạng thái | Danh sách | Ghi chú bắt buộc |
|---|---|---|
| **ĐƯỢC PHÉP (Allowlist)** | `.NET 10` (MIT), `Avalonia UI` (MIT), `Semi.Avalonia` (MIT), `SkiaSharp` (MIT), `Velopack` (MIT), `OpenCV` (Apache-2.0), `NumPy` (BSD), `Pillow` (HPND), `pyembroidery` (MIT), `resvg-py` (MIT/MPL), `svgelements` (MIT), `shapely` (BSD-3), `vtracer` (MIT), `pypdfium2` (Apache-2.0/BSD), `ezdxf` (MIT), `onnxruntime` (MIT), `U²-Netp` (Apache-2.0), `BiRefNet` (MIT), `YuNet` (MIT), `LightGBM` (MIT). | Mọi thư viện mới thêm vào `requirements.txt` hoặc `.csproj` phải ghi rõ giấy phép và khóa phiên bản/SHA-256. |
| **CẤM TUYỆT ĐỐI (Denylist)** | `PyMuPDF`/`fitz` (AGPLv3), `Ghostscript` GPL, copy mã nguồn `Ink/Stitch` (GPLv3), `RMBG-1.4` (Non-Commercial), `mau_theu_geneva` PES (`CC BY-SA 4.0`) cho model thương mại, mọi file mẫu nhân vật/nhãn hiệu trong `mau_theu*` (`doreamon`, `pikachu`, `coca`, `pepsi`, `kirby`...). | Nếu phát hiện bất kỳ phụ thuộc nào thuộc danh sách đen → **DỪNG NGAY** và báo Reviewer/Planner. |

---

## 3. Quy chuẩn Kỹ thuật Bắt buộc khi Sửa từng Phân hệ

### A. Khi sửa Stitch Engine (`pes_export.py`, `native_shapes.py`)
- **Luôn nhớ 3 lỗi nghiệm thu thực tế (`QA-01`, `QA-02`, `QA-03`):**
  1. **Không cắt chỉ lung tung (`QA-01`):** Mọi mảng phủ liên thông phải chạy xuyên suốt theo 1 trục; đi vòng qua lỗ bằng Edge-Travel ẩn bên trong vùng chưa phủ; **`0` TRIM giữa Underlay và Cover**.
  2. **Đủ độ dày (`QA-02`):** Áp dụng đúng bảng V2 ([HUONG_DAN_VAI_VA_MUI.md](../HUONG_DAN_VAI_VA_MUI.md)), có **Edge Run + Tatami/Zig-Zag Underlay** từ ngưỡng `≥ 25 mm²`.
  3. **Khít bố cục (`QA-03`):** Luôn áp dụng Pull Compensation mặc định theo `FabricPreset` + chồng mép vector `0.45–0.65 mm` tại ranh giới tiếp giáp giữa 2 màu kề nhau (không tràn ra nền ngoài hoặc vào lỗ thật).
- **Không bao giờ xuất mũi trùng tọa độ (`0.0 mm`)** hoặc mũi đơn vượt giới hạn phần cứng định dạng đích (`6.8 mm` chuẩn thêu đẹp; tuyệt đối không vượt `12.1 mm` cho `.DST`).
- **Mọi thay đổi ở engine sinh mũi bắt buộc viết unit/integration test đọc lại bằng `pyembroidery`** để đo tự động: `trim_count`, mật độ hàng thực đo, độ phủ, rò lỗ `== 0%`, và độ chồng mép `>= 0.40 mm`.

### B. Khi sửa Bộ phân tích ảnh & Đa định dạng ảnh (`stitch_engine.py`, `mau_theu.py`)
- **Không rasterize SVG sạch** nếu SVG chỉ gồm vector path/fill/stroke tiêu chuẩn (dùng nhánh Vector-First); chỉ fallback sang `resvg-py` khi có filter/gradient phức tạp.
- **Mọi ảnh raster đầu vào** (`JPG`, `WebP`, `PNG`, `BMP`, `TIFF`) phải đi qua chuẩn hóa: `EXIF transpose` → `CMYK/ICC → sRGB` → khử nhiễu JPEG giữ cạnh (nếu là định dạng nén mất mát).
- Đảm bảo hỗ trợ **Hủy giữa chừng (CancellationToken)** giải phóng tiến trình sạch không để lại zombie process `python.exe`.

### C. Khi triển khai Đa định dạng file thêu & UI thích ứng
- Không viết logic phân nhánh `if (ext == ".dst")` rải rác trong tầng UI. Mọi ẩn/hiện control, cảnh báo, bảng màu chỉ phải đọc từ **`FormatCapabilities`** trong `MauTheu.Domain` ([HO_TRO_DA_DINH_DANG_FILE_THEU.md](HO_TRO_DA_DINH_DANG_FILE_THEU.md)).
- Khi xuất `.DST` / `.EXP`: luôn hỗ trợ tùy chọn xuất kèm `.EDR`/`.INF` và kiểm tra đọc lại màu chính xác.
- **Không cố viết bộ ghi nhị phân `.EMB` giả** (dễ lỗi & vướng pháp lý Wilcom).

### D. Khi Train Model AI (`train_model.py`, `train_pes.py`)
- Tuyệt đối chạy qua `manifest.json` thương mại, tách họ thiết kế chống rò rỉ giữa `train / dev / acceptance`, và **không dùng nhãn suy heuristic để chấm điểm nghiệm thu thương mại**.
- **Không dùng file PES tự xuất chưa qua kiểm duyệt con người để train ngược lại model** (tránh Model Collapse — xem [BAN_QUYEN_VA_DU_LIEU_TRAIN.md](BAN_QUYEN_VA_DU_LIEU_TRAIN.md)).

---

## 4. Checklist tự kiểm tra của Worker trước khi bàn giao Reviewer

- [ ] Chạy toàn bộ unit test Python (`unittest` / `pytest`) và C# (`dotnet test`) — ghi rõ lệnh và kết quả `PASS`.
- [ ] Nếu sửa engine sinh mũi: đã chạy kiểm chứng định lượng **Track 1** cho `QA-01`, `QA-02`, `QA-03` bằng đọc lại file thêu thực tế (`pyembroidery`) + ảnh mô phỏng đường kim, đồng thời cập nhật mục tương ứng trong **Danh mục Chủ dự án nghiệm thu riêng (Track 2)** tại [CHECKLIST_PHASE_1.md](../CHECKLIST_PHASE_1.md) để chủ dự án dễ test trên máy thật sau.
- [ ] Nếu sửa đa định dạng ảnh/thêu: đã test round-trip (Mở → Sửa → Xuất → Đọc lại) trên đủ định dạng liên quan.
- [ ] Nếu thêm thư viện hoặc dữ liệu mới: đã xác minh 100% nằm trong Allowlist giấy phép thương mại.
- [ ] Cập nhật đồng bộ các tài liệu liên quan nếu thay đổi schema, tham số hoặc hành vi người dùng (không để xảy ra Doc Drift).
