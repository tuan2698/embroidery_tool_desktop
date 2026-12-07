# Kiểm toán bản quyền dữ liệu, Chiến lược Train lại Model & Tự tạo dữ liệu (Phần 2 & Phần 8)

**Ưu tiên số 1 trước khi thương mại hóa · Cập nhật 07/12/2026.** Tài liệu này kiểm kê chính xác toàn bộ dữ liệu đã dùng để train model hiện tại (`models/loai-mui.json.gz`), chỉ rõ các nhóm vướng bản quyền cần cách ly/gỡ bỏ, phân tích lỗi "học vòng lặp" (Circular Labeling) của model cũ, và thiết lập kế hoạch train lại model v1 sạch 100% bản quyền kết hợp kết quả nghiệm thu thực tế Phần 1.

---

## Phần 1 · Kiểm toán bản quyền & Hồ sơ các mẫu đã train (Quarantine Registry)

### 1.1. Model hiện tại trong Git đã học từ những gì?
Model mặc định đang lưu tại `models/loai-mui.json.gz` (SHA-256: `a50a12c98e565653feb3c720d80e481227a9bd3041dfa05d8599328709660c3f`, báo cáo [models/bao-cao-train.txt](../models/bao-cao-train.txt)) là **model thử nghiệm nội bộ (EXPERIMENTAL ONLY — CẤM PHÁT HÀNH THƯƠNG MẠI)** vì đã học từ **407 file PES (3.625 vùng)** gồm 4 thư mục sau:

| Thư mục trong repo | Số lượng PES / EMB | Tình trạng bản quyền sau kiểm kê | Quyết định cho Model Thương mại v1 |
|---|---:|---|---|
| **`mau_theu_geneva`** | 84 PES / 54 EMB | Phát hành theo **CC BY-SA 4.0** (Emoji Embroidery Project, ĐH Geneva). Dù cho phép thương mại, điều khoản **ShareAlike (SA)** có rủi ro pháp lý cao: tác phẩm phái sinh/model đóng nguồn có thể bị tranh chấp đòi phát hành lại theo CC BY-SA 4.0. *(Lưu ý: riêng phần artwork gốc Noto = Apache-2.0, Fluent = MIT, Twemoji = CC-BY-4.0 thì thoáng hơn nhưng file PES số hóa lại mang CC BY-SA 4.0).* | **LOẠI BỎ HOÀN TOÀN** khỏi tập train model thương mại đóng nguồn. Chỉ giữ lại làm tập benchmark đối chiếu nội bộ (không đóng gói vào bộ cài bán). |
| **`mau_theu_2`** | 25 PES / 51 EMB | **VƯỚNG BẢN QUYỀN THƯƠNG HIỆU RÕ RÀNG:** Chứa các nhân vật/nhãn hiệu được bảo hộ bản quyền toàn cầu như `doreamon_bodysuit.PES`, `doreamon.EMB`, `pikachu.jpg`, `gengar.jpg`, `coca.EMB`, `pepsi.EMB`, `con meo kity` (Hello Kitty), `unicorn.EMB`... | **CÁCH LY NGAY (QUARANTINE) & GỠ BỎ 100%** khỏi dữ liệu train và khỏi repo phát hành. |
| **`mau_theu`** | 94 PES | Mẫu xưởng hỗn hợp, trong đó có mẫu nhân vật bản quyền như `kirby waddle.PES` và các mã `cute*`, `logo192`, `S*`, `P*`, `M*` **chưa có hồ sơ chứng minh quyền sở hữu trí tuệ / hợp đồng cho phép train AI thương mại**. | **CÁCH LY (QUARANTINE)** toàn bộ các file chưa có chữ ký xác nhận quyền sở hữu; chỉ đưa lại vào corpus thương mại từng file có giấy xác nhận do chính xưởng tự sáng tác 100% và không chứa thương hiệu bên thứ ba. |
| **`mau_theu_3`** | 204 PES duy nhất (326 file gốc) | Gồm 4 nhóm (`bé trai và bé gái`, `con vật`, `trái cây`, `khác`) — chưa có hồ sơ nguồn gốc thiết kế gốc (có thể chứa mẫu mua/tải mạng hoặc thiết kế khách đặt). | **CÁCH LY (QUARANTINE)** — chỉ được phép dùng đánh giá nội bộ; **KHÔNG** dùng train bản thương mại nếu không xác minh được quyền sở hữu hợp pháp từng mẫu. |

### 1.2. Quy trình Ghi nhớ & Gỡ bỏ dữ liệu vướng bản quyền (Clean-Room Protocol)
Vì một model Random Forest đã fit xong **không thể "tẩy não" (unlearn)** từng mẫu lẻ ra khỏi các nhánh cây đã học, cách duy nhất đảm bảo sạch 100% pháp lý là:
1. **Khóa sổ & Ghi nhớ dấu vết model cũ (Legacy Audit Record):**
   - Lưu danh sách SHA-256 toàn bộ 407 file PES cũ vào sổ cách ly nội bộ (`corpus_quarantine/legacy_407_sha256.json`) và gắn nhãn cứng cho model cũ (`models/loai-mui.json.gz`, `models/loai-mui-xuong.json.gz`) là `internal-experimental-do-not-ship`.
2. **Xây dựng thư mục Corpus Thương mại Sạch hoàn toàn (`corpus_commercial/`):**
   - Chỉ nhận 3 nguồn dữ liệu có bằng chứng pháp lý sạch 100%:
     - **Nguồn S1 — Mẫu xưởng tự thiết kế 100% (Original In-House Designs):** Có bản cam kết quyền sở hữu trí tuệ của chủ xưởng, đã kiểm tra không chứa logo/nhân vật/font có bản quyền của bên thứ ba.
     - **Nguồn S2 — Nguồn Mở Sạch không ShareAlike (Public Domain / CC0 / MIT / Apache-2.0):** Ví dụ đồ họa vector **CC0** (OpenClipart CC0, SVG Repo CC0), **Google Noto Emoji** (Apache-2.0 — *chỉ lấy file `.svg` gốc Apache-2.0 để tự số hóa lại, KHÔNG lấy file `.PES` CC BY-SA của Geneva!*), **Microsoft Fluent Emoji** (MIT — tự số hóa lại).
     - **Nguồn S3 — Dữ liệu tổng hợp toán học tự sinh (Controlled Synthetic Vector Corpus):** Script tự vẽ các dạng hình học thêu chuẩn (chữ font mở OFL/Apache, khung có lỗ, viền cong, mảng ghép khít) do chính dự án sở hữu 100%.
3. **Cổng chặn tự động trong `train_model.py` & `package.py`:**
   - Pipeline thương mại (`--commercial`) **bắt buộc từ chối** nếu bất kỳ file đầu vào nào có SHA-256 trùng với danh sách cách ly `legacy_407_sha256.json` hoặc có giấy phép chứa `SA` (ShareAlike), `NC` (Non-Commercial), `GPL`/`AGPL`, hoặc thiếu chữ ký `rights_reviewed_by`.
4. **Dọn sạch kho phát hành:** Trước khi bàn giao source hoặc phát hành thương mại, tách hẳn `mau_theu`, `mau_theu_2`, `mau_theu_3`, `mau_theu_geneva` ra khỏi repo/gói phát hành (lưu ở kho nội bộ riêng hoặc thêm vào `.gitignore` không đẩy vào bản phân phối khách hàng).

---

## Phần 2 · Phân tích 2 lỗ hổng lớn của Model AI hiện tại

### Lỗ hổng A: "Circular Labeling" (Học lại luật `if/else` của chính mình — F1 bị ảo)
- Trong `train_pes.py` (dòng 65–76), nhãn train hiện tại **không phải nhãn thật từ người số hóa**, mà được suy đoán từ hàm `shape_label`:
  - `RUN` nếu `satin_fraction <= 0.34` **VÀ** `typical_width <= 1.25` **VÀ** `wide_section <= 1.65`.
  - `TATAMI` nếu `satin_fraction <= 0.27` **VÀ** `typical_width >= 2.0` **VÀ** `wide_section >= 3.2`.
  - `SATIN` nếu `satin_fraction >= 0.48` **VÀ** `typical_width >= 0.8`.
- Trong khi đó, 2 trong 6 feature đầu vào của Random Forest lại là **chính `typical_width` và `wide_section`**!
- **Hậu quả:** Chỉ số `RUN F1 = 1.00` và `Macro F1 = 0.951` bị **thổi phồng giả tạo** vì cây quyết định chỉ cần học lại đúng ngưỡng `width <= 1.25` và `width >= 2.0` của `shape_label`. Khi gặp artwork thực tế (chữ dày 1.5 mm, mắt tròn nhỏ 4 mm, mảng rỗng có lỗ), model đoán sai và code `native_shapes.py` phải đắp hàng loạt luật `if/else` chữa cháy!

### Lỗ hổng B: Bộ 6 feature hiện tại thiếu hoàn toàn thông tin hình thái & ngữ cảnh
Bộ 6 đặc trưng cũ trong `mau_theu.py` (`area`, `typical_width`, `wide_section`, `max_dim`, `aspect_ratio`, `box_density`) **không phân biệt được**:
- Hình vuông đặc 6×6 mm (nên thêu Satin/Tatami) vs Hình vòng tròn rỗng 6×6 mm nét dày 1.5 mm (chắc chắn phải là **viền Satin có lỗ**!).
- Đường viền có bề rộng đều đặn vs mảng phình to không đều.
- Vùng nằm bọc ngoài làm viền (tiếp xúc nhiều màu khác + nền) vs vùng nền nằm ở trung tâm.

### Bộ 14 Feature Hình thái Nâng cấp (Đề xuất cho Model v2)
Giữ 6 feature cũ và bổ sung 8 feature cực rẻ về CPU (tính trực tiếp bằng OpenCV/NumPy):
1. `hole_count` — Số lỗ hở thật bên trong vùng.
2. `hole_area_ratio` — Tỷ lệ diện tích lỗ / diện tích bao ngoài.
3. `solidity` — `area / convex_hull_area` (nhận diện hình cong chữ C/S, sao nhọn, nhánh viền phân nhánh).
4. `compactness` (độ tròn/đặc) — `4π · area / perimeter²` (phân biệt cực mạnh nét dài/viền với mảng đặc).
5. `width_cv` — Hệ số biến thiên bề rộng `std(depths) / mean(depths)` từ `distanceTransform` (nhận diện viền/cột đều đặn).
6. `width_p95_mm` — Bề rộng phân vị 95% (chống lỗi nhịp Satin vượt 7 mm).
7. `skeleton_to_area` — Tỷ lệ chiều dài đường tâm (skeleton) / diện tích (phân biệt `RUN` / `SATIN` / `TATAMI`).
8. `neighbor_color_count` — Số màu chỉ khác tiếp giáp trực tiếp với vùng (dấu hiệu vàng nhận biết viền chính/đường biên).

---

## Phần 3 · Kế hoạch Train lại Model & Dùng Tool xuất PES của App để tạo dữ liệu (Phần 8)

### 3.1. Có cần train lại Model không? — Câu trả lời: **BẮT BUỘC CÓ**
Phải train lại hoàn toàn từ đầu cho **2 model** (sạch 100% bản quyền):
1. **Model 1 — Stitch Classifier v2 (Phân loại mũi `RUN` / `SATIN` / `TATAMI` + gợi ý chiến lược phủ):**
   - Bắt buộc train lại trên **Corpus Thương mại Sạch (S1 + S2 + S3)** với **14 feature hình thái** và **nhãn thật (không dùng `shape_label` vòng lặp)**.
   - Có thể nâng cấp thuật toán từ Random Forest sang **LightGBM / HistGradientBoosting** (xuất sang JSON cây quyết định gọn `< 250 KiB`, suy luận thuần NumPy/C# cực nhanh không cần thư viện ML nặng ở runtime).
2. **Model 2 — Embroidery-Readiness Classifier (Đánh giá ảnh khó/mờ/nhiều màu/chân dung):**
   - Model mới phục vụ Phần 7 (chi tiết ở [AI_TOI_GIAN_ANH_SANG_THEU.md](AI_TOI_GIAN_ANH_SANG_THEU.md)).

### 3.2. Phân tách rạch ròi: Lỗi nào sửa ở Engine vs Lỗi nào cải thiện bằng Model (Dựa trên Nghiệm thu Phần 1)

> [!CAUTION]
> **Nguyên tắc vàng cho Planner & Worker:** **KHÔNG BAO GIỜ đi train AI để sửa lỗi hình học/đường chạy kim của Stitch Engine!** Phải phân đúng trách nhiệm:

| Lỗi từ nghiệm thu thực tế Phần 1 | Nguyên nhân & Nơi sửa chính | Vai trò của Model AI (Training) |
|---|---|---|
| **`QA-01`: Underlay & Cover cắt chỉ lung tung, không chạy xuyên suốt** | **100% lỗi thuật toán Stitch Engine (`pes_export.py`)** — thiếu Edge-Travel ẩn và ép chiều chạy đơn điệu. | Không dùng AI để sinh từng tọa độ mũi. Model chỉ cần phân loại đúng vùng lớn vs viền để engine không chia nhỏ sai vùng. |
| **`QA-02`: File thêu gốc quá mỏng** | **90% lỗi Stitch Engine & Fabric Preset** (mật độ `0.38–0.50 mm` quá thưa, thiếu Edge Run + lót dày). **10% lỗi Model** khi đoán nhầm nét dày `1.2–2.0 mm` thành `RUN` mỏng thay vì `SATIN` dày! | **Bổ sung dữ liệu train tập trung vào các case bị đoán nhầm `RUN ↔ SATIN`** (chữ mảnh, mắt, mũi, miệng, nét viền 1.0–2.5 mm) để model chọn `SATIN` dứt khoát. |
| **`QA-03`: Bố cục chưa liền kề khít nhau, hở lòi vải** | **85% lỗi Stitch Engine** (`PullComp = 0`, thiếu Overlap hình học vector `0.45–0.65 mm`, thiếu Edge Run). **15% lỗi Bộ phân tích ảnh & Model** khi làm mất nét mảnh hoặc xếp sai thứ tự lớp đè (không nhận diện đâu là mảng nền, đâu là viền/chi tiết đè lên trên). | Bổ sung feature ngữ cảnh (`neighbor_color_count`, `is_enclosing`) và mở rộng nhãn phân biệt rõ **Mảng nền (Base Fill)** vs **Chi tiết đè (Accent/Overlay)** vs **Viền (Border Satin)** để engine tự động mở rộng mảng nền chui dưới chi tiết/viền! |

### 3.3. Chiến lược dùng chính Tool xuất PES của App để tạo dữ liệu Train — Làm sao ĐÚNG mà không bị "Model Collapse"?

> [!WARNING]
> **CẢNH BÁO BẪY "MODEL COLLAPSE" (Tự học cái sai của chính mình):**
> Nếu lấy 1.000 ảnh → chạy chính `ve_theu.py` (vốn dùng model cũ + đang có lỗi mỏng/hở/cắt chỉ) xuất ra 1.000 file `.PES` → rồi lại lấy chính 1.000 file `.PES` đó để train lại model → **Model mới chỉ học lại y hệt lỗi sai của model cũ và ngày càng tệ hơn!** (Hiện tượng *Self-Consuming Training Loop / Model Collapse* đã được chứng minh trong nghiên cứu ML — [Shumailov et al., Nature 2024](https://www.nature.com/articles/s41586-024-07566-y)).

Để tận dụng sức mạnh sẵn có của tool xuất PES **một cách khoa học, sạch bản quyền và nâng cao chất lượng thật**, áp dụng **Quy trình 3 Tầng (Hybrid Clean Training Pipeline)**:

#### Tầng 1 · Assisted Human-in-the-Loop (Dùng tool của app để TĂNG TỐC gán nhãn gấp 5–10 lần)
1. Nạp các ảnh sạch bản quyền (từ **Nguồn S1** mẫu xưởng tự vẽ + **Nguồn S2** SVG Noto/Fluent/CC0).
2. Chạy tool của app để tự động tách vùng (`vung.json`) + dự đoán nháp + **xuất thử file `.PES`/`.DST`** (sau khi đã sửa xong `QA-01..03`).
3. **Con người (thợ số hóa) kiểm duyệt trên trình mô phỏng & thêu mẫu đại diện:**
   - Giữ nguyên các vùng app đoán đúng.
   - **Sửa trực tiếp các vùng sai** (ví dụ: vùng bị mỏng do đoán nhầm `RUN` → sửa thành `SATIN`; mảng bị sai thành `SATIN` dài > 7 mm → sửa thành `TATAMI`; đánh dấu rõ vùng nào là `BORDER` cần thêu sau cùng để chống hở vải) vào `nhan.csv`.
4. **Kết quả:** Mỗi mẫu chỉ mất 1–2 phút rà soát thay vì 20 phút số hóa tay từ đầu, nhưng tạo ra **nhãn vàng (Gold Human Labels)** 100% sạch bản quyền!

#### Tầng 2 · Controlled Synthetic Vector Data (Tự sinh dữ liệu toán học chuẩn 100% nhãn đúng)
Khi thiếu mẫu ở các ca khó (`RUN` chuẩn, `SATIN` cột cong hẹp `1.2–2.5 mm`, chữ có nhiều lỗ như `B`, `8`, `O`, mảng ghép khít không viền):
1. Viết generator sinh ngẫu nhiên hàng nghìn hình vector SVG sạch bản quyền với kích thước mm xác định trước:
   - Đường nét 0.3–0.8 mm → nhãn chuẩn toán học `RUN`.
   - Cột thẳng/cong/vòng khép kín bề rộng 1.2–6.0 mm (kèm font chữ mã nguồn mở OFL/Apache) → nhãn chuẩn toán học `SATIN`.
   - Mảng rộng 8–80 mm có 0..5 lỗ hở bên trong → nhãn chuẩn toán học `TATAMI`.
2. **Không đoán ngược nhãn từ PES!** Gán nhãn trực tiếp từ tham số sinh hình (Ground-Truth 100%), trích xuất đúng 14 feature hình thái giống hệt pipeline chạy thật.
3. Sau khi sửa `QA-01..03`, dùng chính bộ SVG synthetic này chạy qua **tool xuất PES của app** để làm **bộ kiểm thử hồi quy tự động** (kiểm tra tự động: số TRIM = 0 trong 1 mảng, độ dày phủ đạt chuẩn, độ chồng mép `≥ 0.45 mm` không hở khe).

#### Tầng 3 · Vòng lặp học từ lỗi thực tế tại xưởng (Active Learning / Hard-Negative Mining)
- Mỗi khi khách hàng hoặc xưởng test gặp 1 ảnh bị dự đoán sai mũi (hoặc phải bấm sửa vùng trên UI `RegionSettingsDialog`):
  - Nếu là mẫu nội bộ / mẫu khách đồng ý cho phép ẩn danh làm dữ liệu cải tiến → ghi lại cặp `(14 features, nhãn thợ đã sửa)` vào tập **Hard Cases**.
  - Các phiên bản model định kỳ (`v1.0 → v1.1 → v1.2`) chỉ cần trộn thêm tập Hard Cases này, kiểm định trên tập **Acceptance Holdout** cố định (100% nhãn người, không bao giờ thay đổi giữa các lần so sánh) rồi phát hành cập nhật qua auto-update.

---

## Phần 4 · Mục tiêu số lượng dữ liệu tối thiểu cho Model Thương mại v1.0

| Tập dữ liệu | Quy mô tối thiểu | Nguồn sạch bản quyền | Yêu cầu nhãn |
|---|---|---|---|
| **Train (Thật — Human Assisted)** | `150–250` thiết kế sạch (~`1.500–2.500` vùng) | S1 (mẫu xưởng tự sáng tác) + S2 (SVG Noto Apache-2.0 / Fluent MIT / CC0 tự duyệt nhãn) | 100% thợ rà soát qua Assisted Labeling (`provenance: human`). |
| **Train (Synthetic bổ trợ ca khó)** | `1.000–2.000` vùng tổng hợp (tỷ trọng `weight ≤ 0.35` so với mẫu thật) | S3 (SVG toán học tự sinh) | Ground-truth toán học (`provenance: synthetic`). |
| **Dev (Chọn siêu tham số & feature)** | `40–60` thiết kế độc lập (~`400–600` vùng, tách họ thiết kế) | S1 + S2 | 100% nhãn người (`human`). |
| **Acceptance Holdout (Khóa cứng)** | `40–50` thiết kế đa dạng (logo phẳng, chữ nhỏ, nhân vật có viền, hình có lỗ, mẫu đã thêu thật trên vải) | S1 + S2 | 100% nhãn người + **tối thiểu 10 mẫu đã thêu kiểm chứng thực tế trên vải** (đạt `QA-01`, `QA-02`, `QA-03`). |

### Tiêu chí chốt phát hành Model v1.0 Thương mại
1. **0% mẫu vướng bản quyền** (xác minh tự động bằng `manifest.json` + đối chiếu không trùng `legacy_407_sha256.json`).
2. **Macro F1 ≥ 0.90 trên tập Acceptance Holdout nhãn người** (không dùng F1 nhãn suy heuristic).
3. **Recall lớp `SATIN` trên nét 1.2–2.5 mm ≥ 0.92** (chống lỗi đoán nhầm sang `RUN` gây mỏng nét ở `QA-02`).
4. **Tỷ lệ vùng thợ phải chỉnh tay trên mẫu mới < 12%** và thời gian hoàn thiện 1 mẫu thêu giảm tối thiểu 70% so với số hóa tay.
