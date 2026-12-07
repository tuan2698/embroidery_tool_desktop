# Thiết kế tính năng AI: Nhận diện ảnh khó & Nút "Tối giản sang mẫu thêu" (Phần 7)

**Mục đích:** Giải quyết bài toán thực tế lớn nhất tại các xưởng thêu: khách hàng thường gửi **ảnh mờ, ảnh chụp điện thoại, ảnh có chuyển sắc (gradient/bóng đổ 3D), ảnh nhiều màu loang lổ, nét đứt/hở hoặc ảnh chân dung người/thú cưng**. Nếu đưa thẳng các ảnh này vào bộ phân tích thông thường, kết quả sẽ vỡ thành hàng trăm vùng vụn, hàng chục màu, hở nét và không thể thêu được.

Tài liệu này thiết kế trọn bộ giải pháp **2 thành phần chạy offline** (sạch 100% bản quyền thương mại):
1. **Model AI đánh giá khả năng thêu (Embroidery-Readiness Classifier)** — tự phát hiện & cảnh báo ảnh không đủ điều kiện thêu trực tiếp.
2. **Nút 1-Click "Tối giản sang mẫu thêu" (Simplify for Embroidery)** — tự động biến ảnh khó / ảnh chân dung thành bản vẽ mảng phẳng hoặc nét tối giản sắc nét, sẵn sàng sinh mũi thêu đẹp.

---

## 1. Thành phần 1 · Model AI đánh giá độ phức tạp & khả năng thêu (Quality Gate)

Ngay khi người dùng nạp bất kỳ ảnh nào (`.png`, `.jpg`, `.webp`, `.bmp`, `.tiff`...), hệ thống chạy bước chấm điểm nhanh (`< 150 ms` trên CPU) trước hoặc song song với bước phân tích vùng.

### 1.1. Các dấu hiệu nhận dạng ảnh "khó xuất file thêu" (Feature Vector cho Classifier)

| Nhóm dấu hiệu | Đặc trưng đo trực tiếp (OpenCV / NumPy) | Ý nghĩa thực tế |
|---|---|---|
| **Độ phân mảnh vùng & màu** | 1. `raw_color_entropy`: Entropy phân bố màu CIELAB (ảnh chụp/gradient có entropy rất cao).<br>2. `kmeans_residual_lab`: Sai số màu trung bình sau khi ép về 8 màu (càng lớn → ảnh càng nhiều chuyển sắc/shading).<br>3. `micro_region_ratio`: Tỷ lệ số thành phần liên thông có diện tích `< 0.5 mm²` trên tổng số vùng (ảnh nhiễu/texture có tỷ lệ này `> 45%`). | Nhận diện chính xác ảnh nhiều vùng vụn, nhiều màu loang lổ hoặc ảnh 3D mô phỏng thêu. |
| **Độ rõ đường nét & mép** | 4. `laplacian_sharpness`: Phương sai Laplacian chuẩn hóa (đo độ mờ/nhòe).<br>5. `edge_continuity`: Tỷ lệ đoạn cạnh Canny ngắn rời rạc vs đường bao kín dài.<br>6. `sub_mm_stroke_ratio`: Tỷ lệ nét mảnh có bề rộng `< 0.7 mm` ở khổ thêu mục tiêu (dễ bị đứt nét/hở file thêu). | Phát hiện ảnh mờ, nét vẽ không rõ ràng, nét quá mảnh không thể chạy chỉ 40wt. |
| **Nhận diện ảnh chụp / Ảnh chân dung** | 7. `skin_tone_gradient_score`: Mức độ chuyển sắc liên tục vùng da/nền tự nhiên.<br>8. `face_detected`: Phát hiện khuôn mặt bằng bộ phát hiện nhẹ sạch bản quyền (**YuNet ONNX** tích hợp sẵn trong OpenCV — MIT License, dung lượng chỉ `~230 KB`!).<br>9. `is_photographic`: Tỷ lệ gradient mượt trên diện tích lớn (ảnh thật vs đồ họa phẳng). | Nhận diện ngay **ảnh chân dung** hoặc **ảnh chụp thật** để gợi ý chuyển sang chế độ tối giản chân dung thay vì cố ép tách màu logo! |

### 1.2. Mô hình phân loại 3 trạng thái & Phản hồi trên UI

Dùng **LightGBM / Random Forest gọn (`< 100 KiB` JSON)** train trên 3 nhóm ảnh (Ảnh logo phẳng/vector · Ảnh nhiễu/gradient/mờ · Ảnh chụp/chân dung):

| Trạng thái đầu ra | Hiển thị trên giao diện người dùng | Hành động gợi ý |
|---|---|---|
| **`READY_FLAT`** *(Sẵn sàng thêu)* | Badge xanh: *"Ảnh rõ nét, sẵn sàng phân tích thêu."* | Phân tích trực tiếp vào kế hoạch vùng. |
| **`NEEDS_CLEANUP`** *(Nhiều màu/mờ/nhiễu/hở nét)* | Badge vàng + liệt kê lý do cụ thể (VD: *"Phát hiện nhiều màu chuyển sắc và 180+ mảnh vụn nhỏ"*). Nút **"Tối giản sang mẫu thêu"** phát sáng gợi ý. | 1 click sang **Chế độ Tối giản Mảng phẳng (Flat Logo Simplifier)**. |
| **`PORTRAIT_OR_PHOTO`** *(Ảnh chụp / Chân dung)* | Badge cam: *"Phát hiện ảnh chân dung/ảnh chụp — không thể thêu trực tiếp dạng logo phẳng."* | 1 click sang **Chế độ Chuyển Chân dung sang Mẫu thêu** (chọn 2 phong cách: *Nét tối giản* hoặc *Mảng màu phẳng 4–6 màu*). |

---

## 2. Thành phần 2 · Tính năng 1-Click "Tối giản sang mẫu thêu" (Simplify for Embroidery)

Khi người dùng bấm nút **"Tối giản sang mẫu thêu"**, app mở hộp thoại xem trước **Trước / Sau (Split Comparison)** với các thanh trượt đơn giản (Số màu chỉ `2–10`, Độ mịn chi tiết, Tách nền tự động) và xử lý theo **2 pipeline riêng biệt**:

### Pipeline 1 · Tối giản Ảnh minh họa / Logo bị mờ, nhiễu, gradient, hở nét (`Flat Simplifier`)

1. **Bước 1 — Tách nền sạch (nếu ảnh có nền phức tạp):**
   - Dùng model ONNX chạy CPU offline có **giấy phép thương mại 100% an toàn**:
     - **Ưu tiên 1:** **`BiRefNet-lite` / `BiRefNet`** (Giấy phép **MIT** — sắc nét cực cao ở viền tóc, vật thể phức tạp).
     - **Ưu tiên 2 (siêu nhẹ):** **`U²-Netp`** (Giấy phép **Apache-2.0**, file ONNX chỉ **~4.7 MB**, chạy ~0.2–0.5 giây trên CPU máy xưởng không cần GPU!).
   - **TUYỆT ĐỐI KHÔNG DÙNG `RMBG-1.4` của BRIA AI** vì giấy phép **Non-Commercial** (cấm dùng thương mại trừ khi mua hợp đồng riêng).
2. **Bước 2 — Làm phẳng chuyển sắc & xóa nhiễu giữ cạnh sắc:**
   - Áp dụng **Mean-Shift Filtering** (`cv2.pyrMeanShiftFiltering`) hoặc **Edge-Preserving Bilateral Pyramid** + **SLIC Superpixel Merging** (gộp các siêu điểm ảnh lân cận có khoảng cách CIELAB `< ΔE`).
   - Xóa sạch nhiễu nén JPEG, bóng đổ mềm và texture vải/giấy, biến chuyển sắc thành các mảng màu đồng nhất sắc nét.
3. **Bước 3 — Lượng tử hóa theo số màu chỉ thêu (Thread-Budget Quantization):**
   - Ép màu trong không gian CIELAB về đúng ngân sách màu người dùng chọn (mặc định `4–8 màu`), ưu tiên giữ các màu nổi bật nhỏ (mắt, điểm nhấn) bằng trọng số độ tương phản.
4. **Bước 4 — Đóng kín khe hở & Tái dựng đường bao vector mượt (`VTracer`):**
   - Áp dụng đóng hình thái nhẹ (Morphological Closing có bảo vệ lỗ thật) để nối các nét bị đứt/hở và xóa mọi đốm vụn dưới `0.6 mm²`.
   - Chạy **`VTracer`** (Rust / Python binding `vtracer`, giấy phép **MIT** — siêu nhanh, chuyên chuyển ảnh màu phẳng thành SVG phân tầng sắc nét `hierarchical stacked`) để tạo bản vẽ vector sạch **không răng cưa**.
   - Trả thẳng SVG tối giản này vào bộ phân tích vùng & sinh mũi của app!

### Pipeline 2 · Chuyển Ảnh Chân dung / Ảnh chụp thật sang Mẫu thêu (`Portrait-to-Embroidery`)

Ảnh chân dung thật không thể thêu bằng cách tách màu thông thường vì da mặt và tóc có hàng nghìn sắc thái. Cung cấp **2 phong cách thêu chân dung cực kỳ ăn khách tại các xưởng thêu áo/quà tặng**:

#### Phong cách 2A · Chân dung Nét tối giản (`Minimalist Line-Art / One-Line Embroidery`) — *100% Offline, rất nhẹ*
- **Ứng dụng thực tế:** Rất phổ biến cho áo hoodie, áo cặp, quà tặng kỷ niệm (chỉ dùng 1–2 màu chỉ: nét đen/nâu chạy Triple Run hoặc Satin mảnh, tùy chọn thêm 2–3 mảng màu khối tối giản cho áo/tóc).
- **Thuật toán Offline:**
  1. Tách nền bằng **U²-Netp (Apache-2.0)** / **BiRefNet (MIT)**.
  2. Định vị vùng khuôn mặt (YuNet MIT) để **ưu tiên giữ nét mắt, lông mày, sống mũi, môi và đường viền tóc**, giảm bớt nét nhiễu trên má/trán/nếp áo vụn.
  3. Trích xuất đường nét nghệ thuật bằng **XDoG (Extended Difference of Gaussians)** hoặc model trích xuất nét mảnh nhẹ sạch bản quyền (**Informative Drawings / Anime2Sketch** — *lưu ý kiểm tra lại license từng checkpoint trước khi tích hợp, chỉ dùng MIT/Apache-2.0*).
  4. Làm mảnh đường tâm (`skeletonization`) → lọc bỏ nhánh vụn `< 2.5 mm` → nối liền các đường cong mượt (Bezier/Chaikin) → chuyển thành đối tượng **Triple Run (Bean Stitch)** hoặc **Satin mảnh `1.4–2.0 mm`**.

#### Phong cách 2B · Chân dung Mảng màu Poster / Pop-Art (`Flat Posterized Portrait`, 4–7 màu) — *100% Offline*
- **Ứng dụng thực tế:** Thêu patch, chân dung thú cưng (chó/mèo), chân dung gia đình dạng mảng khối hiện đại.
- **Thuật toán Offline:**
  1. Tách nền (**BiRefNet MIT / U²-Netp Apache-2.0**).
  2. Phân vùng tông sáng/tối thông minh (Luminance-guided Mean-Shift + Bilateral Cartoonization): tách khuôn mặt thành đúng **2–3 sắc độ da** (sáng, trung gian, bóng), **1–2 sắc độ tóc**, và **1–2 màu áo**, loại bỏ hoàn toàn các mảng vụn `< 4 mm²`.
  3. Khóa kín mắt/môi bằng nét mảnh tương phản + chạy **VTracer (MIT)** xuất mảng phẳng chồng lớp khít (tự động cộng `Overlap 0.50 mm` để không bao giờ hở vải khi thêu!).

#### Phương án mở rộng tương lai (Tùy chọn v2 — AI Generative Cartoonize)
- Nếu sau này khách hàng muốn chuyển ảnh chụp thành tranh chibi/hoạt hình vẽ lại hoàn toàn (thay vì giữ đúng tỷ lệ ảnh gốc):
  - **Không nhúng Stable Diffusion/Flux vào bộ cài `.exe`** (nặng 4–12 GB, cần GPU NVIDIA RTX, máy xưởng VN đa phần chỉ có CPU + RAM 8–16 GB).
  - Nếu làm, cung cấp dưới dạng **tiện ích Cloud tùy chọn (Opt-in trả phí theo lượt)** có cảnh báo rõ quyền riêng tư trước khi gửi ảnh; toàn bộ tính năng tối giản cốt lõi (Pipeline 1 & Pipeline 2A/2B) vẫn chạy **100% offline trên CPU**.

---

## 3. Chiến lược Train Model Nhận diện Ảnh khó (Quality Gate)

1. **Xây dựng bộ dữ liệu train sạch (~600–1.000 ảnh 3 lớp):**
   - **Lớp `READY_FLAT` (~300 ảnh):** Logo vector/SVG sạch (Noto Apache-2.0, Fluent MIT, CC0, mẫu xưởng tự vẽ).
   - **Lớp `NEEDS_CLEANUP` (~300 ảnh):** Tạo tự động từ lớp `READY_FLAT` bằng cách **giả lập lỗi thực tế của khách gửi Zalo** (nén JPEG quality 30–60, thêm Gaussian blur/noise, thêm gradient nền, giảm độ phân giải rồi phóng to mờ, thêm nhiễu texture vải) + ảnh scan/chụp màn hình sạch bản quyền.
   - **Lớp `PORTRAIT_OR_PHOTO` (~300 ảnh):** Tập ảnh chân dung/thú cưng/ảnh chụp thật có giấy phép công khai sạch thương mại (ví dụ **CC0 / Unsplash-compatible / tự chụp nội bộ** — ghi rõ nguồn trong `manifest.json`).
2. **Đánh giá & Ngưỡng đạt:**
   - **Recall cho 2 lớp lỗi (`NEEDS_CLEANUP` + `PORTRAIT_OR_PHOTO`) ≥ 95%** (ưu tiên bắt đúng ảnh khó để gợi ý người dùng bấm Tối giản, thà gợi ý thừa một chút còn hơn để người dùng xuất ra file thêu hỏng!).
   - Thời gian suy luận trên CPU Windows không GPU: **`≤ 150 ms / ảnh`**.

## 4. Bảng kiểm tra bản quyền thư viện & model cho Phần 7

| Thành phần | Công nghệ / Model chọn | Giấy phép | An toàn thương mại đóng nguồn? | Dung lượng dự kiến |
|---|---|---|---|---:|
| Phát hiện khuôn mặt | OpenCV **YuNet** (`face_detection_yunet`) | **MIT** | **CÓ (100%)** | ~0.23 MiB |
| Tách nền nhẹ (CPU) | **U²-Netp** (ONNX INT8/FP16) | **Apache-2.0** | **CÓ (100%)** | ~4.7 MiB |
| Tách nền chất lượng cao | **BiRefNet-lite** (ONNX, tải tùy chọn) | **MIT** | **CÓ (100%)** | ~40–90 MiB |
| Runtime suy luận ONNX | `onnxruntime` (CPU) | **MIT** | **CÓ (100%)** | ~20–25 MiB |
| Vectorization ảnh phẳng | **VTracer** (`vtracer`) | **MIT** | **CÓ (100%)** | ~2–4 MiB |
| Tách nền ~~RMBG-1.4~~ | *(CẤM DÙNG)* | Non-Commercial | **KHÔNG** | — |
