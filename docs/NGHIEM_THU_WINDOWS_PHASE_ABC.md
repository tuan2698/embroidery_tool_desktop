# Nghiệm thu Phase A–B–C trên Windows

**07/12/2026 · Windows 10 x64, build 19045 · Brother PE-DESIGN 11.4.0.0.** Bản thử nội bộ được đóng gói từ nhánh `ao/embroidery-formats-2/root`, commit `5369191` cùng bản vá đọc JPEG mang đuôi PNG trong workspace lúc build. Gói kiểm tra là `MauTheu-5369191-fix-doc-anh-win-x64.zip`, SHA-256 `f0047531538d7bdbae1a2396dbe003778164f2dd2ac78f475d53206d2979c7cf`. Các ảnh được phân tích ở chiều rộng 80 mm, preset Cotton dệt thoi, mũi và góc tự động, đích PE-DESIGN.

**Đợt kiểm tra bổ sung cỡ nhỏ** mở rộng dải chiều rộng 1–80 mm, bốn chế độ mũi và mức giới hạn từ 1 đến 12 màu. Kết quả giữ chi tiết, thứ tự lớp và điều kiện duyệt mẫu cỡ nhỏ được ghi trong [biên bản cỡ nhỏ trên Windows](NGHIEM_THU_CO_NHO_WINDOWS.md).

## Kết quả theo Phase

| Phase | Kết quả Windows | Phạm vi còn mở |
| --- | --- | --- |
| **A · Chất lượng mũi** | **11/11 ca `QA-01`–`QA-03` đạt trên bộ mẫu chuẩn.** Đọc lại PES xác nhận không cắt giữa lót và phủ trong cùng vùng chuẩn, mật độ sáu preset trong dung sai, chồng mép tối thiểu 0,40 mm, không rò lỗ trên ca chuẩn. Bảy PES kiểm tra đều có 0 mũi dài 0 và mũi dài nhất ≤ 6,8 mm. | Các lỗi chất lượng trên mẫu dê vẫn mở. Cần kiểm tra hiện tượng chỉ nổi và thêu swatch trên vải thật. |
| **B · Clean-Room** | **8/8 ca thực thi đạt.** Một ca đối chiếu kho PES riêng được bỏ qua trên snapshot sạch. Sổ cách ly có 407 hash PES. Quét ZIP cho thấy 0 PES trùng sổ và 1 model thử nghiệm trùng sổ (`runner/models/loai-mui.json.gz`). | Phạm vi là thử nội bộ trên máy chủ dự án. Cổng thương mại vẫn hoãn theo [quyết định Phase C](PHASE_C_RUNTIME_AUDIT.md). |
| **C · Nhập ảnh và luồng file thêu** | Sáu mẫu ban đầu và ca bổ sung `2.png` đều mở xem trước, phân tích, xuất PES v6 và mở lại. Mẫu trái xanh đổi màu rồi xuất và mở lại PES, DST+EDR, JEF, EXP+INF, VP3, U01+EDR, XXX và `.mtheu`, có đọc lại phiếu thêu PDF. Ca tự động xác nhận SVG sạch chạy theo vector, HUS đọc và chuyển được. Kiểm toán Python runtime trong ZIP đạt 80/80 tệp nhị phân x64. | JEF ánh xạ sang bảng màu Janome. VP3 có thể thêm dừng cùng màu để giữ đoạn nhảy trong block. Hai phép xuất này đã bật chấp thuận chuyển đổi trong ca thử. HUS xuất và AVIF nhập chưa hỗ trợ. |

Tổng tự động trên Windows **90/90 .NET đạt**, **99 ca Python đạt, 1 bỏ qua**. Bộ Python chạy trên snapshot LF từ Git với hai tệp của bản vá đọc ảnh đưa vào snapshot. Ca `2.png` bổ sung ở đợt rà soát PES sau đó, ngoài số đếm của bộ test tự động.

## Mẫu và số đo sau xuất PES

| Mẫu | Khổ từ mũi khâu (mm) | Mũi `STITCH` | `JUMP` | `TRIM` | Mũi dài nhất (mm) | Mũi PE-DESIGN |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dê dâu tây | 80,0 × 92,4 | 16.010 | 66 | 59 | 6,466 | 15.952 |
| Dê bình sữa | 79,8 × 96,3 | 17.017 | 85 | 59 | 6,382 | 16.966 |
| Trái xanh | 79,8 × 97,4 | 11.867 | 22 | 18 | 5,109 | 11.849 |
| `mau-phang.png` | 80,4 × 65,2 | 5.658 | 6 | 5 | 6,512 | — |
| `vi_du.svg` có lỗ | 80,0 × 47,4 | 2.519 | 3 | 2 | 4,817 | 2.516 |
| `nhieu-chi-tiet.png` | 79,8 × 48,8 | 3.495 | 150 | 10 | 4,100 | — |
| `2.png` · Dê phong thư | 80,2 × 99,0 | 14.039 | 45 | 39 | 6,507 | 14.000 |

Hai cột số mũi lấy độc lập từ `pyembroidery` và thanh trạng thái PE-DESIGN. `TRIM` trong bảng là tổng cả mẫu. Ca `QA-01` đo riêng cắt chỉ ở chỗ nối lót–phủ trong cùng vùng.

## Các lỗi đang mở

| Mẫu | Quan sát | Hướng xử lý |
| --- | --- | --- |
| Dê bình sữa | Mảng má bên trái khi nhìn ảnh bị hở, chỉ còn một nét hồng hẹp. Thấy trong cả bản đọc lại PES và Realistic. | Soi vùng má trong kế hoạch trước khi xuất. Nếu hình vùng còn đủ, kiểm lại phân loại Satin, đường tim và bề rộng phủ. Với má tròn rộng, thử Tatami cục bộ và kiểm lại vùng tiếp giáp. Nếu kế hoạch đã mất hình, sửa phân vùng trước khi chỉnh mật độ. |
| Dê dâu tây | Màu hồng của hai má hòa vào nền mặt. Một nét rời sát đáy có sẵn trong ảnh nguồn cũng được thêu. | Giữ riêng màu má và bỏ nét thừa trên bản sao artwork. Phân tích lại, kiểm khổ và hình sau xuất. Giữ các chi tiết rời có chủ đích như ba dấu vàng bên trái. |
| Dê phong thư (`2.png`) | Chủ dự án báo chỉ chồng chéo phần đầu. Mô phỏng `JUMP` tái hiện mạng đường chéo qua sừng, mắt, tai và họa tiết rời. Realistic và ảnh mô phỏng chỉ vẽ `STITCH` không hiện mạng này. Hai bàn chân trên phong thư còn hụt mảng phủ trong Realistic. | Ưu tiên xác minh đường nhảy và cắt trên tuyến xuất và máy thực tế theo quy trình dưới đây. Tách riêng kiểm tra phủ hai bàn chân. |
| Trái xanh | Realistic giữ mắt, miệng, hai má và đường viền. | Giữ làm mẫu đối chứng trước–sau. Chờ swatch. |

## Ca tái hiện đường chéo ở đầu dê

1. Mở đúng `2.png`, phân tích theo thông số đầu biên bản và xuất `07-de-phong-thu.pes` từ kế hoạch đã duyệt. Lần chạy này có 16 vùng, 34 đối tượng và 9 khối màu. Kế hoạch rộng 80,0 mm, cao 99,13 mm. Khổ đường kim đọc lại là 80,2 × 99,0 mm. Khi thêu thử, dùng khung có vùng thêu rộng hơn khổ đo để chừa dung sai gá vải.
2. Mở PES trong Layout & Editing. So Realistic với Stitch Simulator, dừng từng đoạn lúc chuyển giữa sừng, tai, mặt, mắt và các hình rời. Đầu ca mô phỏng thấy lót theo biên ở sừng rồi phủ. Trình mô phỏng chạy đến hết 14.000 mũi theo cách đếm của PE-DESIGN. Với lỗi trên vải, lưu tên khối màu, số mũi ngay trước/sau vết chéo, loại máy, định dạng file thực nạp và ảnh cả hai mặt swatch.
3. Đọc lệnh thật trong PES. Mẫu có 45 `JUMP`, trong đó 39 bước nhảy dài hơn ngưỡng 1,8 mm của bộ xuất hiện tại. Bước dài nhất là 67,456 mm. Có 38 bước dài chạm dải 62% trên của khổ mẫu, gồm đầu dê và các hình kế bên. Khi đọc lại bằng `pyembroidery`, cả 38 đều nằm sau `TRIM` hoặc điểm dừng/đổi màu tính từ mũi khâu gần nhất. Đếm này lấy từ PES đã xuất. Khả năng cắt thật vẫn cần đối chiếu trên máy với file đích đang sử dụng.
4. Giữ ba lớp bằng chứng tại chỗ cùng PES. `08-dau-de-chi-khau.png` mô phỏng chỉ khâu với sợi 0,35 mm ở 10 px/mm. `09-dau-de-kem-duong-nhay.png` chồng riêng các bước nhảy dài và `duong-nhay.csv` ghi vị trí lệnh để dò lại. Đối chiếu cùng một vị trí giữa hai ảnh, dữ liệu lệnh và máy thật trước khi quy về lỗi đường kim.

### Chọn cách xử lý theo dấu hiệu

| Dấu hiệu tại vị trí nghi lỗi | Cách xử lý |
| --- | --- |
| Đường chỉ xuất hiện khi bật lớp `JUMP`, thân mẫu sạch khi chỉ vẽ `STITCH` | Hiển thị đường nhảy bằng nét đứt hoặc chế độ riêng trong trình xem, mặc định cho xem mũi khâu. Giữ liên kết đến chỉ số lệnh để người kiểm tra bấm vào được. |
| Chỉ vật lý bắc ngang giữa hai khối rời | So lệnh `TRIM` và `JUMP` của PES gốc với file sau chuyển đổi. Kiểm tra chức năng cắt tự động và phản ứng của đúng model máy bằng swatch. Nếu lệnh cắt bị mất sau ghi hoặc chuyển định dạng, sửa ở bước ghi tương ứng và đọc lại file đích. Với thiết bị cần cắt thủ công, ghi rõ vị trí dừng trên bản bàn giao thử. |
| `STITCH` thực chạy qua mặt, nền trống, lỗ hoặc qua đường viền | Kiểm tuyến nối của [bộ xuất PES](../pes_export.py), nhất là `_segment_inside_loops`, `_edge_travel_path` và `_chain_blocks_inside_polygon`. Chỉ cho phép đường chạy ẩn trong miền được phủ, với lề ổn định sau pull compensation và làm tròn tọa độ. Nếu thiếu tuyến hợp lệ, tách block và phát nhảy có cắt phù hợp với máy/định dạng. Kiểm riêng tuyến giữa Underlay và Cover để tránh cắt không cần thiết trong cùng mảng. |
| Đường chéo là lưới lót hoặc đổi hướng hàng trong một vùng phủ | Tua từ lúc lót đến khi phủ xong. Nếu lót nằm dưới vùng phủ và bị phủ kín, giữ nguyên. Nếu còn lộ, đối chiếu lề inset, hướng phủ và đường nối của vùng. Thử chỉnh góc hoặc cách phủ ở đúng vùng trên bản sao kế hoạch và đo lại sau khi xuất. |

### Tối ưu và điều kiện đóng lỗi

1. **Ưu tiên đúng hình trước.** Giữ các đặc trưng sừng, mắt, tai và má, giữ nền trống và khổ thêu. Giữ lót trước phủ, nền trước đường viền khi hai lớp cần che đường chạy. Cho phép chồng có chủ đích ở mép trong dung sai của preset.
2. **Tối ưu đường đi sau khi đã khóa thứ tự lớp.** Trong các khối cùng màu được phép đổi thứ tự, chọn đầu/cuối gần nhau rồi thử đường chạy ẩn trong miền phủ. Nếu nối phải đi qua khoảng trống, ưu tiên một bước nhảy hợp lệ với cắt chỉ theo thiết bị. Giữ 1,8 mm là thông số của bản hiện tại, đo lại trên máy trước khi đổi ngưỡng. So tổng chiều dài nhảy, số lần cắt, số đổi màu và thời gian thêu thực. Một phương án chỉ được nhận khi giữ độ phủ và giảm công dọn chỉ hoặc thời gian thêu.
3. **Kiểm định trước–sau ở cùng cấu hình.** Giữ PES gốc `2.png` làm mốc, cùng 80 mm và Cotton. Ghi số `STITCH` nối vượt miền phủ, bước nhảy dài không có điểm cắt/dừng, tổng chiều dài nhảy, `TRIM` và thời gian thêu. Mục tiêu là 0 mũi nối chạy ngang khoảng trống, 0 sợi bắc ngang phần đầu trên swatch, mũi dài nhất ≤ 6,8 mm và 0 mũi dài 0. Giữ các ngưỡng QA hiện hành về cắt lót–phủ, độ phủ, chồng mép và giữ lỗ.
4. **Thêm ca hồi quy có quyền sử dụng.** Dựng hình tổng hợp có hai sừng/rìa tai tách, mắt rời và lỗ giữa vùng rộng. Đọc lại PES và định dạng máy đích, tách lớp `STITCH` với `JUMP`, kiểm qua PE-DESIGN rồi thêu một swatch. Dùng mẫu trái xanh và SVG có lỗ làm đối chứng để phát hiện đổi thứ tự hoặc rò lỗ sau tối ưu.

## Phần nghiệm thu máy thật

- **HW-01 đạt trên mẫu SVG có lỗ.** Stitch Simulator chạy hết 2.516 mũi và giữ lỗ trống. Ca đầu dê vẫn chờ xác minh sợi vật lý trên swatch.
- **HW-03 đạt trên bản sao.** Nút **Vẽ vào bản thiết kế đang mở** thêm dê dâu tây vào bản thử có 2.516 mũi. Lưu và mở lại được 18.468 mũi, có cả nội dung cũ và phần thêm.
- **HW-02 và HW-04 còn mở.** Thêu swatch và nạp thử file lên máy xưởng theo [checklist Windows](../CHECKLIST_PHASE_1.md#4-danh-mục-chủ-dự-án-tự-nghiệm-thu-riêng-trên-máy-thật-track-2--không-chặn-tiến-độ-code). `HW-05` thuộc ca cài đặt sạch ở Phase F.

Bằng chứng trên máy test nằm trong `dist/nghiem-thu-abc-5369191-win-x64/`, gồm biên bản, số đo, log và thư mục `case-2/` cho lần chạy bổ sung.
