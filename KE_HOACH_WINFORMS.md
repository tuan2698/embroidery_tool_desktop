# Lộ trình Sản phẩm Mẫu Thêu (Phiên bản Làm sạch · Thương mại `.EXE` Đa định dạng)

**Cập nhật · 07/12/2026.** Đây là tài liệu kế hoạch tổng thể duy nhất (Single Source of Truth) đã được làm sạch toàn bộ lỗ hổng cũ, **loại bỏ hoàn toàn kênh Microsoft Store / MSIX**, cập nhật **kết quả nghiệm thu thực tế trên Windows**, và bổ sung các trụ cột sản phẩm mới để đủ chuẩn thương mại hóa cho xưởng thêu Việt Nam và quốc tế.

## 1. Định vị sản phẩm Thương mại v1.0 (ĐÃ CHỐT · 07/12/2026)

> [!IMPORTANT]
> **Quyết định đã chốt cho v1.0:**
> - **Chi phí phần mềm tối ưu nhất = 0 đồng ($0):** 100% công nghệ mã nguồn mở sạch thương mại (`MIT` / `Apache-2.0` / `BSD`), train/chạy CPU offline, phân phối `.EXE` + cập nhật Velopack qua Free Tier (Cloudflare R2 / GitHub Releases), License offline Ed25519. *(Chưa phát sinh chi phí Code Signing, Domain hay Wilcom API trong v1.0 — để dành cho giai đoạn mở bán đại trà sau này.)*
> - **Trọng tâm số 1 của v1.0:** **Bộ phân tích ảnh** (đa định dạng + SVG gốc + AI tối giản ảnh khó/chân dung) **và Bộ xuất/đọc/chỉnh sửa file thêu** (sửa triệt để `QA-01..03`: chạy xuyên suốt ít cắt chỉ, dày kín chuẩn xưởng, khít bố cục không lòi vải + hỗ trợ đa định dạng máy thêu).

**Mẫu Thêu** là ứng dụng desktop chạy **100% offline trên Windows x64** (phát hành trực tiếp dạng bộ cài **`.EXE`**), giúp xưởng thêu và người thiết kế:
1. **Chuyển mọi loại ảnh đầu vào** (`PNG`, `JPG/JPEG`, `WebP`, `BMP`, `TIFF`, `SVG` vector gốc, `PDF/AI`, `DXF`) thành mẫu thêu dày dặn, liền khít, chạy xuyên suốt ít cắt chỉ.
2. **Tự phát hiện ảnh khó/mờ/nhiều màu/ảnh chân dung** và cung cấp nút **1-Click "Tối giản sang mẫu thêu"** (offline AI/CV sạch bản quyền).
3. **Đọc, Chỉnh sửa & Xuất đa định dạng file thêu (Tính năng KEY):** mở, sửa, xem mô phỏng 3D sợi chỉ, chuyển đổi và xuất ra các định dạng máy phổ biến nhất (`.PES`, `.DST` + `.EDR`/`.INF` + Phiếu thêu PDF, `.JEF`, `.EXP`, `.VP3`, `.HUS`, `.XXX`, `.U01`, `.SVG` đường bao và dự án gốc `.mtheu`), với **giao diện tự động thích ứng theo định dạng đang chọn**.
4. **Tích hợp tiện ích vẽ trực tiếp** vào phần mềm đích đang mở (PE-DESIGN 11 đã kiểm thử; Wilcom tích hợp qua luồng chuẩn `.DST`+`.EDR` / `.PES` / `.SVG` thay vì bị chặn bởi Wilcom e2 đời cũ).
5. Hỗ trợ song ngữ **Tiếng Việt & Tiếng Anh**, giao diện hiện đại chuyên nghiệp (**Avalonia UI + SkiaSharp GPU**).

---

## 2. Hiện trạng & Kết quả nghiệm thu thực tế trên Windows (07/12/2026)

| Hạng mục | Trạng thái hiện tại | Kết luận & Hành động |
|---|---|---|
| **Kiến trúc nền C# Clean Architecture + Python worker** | Đã hoạt động trên macOS & Windows | Giữ nguyên ranh giới `Domain` / `Application` / `Infrastructure` khi nâng cấp UI Engine & mở rộng định dạng. |
| **Chất lượng mũi thêu thực tế trên Windows** ([CHECKLIST_PHASE_1.md](CHECKLIST_PHASE_1.md)) | **FAIL (3 lỗi chặn: `QA-01`, `QA-02`, `QA-03`)** | **(1)** Underlay & Cover cắt chỉ lung tung, chưa chạy xuyên suốt 1 chiều; **(2)** File thêu gốc quá mỏng; **(3)** Các mảng màu chưa liền kề khít nhau, hở lòi vải → **Ưu tiên sửa số 1 ở Phase A**. |
| **Bản quyền dữ liệu Model hiện tại** ([BAN_QUYEN_VA_DU_LIEU_TRAIN.md](docs/BAN_QUYEN_VA_DU_LIEU_TRAIN.md)) | **CHẶN THƯƠNG MẠI (Experimental Only)** | Model cũ (`models/loai-mui.json.gz`, 407 PES) chứa mẫu thương hiệu (`doreamon`, `pikachu`, `coca`, `pepsi`, `kirby`...) và Geneva (`CC BY-SA 4.0`). Đã lập sổ cách ly → bắt buộc xây corpus sạch & train lại ở Phase E. |
| **Giao diện WinForms hiện tại** ([THIET_KE_GIAO_DIEN_WINFORMS.md](THIET_KE_GIAO_DIEN_WINFORMS.md)) | Chưa đủ chỉn chu để bán thương mại | Lên kế hoạch chuyển tầng UI sang **Avalonia UI + SkiaSharp** (render 3D sợi chỉ 60fps + dev & debug UI trực tiếp trên MacBook M3!). |
| **Kênh phát hành Microsoft Store** | **ĐÃ LOẠI BỎ** | Chuyển hoàn toàn sang **`.EXE` trực tiếp (Velopack + Code Signing + Ed25519 Offline License)** ([PHAT_HANH_VA_VAN_HANH_EXE.md](docs/PHAT_HANH_VA_VAN_HANH_EXE.md)). |

---

## 3. Cơ chế Nghiệm thu 2 Luồng Tách biệt (Không làm nghẽn tiến độ Code)

Để việc phát triển phần mềm diễn ra liên tục, nhanh và đạt chất lượng kỹ thuật cao nhất trên máy dev (macOS + test tự động) mà **không bị treo chờ test máy Windows/thêu vải thật**, mọi Phase áp dụng **2 luồng nghiệm thu độc lập**:

- **Luồng 1 · Cổng Dev & Tự động (Bắt buộc `PASS` trước khi qua Phase tiếp theo):**
  - Toàn bộ kiểm chứng bằng mã nguồn, đọc lại file thêu qua `pyembroidery`, đo định lượng chính xác (`TRIM == 0` giữa Underlay và Cover, mật độ hàng thực đo khớp preset V2, độ chồng mép `>= 0.40 mm`, `0%` rò lỗ, ảnh mô phỏng đường kim/3D, test round-trip đa định dạng, kiểm toán bản quyền 0% file cách ly, UI/unit tests).
  - **Đạt Luồng 1 là đủ điều kiện chuyển sang Phase tiếp theo ngay lập tức.**
- **Luồng 2 · Danh mục Chủ dự án tự nghiệm thu máy thật (Track riêng, KHÔNG chặn tiến độ code):**
  - Các bài test trên máy tính Windows xưởng, mở trong PE-DESIGN 11 / Wilcom và **thêu thử thực tế trên vải** (Cotton, Polo, Jersey) được gom gọn thành danh mục riêng tại [CHECKLIST_PHASE_1.md](CHECKLIST_PHASE_1.md#3-danh-mục-chủ-dự-án-tự-nghiệm-thu-riêng-trên-máy-thật-track-2--không-chặn-tiến-độ-code) để chủ dự án chủ động test theo thời gian của mình rồi phản hồi lại nếu cần tinh chỉnh thêm.

## 4. Lộ trình triển khai chuẩn (Đã sắp xếp theo đúng thứ tự phụ thuộc)

| Phase | Mục tiêu & Đầu ra chính | Điều kiện chốt Luồng 1 (Dev/Tự động — đủ để qua Phase) | Tài liệu đặc tả |
|---|---|---|---|
| **Phase A · Sửa triệt để chất lượng mũi thêu (`QA-01..03`)** *(Ưu tiên số 1)* | Sửa `pes_export.py` & `native_shapes.py`: (1) Edge-Travel ẩn + ép hướng chạy xuyên suốt 1 chiều, `0` TRIM giữa Underlay & Cover; (2) Nâng mật độ V2 (`0.35–0.38 mm`) + Double Underlay (`Edge Run` + lót lưới `1.8–2.2 mm`, hạ ngưỡng `≥ 25 mm²`); (3) Bật Pull Comp mặc định theo vải (`0.25–0.45 mm`) + Overlap vector `0.45–0.65 mm`; (4) Satin cong Medial Axis + Auto-Split so le. | **PASS 100%** bộ test đọc lại `pyembroidery` & ảnh mô phỏng `QA-01..03` (TRIM underlay→cover `== 0`, mật độ thực đo khớp V2, overlap `≥ 0.40 mm`, rò lỗ `0%`). *(Thêu vải thật `SW-01..03` đưa vào Danh mục Chủ dự án test riêng).* | [CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md](docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md) · [HUONG_DAN_VAI_VA_MUI.md](HUONG_DAN_VAI_VA_MUI.md) |
| **Phase B · Dọn sạch bản quyền dữ liệu (Clean-Room)** *(Chạy song song Phase A)* | Khóa sổ SHA-256 407 file cũ vào kho cách ly nội bộ; lập `corpus_commercial/` sạch 100% (mẫu xưởng tự sáng tác có giấy xác nhận + SVG nguồn mở không ShareAlike `CC0`/`MIT`/`Apache-2.0` + Synthetic SVG). Kiểm tra 0 thư viện GPL/AGPL/Non-Commercial. | `train_model.py` và `package.py --commercial` chặn tự động mọi file trùng sổ cách ly hoặc giấy phép `SA`/`NC`/`GPL`. | [BAN_QUYEN_VA_DU_LIEU_TRAIN.md](docs/BAN_QUYEN_VA_DU_LIEU_TRAIN.md) |
| **Phase C · Đa định dạng Ảnh đầu vào & Đa định dạng File thêu (KEY)** | **Ảnh:** Hỗ trợ `PNG`, `JPG/JPEG`, `WebP`, `BMP`, `TIFF`, `AVIF`, đọc **SVG vector gốc không rasterize**, `PDF/AI` (`pypdfium2` Apache-2.0), `DXF` + khử nhiễu JPEG + EXIF/CMYK.<br>**File thêu:** Hỗ trợ **Đọc → Chỉnh sửa → Xuất lại** đầy đủ `.mtheu`, `.PES`, `.DST` (+`.EDR`/`.INF` + Phiếu thêu PDF), `.JEF`, `.EXP`, `.VP3`, `.HUS`, `.XXX`, `.U01`, `.SVG`; xây dựng `EmbroideryDocument` + `FormatCapabilities` + Bảng mã chỉ (Madeira, Isacord, Brother, Janome) + Re-digitize Stitch-to-Object. | PASS test tự động round-trip **Đọc → Sửa → Xuất → Đọc lại** trên tất cả định dạng `PES ↔ DST (+EDR) ↔ JEF ↔ EXP ↔ VP3 ↔ U01 ↔ MTHEU`; SVG vector giữ nguyên đường cong mượt không qua raster. | [HO_TRO_DA_DINH_DANG_FILE_THEU.md](docs/HO_TRO_DA_DINH_DANG_FILE_THEU.md) · [CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md](docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md) |
| **Phase D · Nâng cấp UI Engine thương mại (Avalonia UI + SkiaSharp)** | Chuyển tầng giao diện sang **Avalonia UI + SkiaSharp GPU** (giữ nguyên `Domain`/`Application`/`Infrastructure`): chế độ Sáng/Tối, mô phỏng sợi chỉ 3D (TrueView) 60fps, **Stitch Simulator** chạy tua ngay trong app, giao diện tự động thích ứng theo `FormatCapabilities`, công cụ Click ẩn vùng nền thừa, Persistent Python worker giảm thời gian chờ. | Chạy mượt & kiểm chứng trực tiếp trên macOS (Light/Dark, EN/VI, 30.000+ mũi 60fps, đủ mọi chế độ `FormatCapabilities`), build & publish sạch `win-x64`. *(Test trên màn hình Windows DPI thực đưa vào Danh mục Chủ dự án).* | [THIET_KE_GIAO_DIEN_WINFORMS.md](THIET_KE_GIAO_DIEN_WINFORMS.md) |
| **Phase E · AI Tối giản ảnh khó/chân dung & Train lại Model thương mại v1.0** | (1) Xây dựng & train **Model Quality Gate** nhận diện ảnh mờ/nhiều màu/nhiễu/chân dung (`READY_FLAT` / `NEEDS_CLEANUP` / `PORTRAIT_OR_PHOTO`).<br>(2) Triển khai nút **1-Click "Tối giản sang mẫu thêu"** (Flat Simplifier + Portrait Line-Art/Posterized) dùng `U²-Netp` (Apache-2.0) / `BiRefNet-lite` (MIT) + Mean-Shift + `VTracer` (MIT).<br>(3) Nâng cấp **Stitch Classifier v2** lên 14 feature hình thái và train sạch trên `corpus_commercial/` (Assisted Human Labeling + Controlled Synthetic SVG — tránh Model Collapse). | Quality Gate Recall ảnh lỗi `≥ 95%` (`≤ 150 ms` CPU); Stitch Classifier v2 đạt **Macro F1 ≥ 0.90** trên tập Acceptance sạch bản quyền (0% rò rỉ họ thiết kế, 0% file cách ly), kiểm chứng ảnh Trước/Sau tối giản đạt chuẩn sinh mũi. | [AI_TOI_GIAN_ANH_SANG_THEU.md](docs/AI_TOI_GIAN_ANH_SANG_THEU.md) · [BAN_QUYEN_VA_DU_LIEU_TRAIN.md](docs/BAN_QUYEN_VA_DU_LIEU_TRAIN.md) · [HUONG_DAN_TRAIN_AI_LOCAL.md](docs/HUONG_DAN_TRAIN_AI_LOCAL.md) |
| **Phase F · Đóng gói `.EXE`, License Key, Auto-Update & Vận hành Khách hàng** | Đóng gói `MauTheu-Setup-x64.exe` bằng **Velopack** (kèm Delta Auto-Update `2–8 MiB`), cấu hình ký số **Code Signing** (tùy chọn khi bán đại trà), tích hợp **License Key Ed25519** (chạy offline hoàn toàn + kích hoạt mã máy qua Zalo/Online), nút **Export Support Bundle 1-Click**, kênh `Beta` / `Stable`, và quy trình bàn giao source sạch + SBOM. | Build tái lập `MauTheu-Setup-x64.exe` + gói Delta `.nupkg` sạch 0 file cách ly, PASS test mã hóa/xác minh Ed25519 offline và xuất `Support Bundle`. *(Test cài đặt thực tế trên máy Windows sạch đưa vào Danh mục Chủ dự án).* | [PHAT_HANH_VA_VAN_HANH_EXE.md](docs/PHAT_HANH_VA_VAN_HANH_EXE.md) · [TOI_UU_GOI_WINDOWS.md](docs/TOI_UU_GOI_WINDOWS.md) |

**Chi phí dự kiến toàn quy trình:** Toàn bộ Phase A → E và đóng gói bản Pilot ở Phase F có **chi phí phần mềm = 0 đồng ($0)**. Chi phí tùy chọn duy nhất khi bán thương mại đại trà là tên miền (~$10–$25/năm) và chứng chỉ ký số Windows Code Signing (~$99–$130/năm cho Certum OV Cloud) — xem bảng chi tiết tại [PHAT_HANH_VA_VAN_HANH_EXE.md](docs/PHAT_HANH_VA_VAN_HANH_EXE.md#6-dự-toán-chi-phí-phát-sinh-minh-bạch-0-đồng-vs-tùy-chọn-thương-mại).

## 5. Bản đồ tài liệu dự án (Documentation Map)

| Chủ đề | Tài liệu chuẩn |
|---|---|
| **Điều phối cho Team & AI Agents** | [PLANNER.md](docs/PLANNER.md) · [WORKER.md](docs/WORKER.md) · [REVIEWER.md](REVIEWER.md) |
| **Nghiệm thu thực tế Windows & Thông số vải/mũi** | [CHECKLIST_PHASE_1.md](CHECKLIST_PHASE_1.md) · [HUONG_DAN_VAI_VA_MUI.md](HUONG_DAN_VAI_VA_MUI.md) |
| **Sửa lỗi sinh mũi (`QA-01..03`) & Đa định dạng ảnh** | [docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md](docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md) · [docs/THIET_KE_VIEN_VA_VUNG_THEU.md](docs/THIET_KE_VIEN_VA_VUNG_THEU.md) |
| **Tính năng KEY: Đọc/Sửa/Xuất đa định dạng file thêu & `.EMB`** | [docs/HO_TRO_DA_DINH_DANG_FILE_THEU.md](docs/HO_TRO_DA_DINH_DANG_FILE_THEU.md) |
| **Giao diện thương mại & Đánh giá UI Engine** | [THIET_KE_GIAO_DIEN_WINFORMS.md](THIET_KE_GIAO_DIEN_WINFORMS.md) · [docs/KIEN_TRUC_CLEAN_WINFORMS.md](docs/KIEN_TRUC_CLEAN_WINFORMS.md) |
| **Bản quyền dữ liệu, Chiến lược Train lại & AI Tối giản ảnh** | [docs/BAN_QUYEN_VA_DU_LIEU_TRAIN.md](docs/BAN_QUYEN_VA_DU_LIEU_TRAIN.md) · [docs/AI_TOI_GIAN_ANH_SANG_THEU.md](docs/AI_TOI_GIAN_ANH_SANG_THEU.md) · [docs/HUONG_DAN_TRAIN_AI_LOCAL.md](docs/HUONG_DAN_TRAIN_AI_LOCAL.md) |
| **Phát hành `.EXE`, Auto-Update, License, Bàn giao & Support** | [docs/PHAT_HANH_VA_VAN_HANH_EXE.md](docs/PHAT_HANH_VA_VAN_HANH_EXE.md) · [docs/TOI_UU_GOI_WINDOWS.md](docs/TOI_UU_GOI_WINDOWS.md) |
| **Hướng dẫn chạy, build, debug & sử dụng** | [HUONG_DAN_RUN_BUILD_DEBUG.md](HUONG_DAN_RUN_BUILD_DEBUG.md) · [HUONG_DAN_WINDOWS.md](HUONG_DAN_WINDOWS.md) |
