# Quy trình Kiểm duyệt & Cổng Nghiệm thu Phát hành (REVIEWER)

**Cập nhật · 07/12/2026.** Dùng checklist này khi review PR, đánh giá model hoặc duyệt bản phát hành `.EXE` thương mại. Ghi rõ `PASS`, `FAIL`, `PENDING` hoặc `N/A` kèm bằng chứng tái hiện được (lệnh chạy, SHA-256, ảnh màn hình, ảnh thêu mẫu thật). *(Đã loại bỏ hoàn toàn các mục Microsoft Store / MSIX / WACK.)*

---

## 1. Cổng kiểm tra bắt buộc cho MỌI thay đổi

- [ ] **Đúng Phase & Đúng Phạm vi:** Thay đổi khớp kế hoạch trong [KE_HOACH_WINFORMS.md](KE_HOACH_WINFORMS.md) và đặc tả tương ứng; không tự ý mở rộng sang kênh Microsoft Store hay hack định dạng `.EMB`.
- [ ] **Sạch Clean Architecture:** `Domain` và `Application` không phụ thuộc WinForms/Avalonia/SkiaSharp/Python/Win32. Biên giao tiếp số CLI/JSON dùng `InvariantCulture` và xử lý đường dẫn tiếng Việt Unicode sạch.
- [ ] **Sạch Bản quyền (Cổng chặn cứng):**
  - Không có thư viện `GPL` / `AGPL` / `Non-Commercial` (cấm `PyMuPDF`, `Ghostscript GPL`, copy code `Ink/Stitch`, `RMBG-1.4`).
  - Không có dữ liệu từ sổ cách ly (`mau_theu*`, `mau_theu_geneva` CC BY-SA 4.0) lọt vào model thương mại, bộ cài bán hoặc bằng chứng công khai.
  - Không có khóa bí mật (Ed25519 Private Key, chứng chỉ Code Signing, artwork riêng của khách) trong diff/repo.
- [ ] **Không lệch tài liệu (Zero Doc Drift):** Nếu thay đổi schema, tham số mặc định, định dạng hỗ trợ hoặc danh sách phụ thuộc đóng gói → tài liệu tương ứng đã được cập nhật cùng PR.

---

## 2. Cổng kiểm tra chuyên sâu theo từng phân hệ

| Phân hệ thay đổi | Tiêu chí & Bằng chứng bắt buộc Reviewer phải kiểm tra |
|---|---|
| **1. Stitch Engine (`QA-01..03`)** | • **`QA-01` (Xuyên suốt & Không cắt chỉ thừa):** `0` lệnh `TRIM` giữa Underlay và Cover cùng vùng; tiến trình chạy xuyên suốt 1 chiều (kiểm tự động bằng `pyembroidery` + ảnh mô phỏng đường kim).<br>• **`QA-02` (Độ dày chuẩn xưởng):** Mảng `≥ 25 mm²` có đủ Edge Run + Tatami/Zig-Zag Underlay; mật độ hàng thực đo khớp preset V2 ([HUONG_DAN_VAI_VA_MUI.md](HUONG_DAN_VAI_VA_MUI.md)).<br>• **`QA-03` (Khít bố cục, không hở vải):** Bật Pull Comp theo vải + chồng mép tiếp giáp `≥ 0.40 mm` thực đo (không tràn nền ngoài / không lấp lỗ thật).<br>• **Lưu ý tách luồng:** Reviewer chốt `PASS` theo bộ đo tự động & mô phỏng (**Track 1**); phần thêu vải thật (`HW-02`) ghi vào Danh mục Chủ dự án tự nghiệm thu riêng, **không chặn** chuyển Phase. |
| **2. Bộ phân tích & Đa định dạng Ảnh** | • Test cùng logo ở `.png`, `.jpg` (nén thấp), `.webp`, `.bmp`, `.svg` (vector gốc không rasterize), `.pdf`: đúng hướng EXIF, đúng màu sRGB, không vỡ nhiễu JPEG.<br>• Ảnh SVG có lỗ & nét mảnh giữ mượt đường cong, không rò lỗ `0.0%`. |
| **3. Đa định dạng File Thêu (KEY)** | • Test round-trip **Đọc → Sửa màu/thứ tự → Xuất → Mở lại** trên `.mtheu`, `.pes`, `.dst` (+`.edr`/`.inf` + Phiếu PDF), `.jef`, `.exp`, `.vp3`, `.u01`, `.svg`.<br>• Xác nhận UI thích ứng đúng theo `FormatCapabilities` (ẩn/hiện đúng công cụ giữa `Object Mode`, `Colored Stitch Mode` và `Industrial Stitch Mode`). |
| **4. AI Quality Gate & Nút Tối giản ảnh** | • Test đủ 3 nhóm ảnh (logo phẳng, ảnh mờ/nhiễu/gradient, ảnh chân dung): Recall nhóm cần tối giản `≥ 95%`, thời gian CPU `≤ 150 ms`.<br>• Ảnh sau khi bấm **Tối giản sang mẫu thêu** giảm rõ số màu & mảnh vụn, chạy tiếp ra file thêu sạch `0` lỗi rò lỗ; xác nhận model tách nền là `U²-Netp` (Apache-2.0) hoặc `BiRefNet` (MIT). |
| **5. Model Training Thương mại** | • Xác minh `manifest.json`, `run.json`, `acceptance.json`, `approval.json` khớp SHA-256; **0% mẫu trùng sổ cách ly bản quyền**; tách nhóm họ thiết kế sạch không rò rỉ.<br>• Tập Acceptance **100% nhãn người** (cấm nhãn suy heuristic), đạt `Macro F1 ≥ 0.90`, `SATIN Recall (1.2–2.5 mm) ≥ 0.92`, không bị Model Collapse. |
| **6. Giao diện (Avalonia + SkiaSharp / WinForms)** | • Ảnh chụp thực tế ở cả **Light/Dark mode**, **Tiếng Việt & Tiếng Anh**, **100% / 125% / 150% DPI**.<br>• Test mẫu `30.000+` mũi: zoom/pan & Stitch Simulator mượt 60fps, không cắt chữ, đổi ngôn ngữ không mất dữ liệu phiên làm việc. |
| **7. Bộ cài `.EXE`, License & Support** | • Xác minh build tái lập `MauTheu-Setup-x64.exe` + Delta `.nupkg` sạch 0 file cách ly, test tự động ký/xác minh License Ed25519 offline và nút **Export Support Bundle 1-Click** (**Track 1**).<br>• Các ca cài đặt thực tế trên máy Windows sạch (`HW-05`) liệt kê vào Danh mục Chủ dự án tự nghiệm thu riêng trước khi mở bán công khai. |

---

## 3. Lỗi chặn phát hành (Release Blockers — Hễ có 1 mục là `FAIL`)

1. Còn tái diễn bất kỳ lỗi nào trong 3 lỗi thực tế **`QA-01`** (cắt chỉ lung tung / không xuyên suốt), **`QA-02`** (thêu mỏng), **`QA-03`** (hở lòi vải).
2. Lọt bất kỳ dữ liệu hoặc thư viện vi phạm bản quyền (`GPL`/`AGPL`/`CC BY-SA`/`Non-Commercial`/mẫu thương hiệu) vào model hoặc bộ cài bán.
3. Làm hỏng/ghi đè mất file thêu gốc của khách hoặc sai kích thước mm / vượt giới hạn mũi phần cứng của máy thêu.
4. Lỗi cài đặt `.EXE`, lỗi kích hoạt license trên máy xưởng không có mạng, hoặc cập nhật version làm mất cấu hình/preset của khách.

---

## 4. Mẫu biên bản ghi kết quả Review

```text
Phase / Phạm vi / PR:
Phiên bản App / Commit / SHA-256 bộ cài .EXE:
Model SHA-256 & Hồ sơ bản quyền (manifest / approval):
Môi trường test (macOS / Windows build / DPI / Locale):
Kết quả test tự động (Python + C#):
Kết quả kiểm tra QA-01 / QA-02 / QA-03 (Simulator & Thêu mẫu thật):
Kết quả đa định dạng (Ảnh & File thêu):
Lỗi chặn / Mục còn thiếu / Người xử lý:
Kết luận (PASS / FAIL) & Người review:
```

Tham chiếu nhanh: [KE_HOACH_WINFORMS.md](KE_HOACH_WINFORMS.md) · [PLANNER.md](docs/PLANNER.md) · [WORKER.md](docs/WORKER.md) · [CHECKLIST_PHASE_1.md](CHECKLIST_PHASE_1.md)
