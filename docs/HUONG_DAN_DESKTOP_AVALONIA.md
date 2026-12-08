# Hướng dẫn Chạy, Smoke Test & Nguồn Gốc Thư viện — `MauTheu.Desktop` (Avalonia UI + SkiaSharp)

Tài liệu này mô tả cách chạy, kiểm thử và đóng gói cục bộ ứng dụng desktop **Avalonia UI + SkiaSharp** (`winforms/src/MauTheu.Desktop`) trên **macOS (Apple Silicon / Metal)** và publish cục bộ cho **Windows x64** (`dotnet publish`, không phải phát hành thương mại). Ứng dụng `MauTheu.WinForms` truyền thống vẫn được giữ nguyên song song trong `winforms/MauTheu.slnx`.

---

## 1. Yêu cầu môi trường

- **.NET 10 SDK** (`dotnet --version` ≥ `10.0`)
- **Python 3.13** kèm `.venv` đã cài `requirements.txt` (khi chạy phân tích ảnh/xuất PES/codec thật trên máy dev macOS)
- Toàn bộ phụ thuộc NuGet của `MauTheu.Desktop` và `MauTheu.Desktop.Tests` được khóa phiên bản và mã băm SHA-512 trong `packages.lock.json` (`<RestorePackagesWithLockFile>true</RestorePackagesWithLockFile>`).

---

## 2. Chạy trực tiếp trên macOS (Apple Silicon · Metal/Skia)

```sh
# Chạy từ thư mục gốc repository (tự dò ve_theu.py và .venv/bin/python)
dotnet run --project winforms/src/MauTheu.Desktop/MauTheu.Desktop.csproj -c Debug
```

Tùy chọn biến môi trường ghi đè đường dẫn runner:
- `MAUTHEU_RUNNER_DIR`: thư mục chứa `ve_theu.py`, `approved_drawing.py`, `embroidery_codec.py`, `models/`
- `MAUTHEU_PYTHON`: đường dẫn tới file thực thi Python (mặc định dò `runtime/python.exe` trên Windows, `.venv/bin/python` trên macOS/Linux)

Cấu hình GPU mặc định trong `Program.cs`:
- **SkiaSharp GPU cache:** `SkiaOptions.MaxGpuResourceSizeBytes = 256 MiB`
- **macOS (`AvaloniaNativePlatformOptions`):** `Metal → OpenGl → Software`
- **Windows (`Win32PlatformOptions`):** `AngleEgl → Wgl → Software` kèm `WinUIComposition → DirectComposition → RedirectionSurface`

---

## 3. Publish cục bộ cho Windows x64 (Local Build — Không phải phát hành)

```sh
dotnet publish winforms/src/MauTheu.Desktop/MauTheu.Desktop.csproj \
  -c Release -r win-x64 --self-contained true -o dist/Desktop-win-x64
```

> [!NOTE]
> Lệnh `dotnet publish` tạo bản build cục bộ `win-x64` để kiểm chứng biên dịch chéo và nạp đầy đủ native assets (`SkiaSharp`, `HarfBuzzSharp`, `Avalonia.Angle`). Việc nghiệm thu giao diện DPI thực, tốc độ khung hình trên GPU Windows và vẽ trực tiếp vào **PE-DESIGN 11 / Wilcom** thuộc **Track 2 (máy Windows thật)** — không suy diễn `PASS` từ máy macOS.

---

## 4. Chạy bộ kiểm thử tự động (Track 1)

```sh
# 1. Toàn bộ solution .NET (MauTheu.Tests + MauTheu.Desktop.Tests + DesktopRender.Tests) với Python runner thật
MAUTHEU_PHASE1_RUNNER="$(pwd)" MAUTHEU_PHASE1_PYTHON="$(pwd)/.venv/bin/python" \
  dotnet test winforms/MauTheu.slnx --nologo

# 2. Kiểm tra locked-mode NuGet restore
dotnet restore winforms/src/MauTheu.Desktop/MauTheu.Desktop.csproj --locked-mode --nologo
dotnet restore winforms/tests/MauTheu.Desktop.Tests/MauTheu.Desktop.Tests.csproj --locked-mode --nologo

# 3. Bộ test Python (Stitch Engine, SVG Vector-First, đa định dạng codec, persistent worker, packaging)
.venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
.venv/bin/python -m unittest discover -s winforms/tests -p "test_*.py" -v

# 4. Đo GPU Metal trên macOS (>30.000 mũi, pan/zoom + playback) và GUI smoke capture
dotnet run -c Release --project winforms/tests/DesktopRender.Tests/DesktopRender.Tests.csproj -- --gpu-probe
MAUTHEU_RUNNER_DIR="$(pwd)" MAUTHEU_PYTHON="$(pwd)/.venv/bin/python" \
  dotnet run -c Release --project winforms/src/MauTheu.Desktop/MauTheu.Desktop.csproj -- --gui-proof /tmp/mautheu-phase-d-gui-proof
```

---

## 5. Checklist Smoke Test trên macOS GUI

1. **Khởi chạy & Giao diện 3 cột:** Mở `MauTheu.Desktop`, xác nhận thanh Top Command Bar, Panel trái (Thiết lập & Định dạng đích), Canvas trung tâm + thanh Stitch Simulator, Panel phải (Thứ tự thêu & Thuộc tính), và Status Bar hiển thị sắc nét không cắt chữ.
2. **Đổi Light / Dark & VI / EN tức thời:** Khi đang mở tài liệu, đã chọn vùng, phóng to/dịch chuyển canvas và có chỉnh sửa chưa lưu → bấm đổi `Light / Dark` và `VI / EN`: xác nhận giữ nguyên `DocumentId`, vùng đang chọn, mức zoom/pan, các vùng đã ẩn và lịch sử Undo.
3. **3 chế độ Format-Aware (`FormatCapabilities`):**
   - **Object Mode** (`.png`/`.svg`/`.mtheu`): hiện huy hiệu `OBJECT MODE`, bảng loại vải V2, thông số từng vùng, công cụ ẩn vùng + Hoàn tác (`Ctrl/Cmd+Z`).
   - **Colored Stitch Mode** (`.pes`/`.jef`/`.vp3`/`.hus`): hiện huy hiệu `STITCH · COLORED`, bảng màu chỉ ưu tiên (`.jef` → Janome, `.pes` → Brother), khóa mật độ/lớp lót với nút **Tái dựng vùng**, cảnh báo scale > ±20%, và biểu ngữ chỉ đọc (import-only) cho `.hus`.
   - **Industrial Stitch Mode** (`.dst`/`.exp`/`.u01`): hiện huy hiệu `STITCH · INDUSTRIAL`, thông báo thiếu `.EDR`/`.INF` nếu chưa có màu, gán màu chỉ, chọn xuất kèm `.EDR`/`.INF` + Phiếu thêu PDF, và cảnh báo giới hạn bước kim (`12.1 mm` với `.dst`).
   - **`.emb` Wilcom:** mở tệp `.emb` hiển thị hướng dẫn quy trình chuyển đổi chuẩn `.DST`+`.EDR` / `.PES` v6 / `.SVG`; không bao giờ ghi giả `.emb`.
4. **Hành vi an toàn Phase C:**
   - Xuất PES có vùng nhỏ bị bỏ qua → bắt buộc hỏi xác nhận một lần cho đúng lượt xuất đó; bấm Hủy hoặc đóng cửa sổ không ghi tệp đích.
   - Xuất chuyển đổi có mất dữ liệu (`lossy_conversion`) → hỏi xác nhận một lần cho lượt xuất đó.
   - Bấm **Dừng** khi đang phân tích hoặc xuất → dừng sạch, giữ nguyên thông số và tài liệu đang mở.
5. **Lưu & Mở lại `.mtheu`:** Lưu dự án có vùng ẩn và chỉnh thông số vùng → mở lại xác nhận khôi phục đúng trạng thái.

---

## 6. Nguồn gốc & Giấy phép Thư viện NuGet (100% Allowlist Thương mại)

Tất cả gói trực tiếp và bắc cầu đã khóa trong `winforms/src/MauTheu.Desktop/packages.lock.json` và `winforms/tests/MauTheu.Desktop.Tests/packages.lock.json`:

| Gói NuGet | Phiên bản khóa | Loại | Giấy phép |
|---|---:|---|---|
| `Avalonia` | `11.3.23` | Direct | `MIT` |
| `Avalonia.Desktop` | `11.3.23` | Direct | `MIT` |
| `Avalonia.Skia` | `11.3.23` | Direct | `MIT` |
| `Avalonia.Fonts.Inter` | `11.3.23` | Direct | `MIT` (Inter OFL-1.1 font embedded) |
| `Semi.Avalonia` | `11.3.22` | Direct | `MIT` |
| `SkiaSharp` | `2.88.9` | Direct | `MIT` (Skia BSD-3-Clause) |
| `CommunityToolkit.Mvvm` | `8.4.2` | Direct | `MIT` |
| `Irihi.Avalonia.Shared` | `0.3.1` | Transitive (`Semi.Avalonia`) | `MIT` |
| `HarfBuzzSharp` (+ NativeAssets) | `8.3.1.1` | Transitive (`Avalonia.Skia`) | `MIT` |
| `Avalonia.Angle.Windows.Natives` | `2.1.25547.20250602` | Transitive (`Avalonia.Win32`) | `BSD-3-Clause` (ANGLE) |
| `MicroCom.Runtime` | `0.11.0` | Transitive (`Avalonia`) | `MIT` |
| `Tmds.DBus.Protocol` | `0.21.3` | Transitive (`Avalonia.FreeDesktop`) | `MIT` |
| `Avalonia.Headless.XUnit` | `11.3.23` | Test-only (`MauTheu.Desktop.Tests`) | `MIT` |

Không có bất kỳ phụ thuộc `GPL`, `AGPL`, `LGPL`, `CC BY-SA` hay `Non-Commercial` nào. `MauTheu.Domain` và `MauTheu.Application` không tham chiếu `Avalonia`, `SkiaSharp`, `WinForms` hay Win32 P/Invoke.
