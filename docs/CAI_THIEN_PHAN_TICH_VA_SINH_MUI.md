# Tài liệu kỹ thuật: Cải thiện bộ phân tích ảnh, hỗ trợ đa định dạng ảnh & sửa lỗi sinh mũi thêu

**Mục đích:** Tài liệu đặc tả chi tiết toàn bộ các lỗi và điểm yếu kỹ thuật hiện tại của bộ phân tích ảnh (`stitch_engine.py`, `mau_theu.py`) và bộ sinh mũi thêu (`native_shapes.py`, `pes_export.py`), kèm nguyên nhân gốc, phương án sửa chuẩn ngành, tài liệu tham khảo gốc và tiêu chí kiểm chứng — để Worker triển khai chính xác mà không đoán mò.

---

## Phần A · Sửa triệt để 3 lỗi nghiệm thu thực tế trên Windows (`QA-01`, `QA-02`, `QA-03`)

Ba lỗi dưới đây được ghi nhận trực tiếp từ kết quả test thực tế của chủ dự án trên Windows ([CHECKLIST_PHASE_1.md](../CHECKLIST_PHASE_1.md)).

### 1. Lỗi `QA-01`: Mũi lót (Underlay) & phần thêu chính (Cover) cắt chỉ lung tung, không thêu xuyên suốt

#### Nguyên nhân gốc trong mã nguồn hiện tại (`pes_export.py`)
1. **Chia vụn block và nhảy cắt chỉ khi gặp hình lõm/lỗ:** `_group_monotone_blocks` tách các hàng quét thành nhiều block độc lập; `_chain_blocks_inside_polygon` chỉ nối khi đoạn thẳng nối trực tiếp nằm trong đa giác (`_segment_inside_loops`) và khoảng cách ngắn (`max_travel_mm=6` cho underlay). Khi có lỗ hoặc hình chữ U/chữ C, đoạn nối thẳng bị cắt bởi lỗ → rơi sang tạo đường mới → `build_pes_pattern` chèn lệnh `TRIM + JUMP` khi `jump_mm > 1.8 mm` (`TRIM_THRESHOLD_MM`).
2. **Không ép tiến trình xuyên suốt mặc định:** `progression` đang mặc định là `"auto"` nên các block con có thể bị đảo chiều, nhảy ngược qua lại giữa phần trên và phần dưới của mảng.
3. **Đứt gãy giữa Underlay và Cover:** Đường nối giữa cuối Underlay và đầu Cover chỉ nối khi đoạn thẳng nối trực tiếp không chạm lỗ; nếu chạm lỗ → chèn `TRIM` ngay giữa lớp lót và lớp phủ của **cùng một vùng**!

#### Giải pháp kỹ thuật chuẩn ngành (Auto-Route / Edge-Travel Fill)
Tham khảo trực tiếp thuật toán **Auto-Fill** của **Ink/Stitch** (graph-based Eulerian/shortest-path travel dọc theo biên trong vùng chưa phủ) và **Closest Join / Travel Run** của **Wilcom**:
1. **Ép hướng thêu xuyên suốt theo 1 trục chính cho mỗi vùng phủ:**
   - Mặc định mỗi mảng Tatami/Satin chạy xuyên suốt theo **1 chiều nhất quán** (từ **trên xuống dưới** hoặc từ **trái sang phải** theo trục vuông góc với hướng sợi phủ `angle_deg`), không nhảy cóc ngược xuôi.
2. **Thuật toán Edge-Travel ẩn (Hidden Running-Edge Travel) đi vòng qua lỗ:**
   - Dựng đồ thị biên (inset polygon graph cách mép ngoài và mép lỗ `0.5–0.7 mm`).
   - Khi một nhánh phủ kết thúc ở mép trái của lỗ và cần chuyển sang nhánh đối diện hoặc nhánh tiếp theo **trong cùng một vùng liên thông**, dùng thuật toán tìm đường ngắn nhất (Dijkstra/A*) chạy dọc theo **đồ thị biên lùi mép nằm trong phần chưa phủ** bằng mũi chạy ngắn `2.0–2.5 mm`.
   - Đường chạy này sẽ bị lớp phủ Tatami thêu đè kín ngay sau đó → **0 lệnh cắt chỉ (TRIM)** bên trong một mảng liên thông!
3. **Liên thông hoàn toàn chuỗi `Edge Run Underlay → Lattice Underlay → Cover`:**
   - Bắt đầu từ điểm vào (Entry Point gần điểm kết thúc vùng trước nhất) → chạy **Edge Run** 1 vòng lùi mép `0.6 mm` → chuyển thẳng không nhấc kim sang **Tatami Underlay** (vuông góc `90°` hoặc chéo `45°`) kết thúc đúng phía đầu của chiều thêu Cover → chạy thẳng **Cover** xuyên suốt đến điểm thoát (Exit Point).
   - **Cam kết kỹ thuật:** `0` lệnh `TRIM` giữa Underlay và Cover của cùng một vùng liên thông.
4. **Tối ưu thứ tự giữa các vùng cùng màu theo Entry/Exit Point (thay vì tâm hình):**
   - Thay `_order_nearest` theo `_shape_center` trong `native_shapes.py` bằng bài toán đường đi ngắn nhất giữa **điểm thoát thực tế** của vùng $i$ và **điểm vào khả dĩ** của vùng $j$. Nếu 2 vùng cùng màu có cầu nối đi ngầm dưới một mảng/viền khác sẽ thêu đè sau (≤ 4 mm), ưu tiên chạy mũi nối ẩn thay vì cắt chỉ.

#### Tài liệu dẫn chứng
- [Ink/Stitch — Auto-Fill & Travel Routing Architecture](https://inkstitch.org/docs/stitches/fill-stitch/) (mã nguồn mở `inkstitch/lib/stitches/auto_fill.py` — giấy phép GPLv3, đọc hiểu thuật toán đồ thị để tự cài đặt độc lập bằng thuật toán chuẩn sách giáo khoa, **không copy mã GPLv3** vào sản phẩm đóng nguồn).
- [Wilcom — Travel Runs & Closest Join](https://docs.wilcom.com/embroiderystudio/26/en/OnlineHelp/Quality/connectors/Closest_join_limitations.htm).

---

### 2. Lỗi `QA-02`: File thêu gốc quá mỏng, chưa đủ dày

#### Nguyên nhân gốc
1. `DEFAULT_ROW_STEP_MM = 0.38 mm`, trong khi preset vải cũ (`HUONG_DAN_VAI_VA_MUI.md`) đẩy lên `0.40–0.50 mm` (rất thưa).
2. Ngưỡng bật Tatami underlay trong `_tatami_underlay_paths` quá cao (`area < 65 mm²` hoặc cạnh nhỏ nhất `< 5 mm` là **tắt hoàn toàn underlay**!). Nhiều chi tiết trung bình `25–64 mm²` bị thêu trần không lót nên rất mỏng.
3. Khi có lót Tatami thì khoảng hàng lót quá thưa (`UNDERLAY_ROW_MM = 2.8 mm`) và **thiếu hoàn toàn Edge Run underlay**.
4. Mũi phủ Satin mặc định `0.38–0.40 mm` nhưng chỉ có 1 đường Center Run mỏng, chưa đủ tạo độ nổi 3D cho cột rộng `≥ 3 mm`.

#### Giải pháp kỹ thuật
1. **Điều chỉnh mật độ mặc định dày dặn hơn (theo bảng V2 trong [HUONG_DAN_VAI_VA_MUI.md](../HUONG_DAN_VAI_VA_MUI.md)):**
   - Tatami mặc định: **0.35 mm** (Cotton), **0.36–0.38 mm** (Polo/Jersey/Denim/Fleece/Terry) — thay vì `0.40–0.50 mm`.
   - Satin mặc định: **0.36–0.38 mm** (điều chỉnh động nhẹ theo độ rộng cột: cột càng hẹp càng thoáng hơn một chút để không đóng cục, cột `2.5–6.5 mm` giữ `0.36–0.38 mm`).
2. **Nâng cấp hệ thống Underlay 2 lớp (Double Underlay):**
   - Hạ ngưỡng kích hoạt Tatami underlay từ `65 mm²` xuống **`25 mm²`** (và bề rộng tối thiểu `3.5 mm`).
   - **Lớp lót 1 — Edge Run (Contour Underlay):** chạy dọc mép trong lùi `0.55–0.70 mm`, độ dài mũi `2.2–2.5 mm`. Áp dụng cho mọi vùng Tatami `≥ 25 mm²` và mọi cột Satin rộng `≥ 2.8 mm`.
   - **Lớp lót 2 — Tatami/Zig-Zag Underlay:**
     - Với Tatami: lót lưới vuông góc `90°` (hoặc chéo `45°` trên vải thun) với `row_step = 1.8–2.2 mm` (siết từ `2.8 mm` cũ), `stitch_len = 3.2 mm`.
     - Với Satin: cột `< 2.8 mm` dùng `Center Run`; cột `2.8–4.5 mm` dùng `Edge Run`; cột `> 4.5 mm` hoặc trên vải Fleece/Terry dùng `Edge Run + Zig-Zag`.
3. **Cung cấp thanh trượt / chế độ nhanh "Độ dày tổng thể" (Density Preset) trên UI:**
   - *Tiêu chuẩn xưởng (Dày đẹp — mặc định)* · *Dày đậm (+10%)* · *Thoáng nhẹ (-10%, cho vải mỏng/chỉ dày 30wt)*.

#### Tài liệu dẫn chứng
- [Madeira USA — Stitch Density Guide](https://www.madeirausa.com/resources/stitch-density-guide/)
- [Wilcom — Underlay & Pull Compensation](https://docs.wilcom.com/embroiderystudio/e4/en/MainHelp/Quality/underlays/Underlay_Pull_Compensation.htm)
- [Wilcom — Tatami Stitch Density](https://docs.wilcom.com/embroiderystudio/27/en/OnlineHelp/Digitizing/stitches/stitches-14.htm)

---

### 3. Lỗi `QA-03`: Các bố cục chưa liền kề khít nhau, bị hở lòi vải

#### Nguyên nhân gốc
1. **Pull Compensation mặc định = `0 mm`:** Khi kim kéo sợi chỉ qua lại, vải tự nhiên bị rút vào trong dọc theo hướng mũi thêu (`0.20–0.45 mm` mỗi cạnh). Không bù co nghĩa là 2 mảng chạm nhau đúng `0.00 mm` trên ảnh chắc chắn sẽ tạo ra **khe hở `0.40–0.90 mm`** trên vải thật!
2. **Chồng mép tiếp giáp (Seam Overlap) còn yếu và thiếu đồng bộ:**
   - `overlap_pes_fills` mới mở khoảng `~0.38 mm` trên mặt nạ pixel, nhưng sau đó `trace_loop` (`approxPolyDP`) lại xén góc bo vào trong, và nếu hai mảng kề nhau có hướng mũi khác nhau thì phía cạnh song song hướng mũi bị kéo co mạnh hơn mức `0.38 mm`.
3. **Thiếu quản lý "Lớp đè thông minh" (Smart Under-layer Extension):**
   - Trong số hóa chuyên nghiệp, khi một mảng nhỏ (ví dụ mắt, chữ, đốm màu, hoặc viền Satin) nằm đè lên hoặc giáp mí một mảng nền lớn thêu trước, mảng nền nên được giữ liền bên dưới (nếu mảng trên nhỏ `≤ 35–50 mm²`) hoặc **phình mép `0.50–0.65 mm` chui sâu vào dưới vùng thêu sau**.

#### Giải pháp kỹ thuật
1. **Kích hoạt Pull Compensation mặc định theo từng `FabricPreset`:**
   - Cotton: **`0.25 mm`** · Polo/Piqué: **`0.35 mm`** · Jersey/Thun: **`0.40 mm`** · Denim: **`0.20 mm`** · Fleece: **`0.40 mm`** · Terry: **`0.45 mm`**.
   - Áp dụng **bù co đúng phương vật lý (Directional Pull Comp)**: mở rộng dọc theo phương mũi thêu (nơi bị kéo vào), và giữ biên theo phương vuông góc (hoặc bù đẩy `-0.10 mm` nếu cần chống phình đầu cột).
2. **Tăng Seam Overlap hình học trực tiếp trên đa giác vector (Polygon Clipping/Buffering):**
   - Thay vì chỉ dilate trên mặt nạ pixel thô rồi `approxPolyDP`, dùng phép toán hình học đa giác chính xác (`shapely` / `pyclipper`) để xác định đúng đoạn cạnh tiếp giáp giữa mảng $A$ (thêu trước) và mảng $B$ (thêu sau) → đẩy riêng phần cạnh tiếp giáp của $A$ chui sâu vào dưới $B$ một khoảng **`0.45–0.65 mm`** (tùy vải), nhưng **tuyệt đối không đẩy tràn ra nền trống ngoài artwork hoặc vào lỗ hở thật**.
3. **Bật Edge Run Underlay khóa mép:**
   - Đường Edge Run chạy trước lớp phủ giữ cố định biên vải với backing, giảm 50% hiện tượng rút mép gây lòi vải.
4. **Hạn chế chồng lớp quá dày (Smart Knockout vs Keep-Under):**
   - Nếu chi tiết đè lên có diện tích nhỏ (`< 30 mm²` hoặc là viền Satin mảnh): **không khoét lỗ** trên mảng nền (hoặc chỉ khoét thu hẹp lại `0.6 mm` để chừa gờ chồng lớn) → vừa không bao giờ hở vải, vừa giảm cắt chỉ mảng nền (`QA-01`).
   - Nếu mảng trên lớn (`≥ 30 mm²` Tatami): khoét lỗ mảng dưới để tránh cứng vải, nhưng giữ biên chồng **`0.55 mm`** tại đường tiếp giáp.

---

## Phần B · Cải thiện thuật toán sinh mũi nâng cao (Satin cong, Auto-Split, Đường bao mượt)

1. **Satin cột cong tự động xoay hướng (Curved Satin via Medial Axis / Rail-and-Rung):**
   - *Hiện trạng:* `_satin_region_blocks_mm` dùng 1 góc PCA cố định cho cả vùng Satin, khiến chữ cong/cánh hoa bị mũi dài xấu.
   - *Cải thiện:* Áp dụng thuật toán tách đôi đường biên (2 rails) dọc theo trục giữa (Medial Axis / Voronoi skeleton) kết hợp phân chia bước cung bờ ngoài + rút ngắn bờ trong (**Shortening**, tương tự kỹ thuật đã làm tốt ở `prepare_borders` trong [THIET_KE_VIEN_VA_VUNG_THEU.md](THIET_KE_VIEN_VA_VUNG_THEU.md)) cho **tất cả các vùng Satin cong**, không chỉ giới hạn ở mạng viền.
2. **Auto-Split so le (Staggered Satin Split):**
   - *Hiện trạng:* Mũi Satin dài `> 6.8 mm` bị cắt thành điểm chia thẳng hàng, tạo vết rãnh xấu.
   - *Cải thiện:* Khi nhịp Satin nằm trong khoảng `6.5–10.0 mm`, chèn điểm kim chia so le theo chu kỳ `(0.35, 0.65, 0.50)` dọc chiều dài mũi (chuẩn Wilcom Auto-Split); nếu vùng rộng `> 10.0 mm` liên tục thì chuyển hẳn sang Tatami.
3. **Làm mượt biên đường cong thay cho `approxPolyDP` thô:**
   - Áp dụng **Chaikin corner cutting** hoặc khớp đường cong bậc 3 (cubic spline / Bézier) rồi lấy mẫu theo sai số cung `≤ 0.08 mm` để đường bao vừa tròn trịa vừa không nở quá nhiều điểm.

---

## Phần C · Mở rộng bộ phân tích ảnh — Hỗ trợ ĐA ĐỊNH DẠNG ẢNH đầu vào (Phần 5)

Hiện tại [stitch_engine.py](stitch_engine.py#L49-L55) và [EmbroideryPlan.cs](../winforms/src/MauTheu.Domain/EmbroideryPlan.cs#L109-L111) **chỉ chấp nhận `.png` và `.svg`**. Thực tế tại xưởng thêu VN, khách hàng gửi ảnh qua Zalo/Facebook/Email chủ yếu là **`.jpg` / `.jpeg`**, **`.webp`**, đôi khi là **`.pdf`**, **`.ai`**, **`.eps`**, **`.bmp`**, **`.tiff`**, **`.avif`**, **`.heic`**.

### 1. Ma trận định dạng ảnh cần hỗ trợ & Pipeline tiền xử lý chuẩn

| Nhóm định dạng | Đuôi file | Thư viện giải mã sạch bản quyền | Vấn đề đặc thù cần xử lý trước khi phân vùng | Pipeline tiền xử lý bắt buộc |
|---|---|---|---|---|
| **Raster không mất mát** | `.png`, `.bmp`, `.tiff`, `.tif`, `.gif` (frame 0) | `Pillow` (HPND/MIT-CMU) + `OpenCV` (Apache-2.0) | Có thể là 16-bit, CMYK (TIFF từ in ấn), bảng màu indexed (GIF/PNG8), hoặc dính EXIF xoay ảnh. | 1. Đọc & áp dụng `ImageOps.exif_transpose` (chống xoay ngược).<br>2. Chuyển ICC Profile / CMYK → chuẩn `sRGB` 8-bit (`RGBA`).<br>3. Giữ nguyên kênh Alpha nếu có. |
| **Raster nén mất mát (Phổ biến nhất từ Zalo/Web)** | `.jpg`, `.jpeg`, `.webp`, `.avif`, `.heic` | `Pillow` + `pillow-heif` (Apache-2.0/LGPL — kiểm tra license build) hoặc `libwebp`/`libavif` | **Không có kênh Alpha** (trừ WebP); **nhiễu nén khối 8×8 & viền bóng ma (JPEG ringing/mosquito noise)** quanh chữ và viền sắc nét làm K-Means tách ra hàng trăm viền màu giả! | 1. Áp dụng EXIF transpose + chuẩn hóa `sRGB`.<br>2. **Khử nhiễu giữ cạnh (Edge-preserving Denoising):** chạy `cv2.bilateralFilter` (hoặc `cv2.fastNlMeansDenoisingColored` nhẹ + `pyrMeanShiftFiltering` ở bán kính nhỏ `sp=5, sr=12`) để xóa nhiễu khối JPEG mà không làm mờ góc chữ.<br>3. **Tách nền thông minh:** nếu không có alpha, tự kiểm tra viền ảnh (corner flood-fill với dung sai CIELAB) hoặc bật tùy chọn tách nền bằng model ONNX (**BiRefNet MIT / U²-Net Apache-2.0**, xem [AI_TOI_GIAN_ANH_SANG_THEU.md](AI_TOI_GIAN_ANH_SANG_THEU.md)). |
| **Vector thuần (Chất lượng cao nhất)** | `.svg`, `.pdf` (vector), `.eps`, `.ai` (PDF-compatible), `.dxf` | **SVG:** parser vector gốc (`svgelements` MIT + `shapely` BSD-3)<br>**PDF/AI:** `pypdfium2` (Apache-2.0/BSD — *tránh PyMuPDF vì AGPLv3!*) hoặc `pdfminer`/vector extractor sạch.<br>**DXF:** `ezdxf` (MIT). | **Hiện tại SVG đang bị rasterize thành pixel rồi trace ngược lại**, gây mất độ mượt và mất thông tin `stroke`/`fill`/layer! Với `.ai` / `.pdf` có thể chứa cả ảnh raster nhúng lẫn vector + font chữ chưa outline. | 1. **Nhánh Vector-First cho SVG:** Đọc trực tiếp path, `fill`, `stroke`, `stroke-width` và thứ tự z-order; thực hiện phép trừ hình bị che (`shapely.difference`) ở tọa độ mm chính xác mà **không rasterize** (chỉ fallback sang `resvg-py` nếu SVG chứa bộ lọc phức tạp `feGaussianBlur`, mask, pattern, hoặc gradient ảnh).<br>2. **Với PDF / AI:** Kiểm tra xem có stream vector sạch không; nếu là PDF-compatible AI thì trích xuất vector hoặc render ở độ phân giải thích ứng (tối thiểu 12–16 px/mm theo khổ thêu mục tiêu) rồi đưa vào bộ phân tích. |

> [!WARNING]
> **Lưu ý quan trọng về bản quyền thư viện đọc PDF/EPS:**
> - **KHÔNG dùng `PyMuPDF` (`fitz`) hoặc `Ghostscript` GPL** trong sản phẩm thương mại đóng nguồn vì giấy phép **AGPLv3** yêu cầu mở toàn bộ mã nguồn app (trừ khi mua commercial license của Artifex).
> - Dùng **`pypdfium2`** (Apache-2.0 / BSD-3, của Google Chrome PDFium) để render/trích xuất PDF/AI thương mại an toàn 100%, và **`svgelements`** (MIT) + **`shapely`** (BSD-3) cho xử lý vector SVG trực tiếp.

### 2. Nâng cấp tương tác người dùng khi nạp ảnh
1. **Nhận diện & cảnh báo tự động ngay khi mở ảnh:**
   - Nếu ảnh đầu vào có độ phân giải quá thấp (`< 4 px/mm` tại khổ thêu chọn, ví dụ ảnh 200×200 px nhưng muốn thêu rộng 120 mm) → hiện cảnh báo mờ và gợi ý chạy tính năng **Tối giản/Làm nét sang mẫu thêu** ([AI_TOI_GIAN_ANH_SANG_THEU.md](AI_TOI_GIAN_ANH_SANG_THEU.md)).
   - Nếu ảnh là JPG/WebP có nền trắng hoặc nền màu kín nằm bên trong khung/chữ (như lỗ chữ O, A, hoặc nền trong vòng tròn logo) → cung cấp công cụ **Click bỏ vùng nền / Ẩn vùng** (Magic Wand / Remove Region) trực tiếp trên canvas preview.
2. **Điều khiển số màu chủ động ngay trên UI:**
   - Hiển thị thanh chọn số màu chỉ mục tiêu (ví dụ `Tự động` hoặc `2..15 màu`) + nút **Gộp 2 màu chỉ gần nhau** ngay trên bảng màu để thợ thêu gom màu thủ công nhanh trong 1 click khi ảnh JPG bị loang sắc độ.

---

## Phần D · Bộ kiểm thử tự động bắt buộc (chống tái phát QA-01..03)

Bất kỳ PR nào sửa `pes_export.py`, `native_shapes.py` hoặc `stitch_engine.py` phải bổ sung và pass các bài test định lượng sau (tự đọc lại file xuất qua `pyembroidery`):
1. **Test `QA-01` (Liên thông & Xuyên suốt):**
   - Trên mẫu mảng rộng có lỗ (`vi_du.svg` và hình chữ O/chữ C): `trim_count_between_underlay_and_cover == 0`, tổng số `TRIM` nội bộ trong 1 vùng liên thông `== 0` (hoặc giảm đúng ngưỡng quy định), tọa độ hàng phủ tiến đơn điệu theo 1 chiều trục chính.
2. **Test `QA-02` (Độ dày & Underlay):**
   - Kiểm tra mọi mảng Tatami `≥ 25 mm²` đều có cả **Edge Run** lẫn **Tatami Underlay** với mật độ hàng `≤ 2.2 mm`; khoảng cách hàng phủ thực đo từ đường kim khớp bảng preset V2 (`0.35–0.38 mm` ± `0.02 mm`).
3. **Test `QA-03` (Khít bố cục & Pull Comp):**
   - Trên mẫu 2 hình chữ nhật màu khác nhau ghép sát cạnh (`gap = 0 mm` trên ảnh gốc): đo thực tế độ chồng hình học giữa vùng đường kim màu A và vùng đường kim màu B phải đạt **`≥ 0.40 mm`** (không bao giờ âm/hở khe), đồng thời không tràn quá mức ra nền ngoài artwork.
4. **Test đa định dạng ảnh:**
   - Cùng một logo xuất ra `.png`, `.jpg` (quality 75), `.webp`, `.bmp`, `.svg` → phải cho ra số màu tương đương (±1), không vỡ thành > 50 mảnh nhiễu JPEG, đúng hướng EXIF và đúng khổ mm.
