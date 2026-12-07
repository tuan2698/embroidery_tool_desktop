# embroidery_tool_desktop (Mẫu Thêu)

Ứng dụng desktop chạy offline trên Windows x64 để phân tích ảnh, tối giản ảnh khó/chân dung, và đọc/chỉnh sửa/xuất đa định dạng file thêu (`.PES`, `.DST`+`.EDR`, `.JEF`, `.EXP`, `.VP3`, `.HUS`, `.XXX`, `.U01`, `.SVG`, `.mtheu`).

## Tài liệu Kế hoạch & Điều phối (Đọc trước khi làm việc)

- **[Lộ trình dự án tổng thể (Đã làm sạch)](KE_HOACH_WINFORMS.md)** — Phạm vi thương mại `.EXE`, trạng thái nghiệm thu và thứ tự Phase A → F.
- **[PLANNER.md](docs/PLANNER.md)** · **[WORKER.md](docs/WORKER.md)** · **[REVIEWER.md](REVIEWER.md)** — Quy chuẩn context, bản quyền và cổng nghiệm thu cho team & AI agents.
- **[Kết quả nghiệm thu thực tế trên Windows](CHECKLIST_PHASE_1.md)** — Ghi nhận 3 lỗi chất lượng mũi thêu (`QA-01`, `QA-02`, `QA-03`) và tiêu chí đạt lại.

## Tài liệu Kỹ thuật & Vận hành

- **[Cải thiện Engine sinh mũi & Hỗ trợ đa định dạng ảnh](docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md)**
- **[Tính năng KEY: Đọc, Chỉnh sửa & Xuất đa định dạng file thêu (và nghiên cứu `.EMB`)](docs/HO_TRO_DA_DINH_DANG_FILE_THEU.md)**
- **[Thiết kế giao diện & Đánh giá UI Engine (Avalonia + SkiaSharp)](THIET_KE_GIAO_DIEN_WINFORMS.md)** · **[Kiến trúc Clean Architecture](docs/KIEN_TRUC_CLEAN_WINFORMS.md)**
- **[Kiểm toán bản quyền & Chiến lược Train lại Model](docs/BAN_QUYEN_VA_DU_LIEU_TRAIN.md)** · **[AI Tối giản ảnh khó & Chân dung](docs/AI_TOI_GIAN_ANH_SANG_THEU.md)** · **[Hướng dẫn huấn luyện AI local](docs/HUONG_DAN_TRAIN_AI_LOCAL.md)**
- **[Phát hành `.EXE`, Auto-Update Velopack, License Ed25519, Bàn giao & Support](docs/PHAT_HANH_VA_VAN_HANH_EXE.md)** · **[Đóng gói & Hiệu năng Windows](docs/TOI_UU_GOI_WINDOWS.md)**
- **[Chọn mũi, độ dày & thông số theo vải (V2)](HUONG_DAN_VAI_VA_MUI.md)** · **[Hướng dẫn run, build và debug](HUONG_DAN_RUN_BUILD_DEBUG.md)** · **[Hướng dẫn sử dụng trên Windows](HUONG_DAN_WINDOWS.md)**
