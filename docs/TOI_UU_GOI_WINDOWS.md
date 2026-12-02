# Dung lượng và hiệu năng gói Windows

Phase 6 chuẩn bị gói thương mại Windows x64 chứa WinForms, runner và model. Ưu tiên cài trên máy sạch và suy luận offline sau khi cài. Đo dung lượng tải xuống, dung lượng cài và thời gian phản hồi riêng cho từng phương án.

## Mốc đo hiện tại

Số đo ngày 02/12/2026 từ `dist/Mau-Theu-WinForms-x64.zip`. Số byte sau giải nén là tổng kích thước file trong ZIP, chưa tính filesystem, cache, license hoặc cập nhật của bản Store.

| Thành phần | Đã nén | Sau giải nén |
|---|---:|---:|
| Gói ZIP đầy đủ | 118,5 MiB | 308,1 MiB |
| Python và thư viện trong `runner/runtime` | 70,2 MiB | 190,4 MiB |
| WinForms và .NET self-contained | 47,9 MiB | 117,4 MiB |
| OpenCV, nằm trong nhóm Python ở trên | 45,9 MiB | 125,8 MiB |
| DLL FFmpeg của OpenCV, nằm trong nhóm OpenCV ở trên | 16,1 MiB | 39,3 MiB |
| Model `loai-mui.json.gz` | Khoảng 110 KiB | Khoảng 110 KiB |

Các mục tiêu kỹ thuật đề xuất cho bản thương mại là **≤ 100 MiB tải xuống** và **≤ 260 MiB file đã cài**, với thời gian khởi động và phân tích duy trì ít nhất ngang baseline trên máy Windows đích. Đây là ngân sách dự án. Kết quả đo bản phát hành phải ghi theo container thực tế, vì ZIP và MSIX có thể chênh nhau. Nếu đạt ổn định nhưng vượt ngân sách, ghi lý do và cân nhắc phương án tối ưu tiếp trước khi chốt.

## Thứ tự tối ưu

| Ưu tiên | Thay đổi | Cách xác nhận |
|---|---|---|
| 1 · Build có thể lặp lại | Chốt .NET SDK, Python embeddable, wheel x64 và checksum. Lập danh sách file yêu cầu để dựng runner release độc lập. Giữ `opencv-python-headless`, NumPy và `resvg-py` ở pipeline hiện tại. Runtime win-x64 đã đóng gói không kèm scikit-learn/pyembroidery. Tách PDB, báo cáo huấn luyện nội bộ và dữ liệu khách khỏi bộ cài bán. Giữ notices và các file giấy phép. | Hai lượt build từ cùng nguồn có manifest file và cấu hình so được. Máy sạch chạy ứng dụng khi thiếu Python hệ thống và không có SDK cài sẵn. [Python embeddable](https://docs.python.org/3.13/using/windows.html#the-embeddable-package) |
| 2 · Tối ưu OpenCV | Đo wheel headless hiện tại, rồi thử một build tối thiểu từ nguồn OpenCV đã chốt cho Windows x64. Xem xét tắt video/FFmpeg vì luồng đang xử lý ảnh tĩnh. Giữ định dạng giải mã ảnh và các phép xử lý đang dùng, gồm imgcodecs, imgproc và numpy interop. Kiểm tra link native bằng bản cài máy sạch. | A/B so PNG trong suốt, nhiều vùng, Unicode, SVG có lỗ, khổ và hướng. Có SBOM, notices và báo cáo ảnh sai khác. Chỉ chọn build tối thiểu sau khi chứng minh tính năng và giấy phép. [Build OpenCV cho Python](https://github.com/opencv/opencv-python#manual-builds) · [Cấu hình build OpenCV](https://docs.opencv.org/4.x/db/d05/tutorial_config_reference.html) |
| 3 · So phương án .NET | Giữ self-contained làm mốc. Đo framework-dependent nếu kênh cài cung cấp được đúng Windows Desktop Runtime trên máy sạch. So số byte cả các phụ thuộc tải thêm và startup thực tế. Thử single-file khi có lý do vận hành cụ thể và đo giải nén lúc mở. | Ghi lựa chọn, điều kiện cài offline và số byte tải thật. SDK hiện tắt hỗ trợ trimming cho WinForms, nên giữ cấu hình WinForms có hỗ trợ chính thức. [Xuất single-file](https://learn.microsoft.com/en-us/dotnet/core/deploying/single-file) · [Giới hạn trimming](https://learn.microsoft.com/dotnet/core/deploying/trimming/incompatibilities#windows-forms) |
| 4 · Giảm phụ thuộc về sau | Nếu Python/OpenCV vẫn chiếm phần lớn, đánh giá backend C# hoặc thư viện xử lý ảnh nhỏ hơn qua `IPreviewEngine`. Forest JSON đủ nhỏ để thử đọc trực tiếp bằng C#. Đo toàn bộ pipeline gồm raster SVG, phân vùng, hình học, suy luận và adapter vẽ trước khi chọn. | Đối chiếu hình học và dự đoán theo cùng bộ mẫu, với ngưỡng sai khác định nghĩa trước. Chỉ đổi backend khi giảm được chi phí duy trì hoặc dung lượng đáng kể. [Kiến trúc và hợp đồng](KIEN_TRUC_CLEAN_WINFORMS.md) |

## Cách đo trước và sau

```sh
.venv/bin/python -B - <<'PY'
from pathlib import Path
from zipfile import ZipFile

package = Path('dist/Mau-Theu-WinForms-x64.zip')
with ZipFile(package) as archive:
    entries = [entry for entry in archive.infolist() if not entry.is_dir()]
    print(f'Download {package.stat().st_size / 2**20:.1f} MiB')
    print(f'Payload {sum(entry.file_size for entry in entries) / 2**20:.1f} MiB')
    for entry in sorted(entries, key=lambda item: item.compress_size, reverse=True)[:10]:
        print(f'{entry.compress_size / 2**20:5.1f} MiB  {entry.filename}')
PY
```

Lặp phép đo với gói MSIX và ghi số liệu đã cài trên Windows x64 sạch. Cố định phần cứng, phiên bản app/model, lần chạy nguội và DPI. Ghi lần đầu mở app, thời gian preview PNG/SVG đơn giản và `C05.PNG` ở 80 mm, bộ nhớ cực đại của Form và worker, thời gian phản hồi khi zoom mẫu lớn, dung lượng cài và dung lượng tải bản cập nhật. Chạy lặp để ghi trung vị và khoảng dao động. Ghi cả lỗi khởi động và test offline.

Mọi diff về dung lượng cần kèm số đo, thay đổi phụ thuộc, phiên bản gói và kết quả khói PNG/SVG ở cả hai đích. Chạy WACK cho gói MSIX và kiểm tra cài, cập nhật, gỡ trên máy sạch sau thay đổi runtime. [Review release](../REVIEWER.md) · [Quy trình Store](PHAT_HANH_MICROSOFT_STORE.md)
