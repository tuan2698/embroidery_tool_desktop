# Kế hoạch Phát hành `.EXE` Trực tiếp, Nâng cấp Version, Bàn giao & Hỗ trợ Khách hàng (Phần 3)

**Cập nhật · 07/12/2026.** Dự án **CHÍNH THỨC LOẠI BỎ kênh Microsoft Store / MSIX** để phù hợp 100% với thói quen sử dụng của các xưởng thêu tại Việt Nam và quốc tế (cài đặt trực tiếp bằng file `.exe` chỉ trong 1 phút, không cần tài khoản Microsoft, không bị giới hạn sandbox hay vướng quy trình duyệt tự động hóa cửa sổ của Store).

Tài liệu này thiết lập quy trình chuẩn công nghiệp cho 5 mảng: **Đóng gói & Ký số `.EXE`**, **Cấp phép License Key (Offline/Online)**, **Nâng cấp Version & Rollback**, **Bàn giao Source / Mở rộng nhiều khách hàng**, và **Hỗ trợ kỹ thuật siêu tốc**.

---

## 1. Chiến lược Đóng gói Bộ cài `.EXE` & Tự động Cập nhật (Auto-Update)

### Lựa chọn công cụ đóng gói chuẩn

| Tiêu chí | **Velopack (Khuyên dùng số 1)** | **Inno Setup (Phương án dự phòng / Cài đặt Offline hoàn toàn)** |
|---|---|---|
| **Trải nghiệm khách xưởng VN** | Tải 1 file `MauTheu-Setup-x64.exe` → click đúp cài trong 5 giây (không cần bấm Next nhiều lần, không cần quyền Admin, cài gọn vào `%LocalAppData%\MauTheu`). | Trình cài Wizard truyền thống (`Next → Next → Finish`), hỗ trợ cài toàn máy (`Program Files`) hoặc chọn ổ đĩa tùy ý. |
| **Tự động nâng cấp Version** | **Có sẵn Delta Auto-Update (siêu nhẹ!):** Thay vì bắt khách tải lại cả 130 MiB mỗi lần sửa lỗi nhỏ, Velopack chỉ tải gói vá khác biệt **2–8 MiB** (Delta `.nupkg`) chạy nền và tự khởi động lại! | Không có sẵn auto-update; phải tích hợp thêm `WinSparkle` hoặc viết bộ check version tải full `.exe`. |
| **Ký số chống cảnh báo Windows SmartScreen** | Tích hợp trực tiếp lệnh `vpk` với **Azure Trusted Signing** hoặc USB Token OV/EV (`signtool.exe`). | Gọi `signtool.exe` qua chỉ thị `SignTool=` trong script `.iss`. |
| **Hỗ trợ máy xưởng KHÔNG CÓ MẠNG** | Cung cấp song song file `MauTheu-Setup-x64.exe` (Full Offline Installer) gửi qua USB/Zalo/Drive; khi nào máy có mạng mới tự check bản mới. | Rất mạnh cho cài đặt thuần offline. |

### Khuyến nghị triển khai
- **Dùng `Velopack` làm chuẩn phân phối chính** (sinh đồng thời `MauTheu-Setup-x64.exe` để cài mới / gửi USB offline + bộ file `releases.win.json` và delta `.nupkg` đẩy lên CDN / Cloudflare R2 / GitHub Releases để tự động cập nhật cho toàn bộ khách hàng đang dùng).
- **Chống Windows Defender SmartScreen ("Windows protected your PC"):**
  - *Bắt buộc trước khi bán rộng rãi:* Ký toàn bộ `.exe` và `.dll` chính bằng chứng chỉ **Code Signing** (ưu tiên **Azure Trusted Signing** nếu đủ điều kiện doanh nghiệp hoặc chứng chỉ **OV/EV Code Signing** từ Sectigo/DigiCert) để khách xưởng mở file `.exe` chạy mượt, không bị Windows chặn đỏ gây mất uy tín.

---

## 2. Quản lý Bản quyền / License Key cho nhiều khách hàng (Hỗ trợ máy xưởng Offline)

Đặc thù xưởng thêu VN: **nhiều máy tính điều khiển máy thêu ngắt mạng hoặc mạng chập chờn**, nên hệ thống license **KHÔNG ĐƯỢC bắt online liên tục mỗi lần mở app**!

### Kiến trúc License Lai (Offline Cryptographic Key + Online Activation tùy chọn)
1. **Chữ ký bất đối xứng Ed25519 (100% Offline Verification):**
   - Server/Công cụ cấp key của chủ sản phẩm giữ **Private Key (Ed25519)** bí mật.
   - App `MauTheu.exe` chỉ nhúng **Public Key**.
   - Mỗi khách hàng mua phần mềm được cấp 1 chuỗi/file `license.mtkey` chứa JSON đã ký số:
     ```json
     {
       "license_id": "MT-2026-000142",
       "customer": "Xuong Theu Minh Phat",
       "tier": "pro",
       "machine_fingerprint": "SHA256(CPU+MotherboardUUID+DiskSerial)",
       "issued_at": "2026-12-15",
       "expires_at": null,
       "max_major_version": 1,
       "features": ["multi_format", "simplify_ai", "direct_transfer"]
     }
     ```
2. **Luồng kích hoạt cho 2 loại khách:**
   - **Khách có mạng:** Nhập mã kích hoạt (`XXXX-XXXX-XXXX-XXXX`) → App gửi kèm `machine_fingerprint` lên API nhẹ (Cloudflare Worker / Keygen / Supabase) → nhận về file `license.mtkey` đã ký → từ đó chạy **100% offline vĩnh viễn** (hoặc kiểm tra gia hạn định kỳ 30 ngày nếu bán theo năm).
   - **Khách xưởng ngắt mạng hoàn toàn:** Mở app → bấm **"Sao chép Mã Máy"** gửi qua Zalo cho bộ phận hỗ trợ → bên hỗ trợ sinh file `license.mtkey` gửi lại → khách chọn file là kích hoạt xong ngay lập tức!
3. **Đổi máy / Cài lại Windows:**
   - Chính sách rõ ràng (ví dụ: cho phép reset/chuyển máy tối đa 2 lần/năm qua Zalo/Web Portal) để tránh phiền hà cho khách thật nhưng vẫn chống chia sẻ tràn lan.

---

## 3. Quy trình Nâng cấp Version, Kênh Cập nhật & Rollback An toàn

Khi số lượng khách hàng tăng lên hàng trăm/hàng nghìn xưởng, tuyệt đối không nâng cấp kiểu thủ công gửi từng file ZIP rời rạc. Áp dụng chuẩn **SemVer + Kênh cập nhật (Release Channels)**:

### 3.1. Đánh số phiên bản (`MAJOR.MINOR.PATCH`)
- `MAJOR` (VD `1.x → 2.x`): Thay đổi kiến trúc lớn, đổi gói tính năng hoặc định dạng dự án mới (có bộ chuyển đổi dữ liệu tự động từ v1 lên v2).
- `MINOR` (VD `1.1 → 1.2`): Thêm tính năng mới (ví dụ thêm định dạng `.JEF`/`.VP3`, nâng cấp Model AI v1.2, thêm nút Tối giản chân dung).
- `PATCH` (VD `1.1.0 → 1.1.1`): Vá lỗi khẩn cấp (`QA-01..03`, lỗi đọc file JPG lỗi EXIF, lỗi tương thích bản update PE-DESIGN).

### 3.2. Hai kênh phát hành (Canary / Stable)
1. **Kênh `Beta / Pilot` (5–10 xưởng thân thiết):** Nhận bản cập nhật trước 3–7 ngày để kiểm chứng thực tế trên nhiều đời máy Windows và nhiều loại vải.
2. **Kênh `Stable` (Toàn bộ khách hàng):** Chỉ đẩy lên kênh `Stable` sau khi kênh `Beta` không có lỗi chặn (`crash`, `hỏng file thêu`, `sai mật độ`).

### 3.3. Bảo toàn dữ liệu & Rollback tức thì
- **Tách biệt hoàn toàn thư mục Cài đặt và Dữ liệu người dùng:**
  - Code & Runtime nằm ở `%LocalAppData%\MauTheu\current\` (Velopack tự thay thế khi update).
  - Cấu hình, Preset vải tự tạo của xưởng, License key, lịch sử mẫu gần đây và Log nằm ở `%AppData%\MauTheu\` → **cập nhật hay gỡ cài lại tuyệt đối KHÔNG MẤT dữ liệu khách!**
- **Tương thích ngược Model & Schema:**
  - Mọi file dự án `.mtheu` và cài đặt đều mang `schema_version`; bản mới luôn đọc được file của bản cũ (auto-migrate).
- **Rollback khẩn cấp trong 5 phút:** Nếu bản `1.2.1` phát sinh lỗi lạ ngoài hiện trường, chỉ cần trỏ manifest `releases.win.json` về lại gói `1.2.0` (hoặc đẩy bản `1.2.2` build từ tag `v1.2.0`) và cung cấp link tải trực tiếp bản `1.2.0` trong trang tải về.

---

## 4. Quy trình Bàn giao Source Code / Triển khai cho Khách hàng Doanh nghiệp (Enterprise / White-Label)

Khi phát triển lớn hoặc có đối tác mua đứt mã nguồn / đặt hàng bản riêng (white-label cho chuỗi xưởng lớn), cần chuẩn hóa sẵn 4 gói bàn giao sạch sẽ để tránh rò rỉ dữ liệu nội bộ hay vướng kiện tụng bản quyền:

### Checklist Bàn giao Source Code Sạch (Clean Handover Package)
1. **Kiểm toán sạch kho mã nguồn trước khi bàn giao:**
   - **Xóa/tách 100% dữ liệu cách ly bản quyền** (`mau_theu`, `mau_theu_2`, `mau_theu_3`, `mau_theu_geneva`, `models/loai-mui.json.gz` bản experimental cũ) — **CHỈ bàn giao** mã nguồn + model thương mại v1.0 đã ký `approval.json` + bộ fixture test sạch bản quyền (`vi_du.png`, `vi_du.svg` và các mẫu tự tạo).
   - **Xóa 100% khóa bí mật:** Không bao giờ đưa Private Key Ed25519, chứng chỉ Code Signing, mật khẩu server hay log/artwork thật của khách hàng khác vào repo bàn giao.
2. **Hồ sơ Giấy phép & SBOM (Software Bill of Materials):**
   - Xuất tự động danh sách toàn bộ thư viện bên thứ ba kèm giấy phép (`NOTICE.txt` / `SBOM.spdx.json`): `.NET 10` (MIT), `Avalonia UI` (MIT), `SkiaSharp` (MIT), `OpenCV` (Apache-2.0), `pyembroidery` (MIT), `resvg-py` (MIT/MPL), `svgelements` (MIT), `shapely` (BSD-3), `VTracer` (MIT), `U²-Netp` (Apache-2.0) / `BiRefNet` (MIT). Đảm bảo **0 thư viện GPL/AGPL/Non-Commercial**.
3. **Script 1-lệnh tái tạo Build (Reproducible CI/CD):**
   - Đóng gói pipeline build tự động (GitHub Actions `windows-latest` hoặc script PowerShell nội bộ) từ checkout sạch → chạy toàn bộ unit/integration test → build UI + đóng gói Python runtime khóa SHA-256 → xuất `MauTheu-Setup-x64.exe`.
4. **Tài liệu chuyển giao đầy đủ:**
   - Đính kèm bộ tài liệu kiến trúc (`KIEN_TRUC_CLEAN_WINFORMS.md`), tài liệu engine (`CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md`), đa định dạng (`HO_TRO_DA_DINH_DANG_FILE_THEU.md`), hướng dẫn train (`HUONG_DAN_TRAIN_AI_LOCAL.md`), và tài liệu vận hành (`PLANNER.md`, `WORKER.md`, `REVIEWER.md`).

---

## 5. Quy trình Hỗ trợ Khách hàng Nhanh nhất có thể (Rapid Support Playbook)

Mục tiêu: **Xử lý 80% sự cố của khách xưởng trong vòng < 15 phút** mà không cần hỏi đi hỏi lại qua tin nhắn hay phải remote vào máy khách ngay lập tức.

### 5.1. Công cụ tích hợp sẵn ngay trong App ("Gửi Báo lỗi & Chẩn đoán 1-Click")
Thêm mục **Trợ giúp → Tạo gói hỗ trợ kỹ thuật (`Export Support Bundle`)** xuất ra 1 file ZIP nhỏ (`support-YYYYMMDD-HHMM.zip`) gửi thẳng qua Zalo/Email cho kỹ thuật viên, chứa:
1. `system_info.json`: Phiên bản App, phiên bản Model AI (SHA-256), phiên bản Windows & DPI màn hình, cấu hình CPU/RAM, danh sách phần mềm thêu phát hiện được (PE-DESIGN/Wilcom).
2. `app_logs.txt` & `worker_stderr.txt`: 500 dòng log gần nhất (tự ẩn tên user/đường dẫn nhạy cảm nếu cần) + stack trace crash gần nhất.
3. `last_plan_metrics.json`: Thông số cài đặt gần nhất (khổ mm, loại vải, mật độ, số vùng, số mũi, số TRIM).
4. *(Tùy chọn người dùng tích chọn rõ ràng)*: Đính kèm ảnh nguồn và file thêu vừa xuất bị lỗi để kỹ thuật viên tái hiện chính xác **100% trong 10 giây** trên máy dev!

### 5.2. Ma trận phân tuyến hỗ trợ nhanh (Support Tiers)

| Nhóm vấn đề khách hay gặp | Cách xử lý nhanh (SLA mục tiêu) | Công cụ hỗ trợ |
|---|---|---|
| **Cấp 1 · Lỗi cài đặt / SmartScreen / Kích hoạt Key Offline (< 5 phút)** | Gửi sẵn video ngắn 60 giây + tài liệu ảnh hướng dẫn cài & kích hoạt mã máy trên Zalo OA / Trang Docs; công cụ nội bộ sinh key `license.mtkey` trong 10 giây. | Zalo OA / Telegram Support Bot + Keygen Portal. |
| **Cấp 2 · Chất lượng mẫu thêu (mỏng/hở/ảnh mờ khó tách màu) (< 15 phút)** | Xin file `support-*.zip` → mở tái hiện trên máy kỹ thuật → chỉnh preset vải / bật nút **Tối giản sang mẫu thêu** / hướng dẫn chỉnh 1–2 vùng → gửi lại file dự án `.mtheu` đã chỉnh chuẩn cho khách mở lên thêu ngay! | Gửi trực tiếp file `.mtheu` qua Zalo (ưu thế cực lớn của định dạng dự án gốc!). |
| **Cấp 3 · Lỗi tương thích phần mềm đích / Lỗi máy Windows lạ (< 30 phút)** | Hỗ trợ từ xa qua **UltraViewer / AnyDesk** (2 công cụ 99% xưởng thêu VN cài sẵn) kết hợp xem `app_logs.txt`. Ghi nhận case vào bảng lỗi để ra bản vá `PATCH` tự động đẩy qua Velopack. | UltraViewer / AnyDesk + Issue Tracker + Delta Update Velopack. |

## 6. Dự toán Chi phí Phát sinh (Minh bạch 0 đồng vs Tùy chọn Thương mại)

Toàn bộ giai đoạn **phát triển, nâng cấp engine, nâng cấp UI Avalonia + SkiaSharp, train lại model AI sạch bản quyền, tối giản ảnh offline và thử nghiệm xưởng (Phase A → E)** có **chi phí phần mềm = 0 đồng ($0)** vì 100% dùng công nghệ mã nguồn mở giấy phép thương mại (`MIT` / `Apache-2.0` / `BSD`) và train/chạy hoàn toàn trên CPU MacBook M3 + máy Windows local.

| Hạng mục | Giai đoạn phát sinh | Chi phí thực tế | Bắt buộc ở v1? | Phương án 0 đồng (nếu muốn tiết kiệm tối đa) |
|---|---|---|---|---|
| **Toàn bộ thư viện code, UI Engine (`Avalonia` + `SkiaSharp`), `pyembroidery`, `VTracer`, `U²-Netp`/`BiRefNet`, `Velopack`, `Ed25519` License** | Phase A → F | **$0** | Bắt buộc (Miễn phí) | Đã miễn phí 100% (MIT / Apache-2.0 / BSD). |
| **Huấn luyện Model AI** (`Stitch Classifier v2`, `Quality Gate`) | Phase E | **$0** | Bắt buộc (Miễn phí) | Train bằng CPU trên MacBook M3 / máy Windows sẵn có, không cần thuê GPU cloud. |
| **Hosting bản cài `.EXE`, Delta Update (`Velopack`) & API kích hoạt Key** | Phase F | **$0 / tháng** *(Free Tier)* | Bắt buộc khi bật auto-update | Dùng **Cloudflare R2 Free Tier** (10 GB lưu trữ, 10 triệu lượt đọc/tháng, **0 đồng phí băng thông Egress**) + **Cloudflare Workers Free Tier** hoặc **GitHub Releases**. Chỉ tốn ~$1–$5/tháng khi vượt > 10 GB hoặc > 50.000 máy hoạt động! |
| **Tên miền (Domain) & Trang tải về** | Phase F | **~$10–$25 / năm** *(~250k–600k VNĐ)* | Tùy chọn | Dùng link tải trực tiếp GitHub / Google Drive / Zalo ở giai đoạn đầu ($0); hosting web bằng Cloudflare Pages ($0). |
| **Chứng chỉ Ký số Windows (`Code Signing`)** chống cảnh báo đỏ SmartScreen | Phase F *(khi bán đại trà)* | • **Certum OV Cloud:** ~$99–$130/năm *(~2.5–3.3tr VNĐ)*<br>• **Certum/Sectigo EV:** ~$290–$350/năm *(~7.3–8.8tr VNĐ)*<br>• **Azure Artifact Signing:** $9.99/tháng *(cần kiểm tra điều kiện pháp nhân VN)* | **Không bắt buộc lúc Pilot; Rất nên có khi bán đại trà cho khách lạ** | Giai đoạn đầu bán cho xưởng quen/hỗ trợ qua Zalo có thể phát hành `.exe` chưa ký ($0) kèm hướng dẫn bấm *More info → Run anyway*. Khi có doanh thu ổn định mới mua Certum Cloud (mua trực tuyến từ VN, không cần gửi USB cứng). |
| **Wilcom Embroidery Web API (xuất `.EMB` chính hãng)** | Sau v1 (v2/Enterprise) | Theo hợp đồng đối tác Wilcom (cao) | **KHÔNG** | v1 dùng `.DST`+`.EDR` / `.PES` v6 / `.SVG` ($0) đã mở hoàn hảo trên Wilcom. |
| **AI Cloud vẽ lại ảnh chụp thành Chibi/Cartoon (Generative)** | Sau v1 (v2 tùy chọn) | Trả phí API theo lượt | **KHÔNG** | v1 dùng 100% pipeline offline (`U²-Netp`/`BiRefNet` + Mean-Shift + `VTracer` = $0). |

> [!IMPORTANT]
> **Chốt phương án ngân sách v1.0 (07/12/2026): 0 ĐỒNG ($0).**
> - Toàn bộ v1.0 phát hành theo cấu hình **0 đồng**: đóng gói `.EXE` + cập nhật Delta `Velopack` qua **Cloudflare R2 Free Tier** (hoặc GitHub Releases) + **License offline Ed25519** + hướng dẫn mở file SmartScreen cho xưởng (chưa mua chứng chỉ Code Signing hay tên miền riêng).
> - Các khoản có phí (Certum OV Cloud ~\$99–\$130/năm, tên miền ~\$10–\$25/năm) được tách sang **giai đoạn mở bán đại trà sau v1.0** khi đã có khách hàng và doanh thu ổn định.

## 7. Tài liệu tham khảo kỹ thuật

- [Velopack — Cross-Platform Installer & Delta Auto-Updater for .NET (MIT)](https://docs.velopack.io/)
- [Microsoft Azure Trusted Signing (Code Signing dịch vụ đám mây)](https://learn.microsoft.com/en-us/azure/trusted-signing/overview)
- [Inno Setup — Windows Installer Script Engine](https://jrsoftware.org/isinfo.php)
- [Ed25519 Offline License Key Design (RFC 8032 / .NET NSec / BouncyCastle)](https://datatracker.ietf.org/doc/html/rfc8032)
