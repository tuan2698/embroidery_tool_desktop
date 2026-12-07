# Chạy, build và debug Mẫu thêu trên macOS và Windows

Chạy các lệnh từ thư mục gốc dự án, nơi có `ve_theu.py`, `models/` và `winforms/MauTheu.slnx`. Gói ZIP chứa app để chạy thử. Để sửa mã hoặc đặt breakpoint, cần mã nguồn solution.

| Công việc | macOS Apple Silicon | Windows x64 |
|---|---|---|
| Chạy model local, phân tích PNG/SVG, huấn luyện | Có | Có |
| Chạy và debug kiểm thử C# | Có | Có |
| Build và publish WinForms cho Windows | Có | Có |
| Mở và debug cửa sổ WinForms | Chạy trong môi trường Windows riêng | Có |
| Thử nút **Vẽ vào bản thiết kế đang mở** | Dùng máy Windows có phần mềm thêu | Đã thử PE-DESIGN 11. Wilcom e2 chờ kiểm tra trên bản cài thực tế. |
| Thử vẽ bằng công cụ số hóa gốc qua CLI | Dùng máy Windows có phần mềm thêu | Hiệu chuẩn công cụ và màu cho bản cài đích. |

Project WinForms nhắm `net10.0-windows` và đã bật `EnableWindowsTargeting`. Trên Mac, SDK có thể build mã Windows và lấy bộ runtime `win-x64` để publish. File `MauTheu.exe` chạy trong Windows. [Microsoft về build đích Windows trên macOS](https://learn.microsoft.com/en-us/dotnet/core/tools/sdk-errors/netsdk1100) · [Tổng quan Windows Forms](https://learn.microsoft.com/en-us/dotnet/desktop/winforms/overview/)

## macOS trên MacBook M3

### Chuẩn bị

Cài **.NET 10 SDK Arm64**, Python **3.13**, và VS Code nếu muốn debug bằng giao diện. Với VS Code, cài **C# Dev Kit**, **Python** và **Python Debugger**. Lần đầu cài Python dependencies, restore .NET hoặc publish cần tải thư viện. Model chạy local sau khi đã cài xong. [Cài .NET trên Mac](https://learn.microsoft.com/en-us/dotnet/core/install/macos) · [Chọn môi trường Python trong VS Code](https://code.visualstudio.com/docs/python/environments)

```sh
dotnet --version
python3.13 --version
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Nếu `.venv` từ trước đã hoạt động với Python 3.13, dùng lại và chạy lệnh cài requirements. Khi chép mã nguồn sang máy khác, tạo môi trường mới trên máy đó.

### Run model trên Mac

Lệnh này đọc `vi_du.png`, chạy model đã đóng gói và in kế hoạch theo vùng dưới dạng JSON. Đổi `--app` thành `wilcom` nếu muốn xem kế hoạch của nhánh Wilcom. `--plan` chạy độc lập với ứng dụng thêu.

```sh
.venv/bin/python -B ve_theu.py vi_du.png --app pe-design --width-mm 80 --plan
```

Để thử ghi đè Tatami và góc 35°, chạy lệnh sau. Trong JSON, `prediction` là lựa chọn model, `applied` là loại mũi đưa vào kế hoạch và `angle` là hướng dự kiến của đối tượng phủ.

```sh
.venv/bin/python -B ve_theu.py vi_du.png --app wilcom --width-mm 80 --stitch TATAMI --fill-angle 35 --plan
```

### Debug model Python và C# trên Mac

- **Python bằng Terminal.** Chạy lệnh dưới đây. Trong `pdb`, dùng `n` để qua dòng tiếp, `s` để đi vào hàm, `p args` để xem tham số sau khi đã parse, và `q` để thoát.
- **Python bằng VS Code.** Mở thư mục gốc, chọn **Mẫu thêu: Chạy thử model Python** trong **Run and Debug** rồi bấm **F5**. Cấu hình dùng `.venv/bin/python` và phân tích `vi_du.png`. Đặt breakpoint ở `create_shapes` trong `native_shapes.py` để xem chia vùng, dự đoán và chọn biên. [Debug Python trong VS Code](https://code.visualstudio.com/docs/python/debugging)
- **C# bằng VS Code.** Mở thư mục `winforms` để C# Dev Kit tải `MauTheu.slnx`. Trong **Testing**, chọn **Debug Test** ở một bài trong `MauTheu.Tests`. Đặt breakpoint ở `PreviewRequest` để kiểm tra đầu vào hoặc `PythonPlanContract.Decode` để kiểm tra JSON. Phần test không mở Form. [C# Dev Kit và Test Explorer](https://code.visualstudio.com/docs/csharp/cs-dev-kit-faq)

```sh
.venv/bin/python -B -m pdb ve_theu.py vi_du.png --app pe-design --width-mm 80 --plan
```

```sh
dotnet test winforms/tests/MauTheu.Tests/MauTheu.Tests.csproj -c Debug
dotnet build winforms/MauTheu.slnx -c Debug
```

### Publish Windows từ macOS

Cần có `dist/Mau-Theu-Windows-x64-Ve-Truc-Tiep.zip`. Script dùng Python runtime Windows trong ZIP này, rồi lấy mã Python và model hiện tại từ workspace. Nếu ZIP nằm ở vị trí khác, truyền `--runtime-zip` với đường dẫn phù hợp. [Tùy chọn dotnet publish](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-publish)

Tải wheel CPython 3.13 Windows x64 theo khóa SHA-256. Script kiểm tra checksum của ZIP runtime và các wheel trước khi đóng gói offline. Bản thương mại Phase C đang chờ duyệt các thành phần native và điều khoản ngoài allowlist. [Kiểm toán runtime Phase C](docs/PHASE_C_RUNTIME_AUDIT.md)

```bash
python3 -m pip download --only-binary=:all: --require-hashes --platform win_amd64 \
  --implementation cp --python-version 3.13 --abi cp313 \
  -r winforms/requirements-windows-x64.txt -d dist/phase-c-wheels
```

```sh
dotnet publish winforms/src/MauTheu.WinForms/MauTheu.WinForms.csproj \
  -c Release -r win-x64 --self-contained true -o dist/WinForms-build
.venv/bin/python -B winforms/package.py --publish-dir dist/WinForms-build \
  --pyembroidery-wheel dist/phase-c-wheels/pyembroidery-1.5.1-py2.py3-none-any.whl \
  --phase-c-wheel-dir dist/phase-c-wheels
```

Nếu dùng SDK giải nén vào một thư mục riêng và script không tự tìm được thông báo bản quyền .NET, truyền `--dotnet-root` trỏ vào thư mục có `LICENSE.txt` và `ThirdPartyNotices.txt`. Gói kết quả là `dist/Mau-Theu-WinForms-x64.zip`.

## Windows x64

### Chạy bản đã đóng gói

Giải nén toàn bộ `Mau-Theu-WinForms-x64.zip` được tạo từ mã nguồn đã cập nhật rồi mở `MauTheu.exe`. Gói chứa .NET Desktop Runtime, Python runtime và thư viện xuất PES. Để thử vẽ, mở một thiết kế trong **PE-DESIGN 11 → Layout & Editing**, chọn `vi_du.png` trong Mẫu thêu rồi bấm **Vẽ vào bản thiết kế đang mở**. Nút **Phân tích ảnh** dùng để xem trước và chạy độc lập với phần mềm thêu. [Hướng dẫn vẽ trong WinForms](HUONG_DAN_WINDOWS.md#vẽ-vào-thiết-kế-đang-mở-trong-winforms)

Nếu đang mở thư mục gốc của mã nguồn trong VS Code trên Windows, chọn **Terminal → Run Task → Mẫu thêu: Mở MauTheu.exe (Windows)**. Tác vụ tự giải nén ZIP từ `dist` khi cần rồi mở ứng dụng.

Nếu workspace đã có bản thử luồng một nút trong `dist/qa-one-click`, có thể mở `dist/qa-one-click/MauTheu.exe` tại chỗ. Bản thử dùng runner đi kèm và .NET trong `dist/qa-pe-design/sdk`.

### Build và debug từ mã nguồn

Trong **VS Code**, cài **.NET 10 SDK** và extension **C#** (`ms-dotnettools.csharp`). Mở thư mục gốc, chọn **Mẫu thêu: Debug WinForms (Windows)** trong **Run and Debug** rồi bấm **F5**. Tác vụ đi kèm build project, chuẩn bị Python runtime từ ZIP và chép mã Python cùng model hiện tại vào thư mục Debug.

#### Visual Studio

Cài **Visual Studio 2026**, chọn workload **.NET desktop development** và component **.NET 10**. Chép mã nguồn và ZIP WinForms sang Windows. Mở `winforms\MauTheu.slnx`, chọn cấu hình **Debug**, đặt **MauTheu.WinForms** làm startup project rồi build. [Cài môi trường WinForms](https://learn.microsoft.com/en-us/dotnet/desktop/winforms/get-started/create-app-visual-studio) · [Đặt startup project và chạy F5](https://learn.microsoft.com/en-us/visualstudio/get-started/csharp/run-program)

Lần đầu cần đặt thư mục `runner` cạnh file `MauTheu.exe` do build Debug tạo. Các lệnh PowerShell dưới đây build project và đặt runner đúng chỗ cho cấu hình Debug mặc định. Nếu đã đổi Output path trong Visual Studio, dùng thư mục chứa `MauTheu.exe` của bạn.

```powershell
dotnet build .\winforms\src\MauTheu.WinForms\MauTheu.WinForms.csproj -c Debug
Expand-Archive -LiteralPath .\dist\Mau-Theu-WinForms-x64.zip -DestinationPath .\dist\WinForms-extracted -Force

$debugRunner = ".\winforms\src\MauTheu.WinForms\bin\Debug\net10.0-windows\runner"
New-Item -ItemType Directory -Path $debugRunner -Force | Out-Null
Copy-Item -Path ".\dist\WinForms-extracted\runner\*" -Destination $debugRunner -Recurse -Force
Copy-Item -LiteralPath .\HUONG_DAN_WINDOWS.md -Destination (Split-Path -Parent $debugRunner) -Force
```

Khi sửa Python hoặc thay model trong mã nguồn, đồng bộ các tệp này vào runner Debug để lần chạy tiếp theo dùng nội dung mới.

```powershell
$runnerSources = @("ve_theu.py", "approved_drawing.py", "mau_theu.py", "native_shapes.py", "stitch_engine.py", "windows_apps.py", "pes_export.py")
Copy-Item -LiteralPath $runnerSources -Destination $debugRunner -Force
Copy-Item -LiteralPath .\models\loai-mui.json.gz -Destination (Join-Path $debugRunner "models") -Force
```

Nút **Vẽ** và lệnh `--export-pes` cần runtime có `pyembroidery`. Dùng runner từ ZIP WinForms đã đóng gói kèm thư viện này. [Cách thử xuất PES từ ZIP](#thử-xuất-pes-từ-zip-đã-giải-nén)

Bấm **F5** trong Visual Studio. Đặt breakpoint ở `MainForm.Analyze` để xem dữ liệu từ giao diện, `PythonPreviewEngine.BuildCommand` để xem tham số gọi model, hoặc `PythonPlanContract.Decode` để xem kết quả trả về. Muốn khởi động bản Debug từ PowerShell, dùng lệnh sau.

```powershell
dotnet run --project .\winforms\src\MauTheu.WinForms\MauTheu.WinForms.csproj -c Debug --no-build
dotnet test .\winforms\tests\MauTheu.Tests\MauTheu.Tests.csproj -c Debug
```

### Debug Python riêng trên Windows

F5 theo dõi tiến trình C#. Model chạy trong một tiến trình Python riêng. Có thể tái hiện cùng yêu cầu với `pdb` và đúng runtime đang dùng trong Debug.

```powershell
& (Join-Path $debugRunner "runtime\python.exe") -B -X utf8 -m pdb (Join-Path $debugRunner "ve_theu.py") vi_du.png --app pe-design --width-mm 80 --plan
```

Để debug nút **Vẽ**, đặt breakpoint ở `MainForm.Draw`, `PythonDrawingEngine.ExportAsync` hoặc `EmbroideryTransfer.ImportAsync`. Worker `approved_drawing.py --export-pes` nhận kế hoạch từ WinForms qua stdin. Lệnh `ve_theu.py --export-pes` bên dưới dùng để thử xuất riêng từ ảnh nguồn.

### Publish từ Windows

Dùng cùng đích `win-x64`. Đặt wheel đã tải ở mục trên vào `dist`. Lệnh đóng gói bên dưới dùng Python đi kèm đã giải nén ở bước Debug. Script mặc định lấy runtime từ `dist\Mau-Theu-Windows-x64-Ve-Truc-Tiep.zip`.

```powershell
dotnet publish .\winforms\src\MauTheu.WinForms\MauTheu.WinForms.csproj -c Release -r win-x64 --self-contained true -o .\dist\WinForms-build
& .\dist\WinForms-extracted\runner\runtime\python.exe -B .\winforms\package.py --publish-dir .\dist\WinForms-build --pyembroidery-wheel .\dist\phase-c-wheels\pyembroidery-1.5.1-py2.py3-none-any.whl --phase-c-wheel-dir .\dist\phase-c-wheels
```

### Thử xuất PES từ ZIP đã giải nén

Mở PowerShell tại thư mục chứa `MauTheu.exe`. Chạy lệnh với ảnh SVG có lỗ đi kèm gói.

```powershell
& .\runner\runtime\python.exe -B .\runner\ve_theu.py .\vi_du.svg --app pe-design --width-mm 80 --export-pes .\vi_du-pe-design.pes
& .\runner\runtime\python.exe -B .\runner\ve_theu.py .\vi_du.svg --app wilcom --width-mm 80 --export-pes .\vi_du-wilcom.pes
```

Mỗi lệnh trả JSON tóm tắt file sau khi đọc lại. Mở file PES trong trình xem hoặc phần mềm thêu để xác nhận màu, kích thước và lỗ còn trống. Xem [cách xuất và đối chiếu PES](docs/THIET_KE_VIEN_VA_VUNG_THEU.md#xuất-file-máy-thực-tế-brother-pes-v6-và-kiểm-chứng-đọc-lại-đa-mẫu).

## Kiểm tra khi gặp lỗi

| Dấu hiệu | Cách kiểm tra |
|---|---|
| `dotnet` không tìm thấy hoặc SDK thấp hơn 10 | Kiểm tra `dotnet --info` và cài .NET 10 SDK đúng kiến trúc. |
| F5 mở Form nhưng báo thiếu bộ chạy model | Kiểm tra có `runner/runtime/python.exe`, `runner/ve_theu.py` và `runner/models/loai-mui.json.gz` cạnh bản `MauTheu.exe` đang chạy. |
| Phân tích được nhưng nút Vẽ báo thiếu hỗ trợ PES | Kiểm tra `runner/approved_drawing.py`, `runner/pes_export.py` và `runner/runtime/Lib/site-packages/pyembroidery`. Đồng bộ script và dùng runtime từ ZIP WinForms đã đóng gói đầy đủ. |
| Phiên bản kế hoạch thêu không tương thích | Dùng runner trong ZIP WinForms hiện tại hoặc đồng bộ mã nguồn mới vào runner Debug. |
| Model cho kết quả khác giữa hai máy | Dùng cùng ảnh, cùng bề rộng, cùng model và cùng `--app`. So lại lựa chọn Auto hoặc ghi đè và hướng mũi. |
| Không mở được `MauTheu.exe` trên Mac | Chạy model với `--plan` trên Mac. Mở app WinForms trên Windows. |
