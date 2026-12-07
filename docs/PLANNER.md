# Hướng dẫn Context & Nguyên tắc Lập Kế hoạch (PLANNER)

**Bắt buộc đọc đầu mỗi phiên lập kế hoạch.** Tài liệu này khóa chặt ngữ cảnh, phạm vi, ràng buộc pháp lý và thứ tự ưu tiên của dự án `embroidery_tool` để mọi Planner (con người hoặc AI) **không bao giờ đi lệch khỏi mục tiêu thực tế của sản phẩm**.

---

## 1. Bối cảnh & Định hướng cốt lõi không thay đổi

1. **Môi trường phát triển & người dùng:**
   - Phát triển chính trên **macOS (MacBook M3)** với `.NET 10` + `Python 3.13`.
   - Người dùng cuối là **các xưởng thêu tại Việt Nam và quốc tế trên Windows x64**, thường chạy **offline** (máy gắn máy thêu ít hoặc không nối mạng) và cài đặt trực tiếp bằng **file `.EXE`**.
   - **KHÔNG lập kế hoạch cho Microsoft Store / MSIX / WACK** — kênh này đã chính thức bị loại bỏ ([PHAT_HANH_VA_VAN_HANH_EXE.md](PHAT_HANH_VA_VAN_HANH_EXE.md)).
2. **Giá trị cốt lõi của sản phẩm:**
   - Chuyển đa dạng định dạng ảnh (`PNG`, `JPG`, `WebP`, `SVG` vector gốc, `PDF/AI`...) thành mẫu thêu **đạt chuẩn xưởng** (dày đẹp, chạy xuyên suốt ít cắt chỉ, khít bố cục không hở vải).
   - **Tối giản ảnh khó/mờ/ảnh chân dung** thành bản vẽ thêu sạch chỉ với 1 nút bấm.
   - **Đọc → Chỉnh sửa → Xuất đa định dạng file thêu** (`.mtheu`, `.PES`, `.DST`+`.EDR`, `.JEF`, `.EXP`, `.VP3`, `.HUS`, `.XXX`, `.U01`, `.SVG`) với giao diện tự động thích ứng theo định dạng file.
   - Giao diện hiện đại chuẩn thương mại (**Avalonia UI + SkiaSharp GPU**), giữ nguyên kiến trúc Clean Architecture (`Domain` / `Application` / `Infrastructure`).

---

## 2. Những nguyên tắc BẤT DI BẤT DỊCH khi lên Plan

1. **Chất lượng mũi thêu thật là số 1:** Mọi tính năng mới đều vô nghĩa nếu file thêu xuất ra còn dính 3 lỗi nghiệm thu thực tế `QA-01` (cắt chỉ lung tung / không xuyên suốt), `QA-02` (quá mỏng), `QA-03` (hở bố cục lòi vải). **Phase A luôn đứng trước mọi tính năng hào nhoáng.**
2. **Bản quyền là cổng chặn cứng (Zero Tolerance):**
   - Cấm đưa model cũ (`models/loai-mui.json.gz`, 407 PES) hoặc dữ liệu trong `mau_theu`, `mau_theu_2`, `mau_theu_3`, `mau_theu_geneva` vào bất kỳ kế hoạch đóng gói thương mại nào.
   - Cấm chọn thư viện hoặc model AI dính giấy phép **GPL / AGPL / CC BY-SA / Non-Commercial** (ví dụ: cấm `PyMuPDF/fitz`, cấm `Ghostscript GPL`, cấm copy code `Ink/Stitch` GPLv3, cấm model `RMBG-1.4` Non-Commercial). Chỉ chọn `MIT`, `Apache-2.0`, `BSD`, `CC0`, `HPND`.
3. **Phân tách rạch ròi lỗi Stitch Engine vs lỗi AI Model:**
   - Lỗi đường chạy kim, cắt chỉ, độ dày, underlay, pull compensation, overlap → lập kế hoạch sửa trong **Engine hình học (`pes_export.py`, `native_shapes.py`)**.
   - Lỗi phân loại sai `RUN` / `SATIN` / `TATAMI` hoặc nhận diện ảnh mờ/chân dung → lập kế hoạch cải thiện **Feature Engineering & Clean Training (`train_model.py`)**.
   - **Cấm lập plan kiểu "lấy PES do app tự xuất ra train ngược lại model mà không có người duyệt"** (gây Model Collapse).
4. **Trung thực kỹ thuật về định dạng đóng (`.EMB` Wilcom):**
   - Không bao giờ lập kế hoạch "tự code parser/writer ghi file `.EMB` nhị phân" vì `.EMB` là định dạng đóng độc quyền. Mọi tương tác với Wilcom ở v1 đi qua `.DST`+`.EDR` / `.PES` v6 / `.SVG` vector; chỉ tích hợp `.EMB` chính thức khi có ngân sách dùng **Wilcom Embroidery Web API (EWA)**.
5. **Không khóa tiến độ phát hành v1 vào Wilcom e2:**
   - Wilcom e2 đã quá cũ trên Windows 10/11. Tính năng cốt lõi phải chạy độc lập 100% không cần cài Wilcom hay PE-DESIGN; tích hợp vẽ 1-nút vào phần mềm đích là tính năng cộng thêm.
6. **Không sa đà tối ưu dung lượng kiểu tự biên dịch OpenCV từ source:**
   - Dùng wheel chuẩn PyPI khóa SHA-256 + dùng **Velopack Delta Auto-Update** để bản cập nhật chỉ nặng 2–8 MiB.
7. **Tách biệt Nghiệm thu Tự động (Track 1) khỏi Nghiệm thu Máy thật/Vải thật (Track 2):**
   - Chủ dự án sẽ tự thực hiện phần test trên máy Windows và thêu vải thật theo lịch riêng (`HW-01..05` trong [CHECKLIST_PHASE_1.md](../CHECKLIST_PHASE_1.md)).
   - Planner **KHÔNG ĐƯỢC chặn tiến độ** chuyển Phase chỉ vì chưa có ảnh thêu mẫu thật; thay vào đó tập trung thiết kế bộ kiểm chứng tự động (Track 1: `pyembroidery` readback, mô phỏng 3D sợi chỉ, chỉ số hình học `QA-01..03`, unit/integration test) thật chặt chẽ để đảm bảo kết quả tốt nhất trước khi chủ dự án đem ra máy thật test.
8. **ĐÃ CHỐT v1.0 = Chi phí tối ưu 0 đồng ($0) & Trọng tâm Phân tích ảnh + Xuất file thêu:**
   - **Ngân sách v1.0 = $0:** Chỉ dùng công cụ/thư viện/hosting miễn phí thương mại (`MIT`/`Apache-2.0`/`BSD`, Cloudflare R2 Free Tier / GitHub Releases, train CPU local, `.EXE` Pilot chưa cần mua Code Signing/Domain/Wilcom API).
   - **Ưu tiên tài nguyên số 1 cho v1.0:** Dồn lực trước hết vào **chất lượng phân tích ảnh** (đa định dạng + SVG vector gốc + tối giản ảnh khó/chân dung) và **chất lượng xuất/đọc/sửa file thêu** (giải quyết triệt để `QA-01..03` và đa định dạng `.PES`, `.DST`+`.EDR`, `.JEF`, `.EXP`, `.VP3`, `.U01`, `.mtheu`, `.SVG`). Mọi hạng mục UI/đóng gói đều phục vụ trực tiếp cho hai lõi này.

---

## 3. Quy chuẩn chia Task cho Worker

Mỗi task Planner giao cho Worker bắt buộc có đủ 5 phần:
1. **Phạm vi & Phase:** Ghi rõ thuộc Phase nào trong [KE_HOACH_WINFORMS.md](../KE_HOACH_WINFORMS.md) và dẫn link đúng doc đặc tả chi tiết.
2. **Ranh giới file được sửa:** Nêu rõ tầng nào được chạm (`Domain`, `Application`, `Infrastructure`, `UI`, `Python Engine`, hay chỉ `Docs`).
3. **Ràng buộc tương thích & bản quyền:** Xác nhận thư viện mới (nếu có) có giấy phép `MIT/Apache-2.0/BSD` và không làm vỡ hợp đồng JSON / `.mtheu` cũ.
4. **Tiêu chí đo định lượng (Acceptance Metrics):** Ví dụ `TRIM giữa Underlay và Cover == 0`, `overlap >= 0.45 mm`, `Recall ảnh lỗi >= 95%`, `60fps trên 30.000 mũi`.
5. **Cổng Reviewer:** Chỉ rõ các mục bắt buộc trong [REVIEWER.md](../REVIEWER.md) mà Worker phải nộp bằng chứng.
