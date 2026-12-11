# Báo cáo kiểm duyệt Plan 2 · Dữ liệu nội bộ, Quality Gate, Simplifier và benchmark

**Ngày duyệt** 11/12/2026  
**Phạm vi** Biên bản bàn giao Plan 2 và mã, model, dữ liệu đang có trong workspace tại HEAD `98dc809` cùng các thay đổi chưa commit. Kiểm tra trên macOS arm64 với Python 3.13.5. Tài liệu đối chiếu gồm [biên bản Plan 2](REVIEW_PLAN_2_DATA_QUALITY_BENCHMARK.md), [REVIEWER.md](../REVIEWER.md), [kế hoạch gốc](file:///Users/thanhtuan/.gemini/antigravity/brain/9fdde6ed-df7f-46e0-ba1d-1d1c190d0572/plan_agent_2_data_quality_benchmark.md) và [nghiệm thu Phase D](NGHIEM_THU_WINDOWS_PHASE_D.md).

**Kết luận · FAIL cho trạng thái sẵn sàng ghép và train.** Manifest nội bộ nạp được, nhưng cấu hình baseline của lệnh bàn giao thiếu lớp `RUN`. Luồng tự chọn tiền xử lý và cơ chế ghi nhận nhãn người đều có lỗi tái hiện được. Nghiệm thu A/B trên Windows x64 vẫn **PENDING**.

## Lỗi và tiêu chí kiểm tra lại

### P1 · Baseline thiếu lớp RUN, chặn train v2

Manifest kết hợp 512 mẫu chỉ đánh dấu `baseline: true` cho PES đầu tiên thuộc tập train, `mau_theu/A2.PES`. Trích vùng v2 từ file này thu được **5 SATIN, 1 TATAMI và 0 RUN**. Chạy đúng lệnh train trong biên bản với manifest vừa dựng trong thư mục tạm trả mã **1** và lỗi `baseline train must contain RUN, SATIN and TATAMI labels.` Hàm `load_manifest` đã nạp đủ 512 mẫu trước khi thử lệnh train. [Mã tạo baseline](../tools/build_internal_manifest.py#L403) · [Điều kiện lớp](../train_model.py#L224) · [Luồng train](../train_model.py#L487)

**Đạt khi** xác định tập baseline từ split train có đủ RUN, SATIN, TATAMI và chạy lệnh trong biên bản tới lúc tạo được model ứng viên cùng `run.json`.

### P1 · `auto` vẫn sửa ảnh mà Quality Gate cho phép đi thẳng

Với model bàn giao, `syn-001.svg` cho trạng thái `READY_FLAT` và đề xuất `direct`. Gọi `simplify_image(..., mode="auto", quality_model_path=...)` vẫn trả về `flat_simplify` và số màu đo được đổi từ 10 xuống 9. CLI hỗ trợ `--mode auto` nhưng thiếu tham số truyền đường dẫn model Quality Gate, nên chế độ này dùng luật dự phòng khi gọi qua CLI. [Định tuyến Quality Gate](../image_quality_gate.py#L503) · [Nhánh auto](../image_simplifier.py#L345) · [CLI Simplifier](../image_simplifier.py#L431)

Trên 8 JPG mà biên bản mô tả là sạch, model bàn giao gán **8/8** thành `PORTRAIT_OR_PHOTO` tại khổ 80 mm và đề xuất `portrait_poster`. A/B đã lưu ép chạy `flat_simplify` cho mọi ảnh raster, nên thử nghiệm đó chỉ đo tác động của chế độ ép chạy. Tổng khe tăng **49 → 133**, khe lớn nhất tăng **5,719 → 10,578 mm²**, TRIM từ Underlay sang Cover tăng **14 → 16**, và IoU giảm ở **8/8** mẫu. Tổng TRIM trung bình vẫn giảm từ **46,88 → 39,12**. [Cách bật tiền xử lý trong benchmark](../tools/benchmark_windows_suite.py#L155) · [Kết quả từng mẫu](../corpus_internal/benchmark_simplify_ab.json)

**Đạt khi** `READY_FLAT` dùng nguyên đầu vào, mỗi nhóm đi đúng chế độ, và benchmark lưu nhãn Quality Gate cùng phương án đã áp dụng. Dùng lại tám ảnh BE và thêm các ca nén, mờ hoặc nhiều mảnh vụn để kiểm cả nhóm cần xử lý lẫn nhóm nên giữ nguyên.

### P1 · Công cụ duyệt có thể ghi nhãn dự đoán thành nhãn người

Gọi `prepare`, giữ nguyên CSV dự đoán rồi gọi `verify --register-manifest ... --split acceptance` với artwork và đầu ra nằm trong thư mục manifest. Công cụ ghi `provenance.kind = "human"` với người duyệt mặc định `studio-digitizer`. Trong phép thử khác, artwork nằm ngoài thư mục manifest thì kết quả trả `verified_samples = 1` nhưng manifest có **0 mẫu**. Nhánh đăng ký còn tự đặt `family = id` và gán một split cho cả lượt chạy, làm mất liên hệ với họ thiết kế đã chia trong kiểm kê. [Kiểm tra và đăng ký nhãn](../tools/assisted_label_tool.py#L210) · [Tham số verify](../tools/assisted_label_tool.py#L312)

**Đạt khi** người duyệt xác nhận rõ mẫu đã kiểm, công cụ giữ ID, family và split đã được cấp, và báo chính xác mẫu nào đã đăng ký hoặc vướng lỗi. CSV dự đoán hợp lệ có thể được giữ nguyên sau khi người duyệt xác nhận.

### P1 · Trùng đường dẫn materialize có thể xóa corpus synthetic

Khi `--materialize-studio-dir` trỏ vào chính `--out`, biến nguồn và đích của cây `synthetic/` trỏ cùng thư mục. Công cụ xóa đích bằng `shutil.rmtree` rồi sao chép từ nguồn vừa bị xóa. Phép thử trên cây tạm xác nhận file đánh dấu bị xóa và lệnh dừng với `FileNotFoundError`. Ngoài ra, mỗi lần dựng lại `--out` đều ghi đè `manifest.json` bằng danh sách synthetic, kể cả khi manifest đó đã được bổ sung nhãn người. [Ghi manifest](../tools/build_internal_manifest.py#L284) · [Sao chép dữ liệu](../tools/build_internal_manifest.py#L384)

**Đạt khi** script từ chối đường dẫn nguồn và đích trùng nhau trước khi ghi, đồng thời giữ được bản manifest đã duyệt khi dựng lại dữ liệu.

### P2 · Harness benchmark còn lỗ hổng ở bộ mẫu, phép đo và trạng thái chạy

- Lệnh Windows trong biên bản dùng `--inputs mau_theu mau_theu_3 --limit 30`. Bộ chọn hiện tại trả về **30 PNG đầu từ `mau_theu`**, thiếu toàn bộ JPG, SVG và bộ ca Phase D. Harness dùng một khổ và preset vải cho cả lượt chạy. Ca JPG nét mặt của Phase D có khổ đích 22 mm. [Lệnh bàn giao](REVIEW_PLAN_2_DATA_QUALITY_BENCHMARK.md#L107) · [Bộ chọn đầu vào](../tools/benchmark_windows_suite.py#L37) · [Ca Phase D](NGHIEM_THU_WINDOWS_PHASE_D.md#L44)
- Phép đo khe crop theo hình bóng rồi tính khoảng cách tới nền trên mask chưa có viền nền. Với mask kín 10 × 10 mm tại 16 px/mm, diện tích được tính là phần trong sau ngưỡng 0,40 mm vẫn là **100 mm²**. Cùng phép tính có viền nền cho **85,5625 mm²**. Lỗi có thể đưa phần sát mép vào số khe. [Phép đo viền và khe](../tools/benchmark_windows_suite.py#L88)
- Chạy một SVG bị chặn vì thiếu `pathops` cho kết quả **0/1 xuất được, mã thoát 0**. Báo cáo cũng cộng khe từng nhánh chỉ trên các mẫu xuất thành công của nhánh đó. Nếu một phương án làm tăng lỗi xuất, tổng khe có thể giảm do mẫu bị loại khỏi phép cộng. Cần ghi riêng lỗi xuất và so khe, IoU trên cùng các mẫu A/B xuất được. [Gộp số liệu](../tools/benchmark_windows_suite.py#L265) · [Mã CLI](../tools/benchmark_windows_suite.py#L409)

**Đạt khi** có danh sách mẫu cố định với khổ và preset theo ca, phép đo mép qua ca hình học chuẩn, và bảng tự đánh dấu mẫu cải thiện, thoái lui hoặc bị chặn. Cổng nghiệm thu tự động phải nhận ra trường hợp không có PES hợp lệ. Sau đó chạy lại baseline v1 và A/B v1/v2 trên Windows x64. Số **29 TRIM Underlay→Cover** của baseline hiện là tín hiệu cần đối chiếu ở từng ca với ngưỡng QA-01 bằng 0. [Baseline đã bàn giao](../corpus_internal/benchmark_baseline_v1.json) · [Ngưỡng QA-01](../REVIEWER.md#L21)

### P2 · Bằng chứng Quality Gate và Simplifier còn thiếu cho mức PASS trong biên bản

Model nén có **4.384 byte, khoảng 4,28 KiB** và metadata xác nhận **270 mẫu train**, 90 mẫu mỗi lớp. Số **97,83% recall**, **95,65% accuracy** và **67,92 ms p95** của model này chưa có danh sách 69 mẫu giữ lại, kết quả từng mẫu hoặc lệnh đánh giá để tái lập. Bài unit test huấn luyện một model khác từ ảnh sinh theo seed, đo độ trễ trích đặc trưng trên mảng ảnh và chỉ gọi `assess_image` đầu cuối trên một ảnh. Recall gộp hai lớp khó cũng có thể tính đúng khi mô hình nhầm hai lớp này với nhau, dù lựa chọn chế độ xử lý khác nhau. [Thông số công bố](REVIEW_PLAN_2_DATA_QUALITY_BENCHMARK.md#L58) · [Kiểm thử Quality Gate](../tests/test_quality_gate_and_simplifier.py#L57)

Ca Simplifier hiện kiểm đúng một logo giả lập lỗi với seed 42. Điều kiện giữ mắt đếm điểm tối trên toàn ảnh, còn ca chân dung chỉ kiểm file xuất và số màu. Các test đó chưa đo trực tiếp vị trí mắt, lỗ thật, đầu ra PES chân dung hay nhánh tách nền ONNX. [Kiểm thử Simplifier](../tests/test_quality_gate_and_simplifier.py#L119) · [Tiêu chí REVIEWER](../REVIEWER.md#L26)

**Đạt khi** có kết quả tái lập trên đúng model bàn giao, chia theo họ ảnh nguồn trước khi sinh biến thể, báo số sai mỗi lớp và độ trễ đầu cuối khi đọc file. Kiểm lại ở khổ thêu đích với logo sạch, JPEG nhiều mức nén, lỗ và nét nhỏ, cùng ảnh chân dung thật.

## Đối chiếu số liệu và nội dung biên bản

| Hạng mục | Kết quả duyệt |
|---|---|
| Python toàn repo | Lệnh `.venv/bin/python -B -m unittest discover -s tests -v` chạy **118 test**, trong đó **4/4 test Plan 2 báo OK**. Có 12 lỗi do thiếu `pathops` hoặc `svgelements`. Toàn suite trả `FAILED (errors=12)` sau 117,989 giây. |
| Corpus PES và SVG | Dựng lại được **529 PES / 407 duy nhất đọc được / 359 họ**, **53 SVG S2** (44 Apache-2.0 và 9 MIT theo metadata địa phương), **29 EMB** chưa có PES đối ứng theo kiểm kê. `train=267, dev=76, acceptance=64` là số **PES**, không phải số họ. Các family ID khai báo không xuất hiện ở nhiều split. |
| Manifest synthetic và kết hợp | Nạp được **105 mẫu** synthetic cùng **315 asset** khớp SHA-256. Kiểm được 2.467 vùng với 18 đặc trưng v2. Manifest kết hợp **512 mẫu** tái lập SHA-256 `60e4f9339209bcf1e6ca2189e1ea5a443f19a95350001f4d342a7bc8e1e34850`. |
| Phân bổ synthetic | Đang có **73 train / 16 dev / 16 acceptance**, khác Task 2.2 của kế hoạch gốc yêu cầu synthetic chỉ vào train. Manifest synthetic loại bỏ trường `source_tier` khi ghi mẫu. 53 SVG S2 hiện nằm trong danh sách kiểm kê, chưa thành mẫu train trong hai manifest được kiểm. |
| Nguồn dữ liệu nội bộ | Bản 512 mẫu có **84 PES Geneva** gắn `CC-BY-SA-4.0` và **25 PES** gắn `internal-studio-pes-brand-quarantined`. Artefact được xét ở phạm vi `purpose: "internal"`. Kết luận về quyền dùng thương mại cần hồ sơ riêng theo REVIEWER. |
| Baseline macOS | JSON hiện có 18/24 PES xuất được, 6 SVG lỗi `pathops`, 0 mũi dài 0, mũi dài nhất 6,528 mm và 1.275 khe đo trên 18 mẫu thành công. Đây là số liệu từ bản benchmark đã lưu. |
| Danh mục bàn giao | **16/17** tệp khớp cả kích thước và SHA-256. SHA-256 thực của `tools/build_internal_manifest.py` là `410887940e9b5b2d02f091ed0523f9a53269111929d8648985f8a28c2321c5c9`. Bảng trong biên bản chép sai digest. |

Nguồn đối chiếu cho bảng gồm [kiểm kê](../corpus_internal/inventory.md), [kế hoạch chia split](../corpus_internal/studio_split_plan.json), [manifest](../corpus_internal/manifest.json), [tổng hợp synthetic](../corpus_internal/synthetic/summary.json) và [baseline JSON](../corpus_internal/benchmark_baseline_v1.json).

Mục 1 cần ghi CSV synthetic có ba cột, còn Assisted Labeling xuất năm cột `vung,mui,vai_tro,do_tin_cay,can_xem_lai`. Test đính kèm dùng PNG và SVG tự sinh. README corpus vẫn ghi 22 EMB trong khi kiểm kê cho 29. Trạng thái Git phù hợp với ranh giới file đã mô tả, nhưng các thay đổi Agent 1 và 2 đang cùng một workspace nên chưa có diff riêng để quy nguồn từng thay đổi. [Đầu ra CSV Assisted Labeling](../tools/assisted_label_tool.py#L178) · [Ca test](../tests/test_quality_gate_and_simplifier.py#L205) · [README corpus](../corpus_internal/README.md)

## Chốt trạng thái

| Quyết định | Trạng thái |
|---|---|
| Chạy quy trình train nội bộ theo lệnh bàn giao | **FAIL** · Baseline thiếu RUN. |
| Ghép Quality Gate và Simplifier để tự xử lý ảnh | **FAIL** · Nhánh `direct` vẫn qua tối giản, còn tám ảnh BE được đề xuất poster. |
| Dùng Assisted Labeling để chứng nhận nhãn người cho acceptance | **FAIL** · Có thể ghi nhãn dự đoán thành nhãn người. |
| Nghiệm thu bản v2 trên Windows x64 | **PENDING** · Cần model ứng viên, bộ mẫu cố định và kết quả A/B trên Windows. |

Tôi lập báo cáo Markdown riêng để lưu kết quả duyệt. Các phép thử tạo manifest, nhãn, ảnh đầu ra và dữ liệu thử xóa trong thư mục tạm.
