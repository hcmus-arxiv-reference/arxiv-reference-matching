# Xếp hạng Reference và đánh giá M3

**Revision số liệu.** Số cho poster nằm trong [metrics.json của lượt chạy](m3/13a0a27/metrics.json). Các bảng M3 chính thức và phân tích bên dưới dùng snapshot HF `13a0a27886069ea800a971030176fb2637471cca` và CSV `m3-group-20261201-213113.csv`. Snapshot này có split thay hai bài (#87), ba khóa nhãn tay đã sửa (#99) và bảng M2 v5. Mẫu đối chứng trên 5 bài của Liệu có tập bài riêng.

Với mỗi BibTeX entry, mô hình xếp hạng các Reference thuộc cùng Publication. Khóa của truy vấn là `(arxiv_id, citation_key)`. Xem [quy ước nhãn và chia tập](m3-gan-nhan.md).

## Vì sao chọn bốn tín hiệu?

Trên 5 Publication gán tay của Liệu, phương pháp đối chứng chỉ dùng tiêu đề đưa 151/156 đích lên hạng 1. Một đích đứng hạng 2, một đứng hạng 4 và ba nằm ngoài top 5. Cả năm trường hợp đều thuộc bài `2410.11155`. Nếu tính cả 79 entry rỗng, MRR@5 của phép thử này là (151 + 1/2 + 1/4) / 235 = 0,6457. Mẫu này giải thích việc thử thêm tín hiệu nhận dạng và thư mục. Nó có tập bài và mẫu số riêng.

Trên valid chính thức có 164 cặp đúng gán tay và 88 cặp đúng gán tự động. Bảng sau đếm các cặp đúng thỏa từng điều kiện, nên một cặp có thể xuất hiện ở nhiều dòng.

| Tín hiệu | Cách tính và lý do sử dụng | Tay / 164 | Auto / 88 |
|---|---|---:|---:|
| Tiêu đề | Jaccard trên tập từ sau khi chuẩn hóa Unicode, bỏ dấu và chuyển chữ thường. Đếm các cặp có Jaccard ≥ 0,8 để đo mức trùng nội dung. | 163 | 88 |
| Tác giả | Jaccard trên tập từ trong danh sách tên. Trùng tác giả giúp phân biệt công trình có tiêu đề gần nhau. Ngưỡng đếm cũng là 0,8. | 47 | 40 |
| Năm | Lấy trị tuyệt đối của hiệu giữa năm BibTeX và năm trong `ref_submission_date`, lấy từ `publicationDate` của Semantic Scholar. Đếm độ lệch 0 hoặc 1 năm để bao quát chênh lệch giữa preprint và bản xuất bản. | 87 | 40 |
| arXiv ID | Tìm mã có tiền tố arXiv, URL abs/pdf hoặc DOI arXiv trong URL, journal, DOI và title. Bỏ hậu tố version rồi so với mã ứng viên. Đếm số mã khớp chính xác. | 39 | 15 |

Trong Naive Bayes, Jaccard được mã hóa bằng phần nguyên của 5 × Jaccard, độ lệch năm từ 2 trở lên gộp chung, và giá trị thiếu có mức riêng. Ngưỡng 0,8 trong bảng chỉ dùng để mô tả dữ liệu. Nhãn tự động cũng dùng tiêu đề và ID, nên nhóm nhãn tay là căn cứ độc lập hơn để đọc kết quả.

## Huấn luyện và chọn mô hình

Tách theo Publication. Trong train, ghép từng entry với từng Reference của cùng bài. Cặp trùng đích là mẫu dương. Nhãn auto rỗng nhưng chắc chắn tạo mẫu âm, nhãn auto chưa chắc và entry ngoài phiếu tay được bỏ qua. Naive Bayes cộng log tỉ số xác suất của từng mức đặc trưng giữa hai lớp, với làm trơn cộng một. Sắp điểm giảm dần, nếu hòa thì sắp theo mã Reference, lấy tối đa 5 ứng viên.

Trong lượt chọn mô hình ở [PR #89](https://github.com/hcmus-arxiv-reference/arxiv-reference-matching/pull/89), bốn biến thể Naive Bayes (baseline, strict-id, thêm char 3-gram tiêu đề, thêm họ tác giả) và Logistic Regression với biến thể `authors` đều đạt MRR@5 1,0000 trên valid, kể cả riêng nhóm nhãn tay. Logistic Regression nhận trực tiếp các mức nguyên, nên mức thiếu (−1) được đặt dưới mức 0 trên cùng thang số. Nhóm chọn Naive Bayes `strict-id` theo thứ tự ưu tiên khi hòa. Regex có tiền tố hạn chế nhận nhầm chuỗi số trong DOI hoặc số trang. Trên snapshot sau #87, chạy lại valid với cấu hình đã chọn rồi mới chấm test. Đặc trưng ngữ cảnh lấy từ bảng `hierarchy` (vị trí trích dẫn trong cây tài liệu) không được làm trong đồ án; [issue #69](https://github.com/hcmus-arxiv-reference/arxiv-reference-matching/issues/69) đã đóng. Đây là một hạn chế: ranker chỉ dùng các trường của BibTeX entry và Reference.

### Bỏ từng đặc trưng trên các entry gán tay có đích

Phép đo dùng `scripts/m3_ablation.py` (lệnh ở mục Tái lập). Từ Naive Bayes `strict-id` đã học trên train, cho đặc trưng bị bỏ cùng một giá trị ở mọi ứng viên rồi xếp hạng lại toàn bộ Reference trong từng Publication. Vì điểm là tổng các trọng số, phần đóng góp cố định đó triệt tiêu khi so hai ứng viên. Với Naive Bayes, likelihood được đếm riêng theo từng đặc trưng, nên thứ hạng tương đương huấn luyện lại sau khi bỏ đặc trưng. Logistic Regression học đồng thời các hệ số nên lập luận này chỉ áp dụng cho bảng Naive Bayes. Hàng “Chỉ tiêu đề” chỉ giữ Jaccard trên tập từ. Test được phân tích sau khi chốt cấu hình.

| Tín hiệu dùng để xếp hạng | MRR@5 valid | Hạng 1 / 164 | MRR@5 test | Hạng 1 / 143 |
|---|---:|---:|---:|---:|
| Chỉ tiêu đề | 1,0000 | 164 | 1,0000 | 143 |
| Bỏ tiêu đề | 0,9878 | 161 | 0,9825 | 140 |
| Bỏ arXiv ID | 1,0000 | 164 | 1,0000 | 143 |
| Bỏ tác giả | 1,0000 | 164 | 1,0000 | 143 |
| Bỏ năm | 1,0000 | 164 | 1,0000 | 143 |
| Đầy đủ (`strict-id`) | 1,0000 | 164 | 1,0000 | 143 |

Tiêu đề là đặc trưng duy nhất làm MRR@5 giảm khi bỏ riêng trên hai tập này. Trên valid, hai đích rơi xuống hạng 2 và một đích ra ngoài top 5, nên MRR@5 bằng (161 + 2 × ½) / 164. Trên test, một đích xuống hạng 2 và hai đích ra ngoài top 5. Khi còn tiêu đề, bỏ riêng ID, tác giả hoặc năm đều không làm mất đích hạng 1. Ví dụ `2410.11155` ở phép đối chứng trên 5 bài của Liệu cho thấy giới hạn của kết quả này khi xét một mẫu bài khác.

### Mỗi tín hiệu tự xếp hạng được bao nhiêu đích?

Cùng mô hình Naive Bayes và quy tắc phá hòa trên, lần lượt giữ một tín hiệu. Hàng cuối bỏ đồng thời tiêu đề và arXiv ID để đo khả năng xếp hạng khi chỉ còn thông tin thư mục.

| Tín hiệu giữ lại | MRR@5 valid | Hạng 1 / 164 | MRR@5 test | Hạng 1 / 143 |
|---|---:|---:|---:|---:|
| Tiêu đề | 1,0000 | 164 | 1,0000 | 143 |
| Tác giả | 0,9695 | 158 | 0,9720 | 139 |
| Năm | 0,2080 | 18 | 0,2897 | 24 |
| arXiv ID | 0,2806 | 42 | 0,2548 | 31 |
| Tác giả và năm | 0,9738 | 158 | 0,9685 | 138 |

Tác giả là tín hiệu mạnh thứ hai khi đứng riêng. Thêm năm giúp tăng nhẹ MRR trên valid nhưng giảm nhẹ trên test. Với arXiv ID, 39/164 entry valid có mã khớp đích. Ở 125 entry còn lại, mọi ứng viên hòa điểm khi chỉ dùng ID; sắp theo mã tình cờ đưa thêm 3 đích lên đầu. Vì vậy số hạng 1 (42) và số ID khớp (39) đo hai việc khác nhau.

### Entry gán tay có đích và không có arXiv ID tường minh

Lọc entry mà bộ trích ID của `strict-id` trả về tập rỗng khi đọc bốn trường `url`, `journal`, `doi` và `title`. Điều kiện này được kiểm tra trước khi so với mã của đích. Có 125/164 entry valid và 116/143 entry test thỏa điều kiện. Mỗi hàng dùng cùng các entry và cùng danh sách ứng viên.

| Mô hình | Biến thể | MRR@5 valid | Hạng 1 / 125 | MRR@5 test | Hạng 1 / 116 |
|---|---|---:|---:|---:|---:|
| Naive Bayes | `strict-id` | 1,0000 | 125 | 1,0000 | 116 |
| Naive Bayes | `title` | 1,0000 | 125 | 1,0000 | 116 |
| Naive Bayes | `authors` | 1,0000 | 125 | 1,0000 | 116 |
| Logistic Regression | `authors` | 1,0000 | 125 | 1,0000 | 116 |

Bốn cấu hình hòa cả trên valid lẫn test. Biến thể `title` thêm containment trên char 3-gram vào `strict-id`. Biến thể `authors` còn dùng họ thay cho tập từ của tên, tính containment trên tập họ và kiểm tra họ tác giả đầu. Trên tập con này, `strict-id` đã đưa mọi đích lên hạng 1 nên các đặc trưng bổ sung không cải thiện được MRR@5.

S2ORC (§2.6) ghép tiêu đề bằng trung bình điều hòa của Jaccard và containment, cả hai tính trên tập char 3-gram. Trong M3, Jaccard trên từ và containment trên char 3-gram là hai đầu vào riêng của biến thể `title`. Với tên tác giả, S2AND (JCDL 2021) là nguồn tham khảo về đối chiếu họ và chữ cái đầu. S2AND đánh giá phân biệt danh tính tác giả bằng B³ F1, còn bảng trên đo thứ hạng Reference bằng MRR@5. [S2ORC, mục 2.6](https://arxiv.org/pdf/1911.02782#page=4) · [S2AND](https://arxiv.org/abs/2103.07534).

### Mô phỏng lỗi tiêu đề trên valid

Giữ nguyên 164 entry tay có đích, các Reference, mô hình đã học và tín hiệu ID, tác giả, năm. Mỗi hàng thay đổi riêng tiêu đề BibTeX. Hàng cắt phụ đề giữ nguyên tiêu đề không có dấu hai chấm. Hàng nửa đầu làm tròn lên khi số từ lẻ. Hàng lỗi gõ hoán đổi ký tự thứ hai và thứ ba trong mỗi từ dài ít nhất bốn ký tự.

| Tiêu đề dùng để chấm | MRR@5 `strict-id` | Hạng 1 / 164 | MRR@5 `title` | Hạng 1 / 164 |
|---|---:|---:|---:|---:|
| Gốc | 1,0000 | 164 | 1,0000 | 164 |
| Cắt từ dấu hai chấm đầu tiên | 0,9970 | 163 | 1,0000 | 164 |
| Giữ nửa đầu số từ | 1,0000 | 164 | 1,0000 | 164 |
| Hoán đổi ký tự | 0,9878 | 161 | 0,9909 | 162 |

Thêm containment trên char 3-gram đưa thêm một đích lên hạng 1 trong mỗi phép mô phỏng cắt phụ đề và lỗi gõ. Hai biến thể hòa khi chỉ giữ nửa đầu số từ. Kết quả mô tả độ nhạy với ba phép biến đổi đã định trước; tần suất lỗi khi parse thật chưa được đo ở đây.

### Một đích đứng hạng 2 trong train

Trong pool tay của train, tổng điểm nghịch đảo là 572,5 cho 573 đích. Riêng entry `Font:1999` của Publication `2409.12359` trích bài về bồi tụ lên hố đen **Kerr**. Đích đúng `astro-ph/9810344` đứng sau bài về hố đen **Schwarzschild** (`astro-ph/9804254`). Cả hai ứng viên có cùng bốn mức đặc trưng `(2, 1, −1, −1)` theo thứ tự tiêu đề, tác giả, năm và ID. Các mức rời rạc đã gộp hai tiêu đề gần giống nhau. Năm của hai Reference bị thiếu và entry không có ID tường minh. Hai điểm bằng nhau, nên mã `astro-ph/9804254` đứng trước theo quy tắc phá hòa.

## MRR@5 chính thức

Entry có đích ở hạng r ≤ 5 đóng góp 1/r, ngoài top 5 đóng góp 0. MRR chính chia tổng điểm cho số entry có đích. MRR phụ giữ nguyên tử số và thêm nhãn tay rỗng vào mẫu số. Mỗi tập valid/test gồm một Publication tay và một Publication auto từ mỗi Range.

| Tập | Entry | Đích tay ở hạng 1 | Đích auto ở hạng 1 | MRR@5 có đích | Gồm nhãn tay rỗng |
|---|---:|---:|---:|---:|---:|
| Valid | 435 | 164/164 | 88/88 | 252/252 = 1,0000 | 252/320 = 0,7875 |
| Test | 450 | 143/143 | 84/84 | 227/227 = 1,0000 | 227/310 = 0,7323 |

Trên test, 83 nhãn tay rỗng đóng góp 0 vào chỉ số phụ. Đối chiếu từng entry rỗng với danh sách Reference của bài nguồn ([#97](https://github.com/hcmus-arxiv-reference/arxiv-reference-matching/issues/97), CSV phân loại đính kèm ở đó):

| Lý do không có đích | Entry | Tỷ lệ |
|---|---:|---:|
| Công trình nghiên cứu không có trong danh sách Reference của bài | 60 | 72,3% |
| Có ghi arXiv ID trong entry nhưng ID đó không có trong danh sách Reference | 10 | 12,0% |
| Sách hoặc tài liệu khác (không có arXiv ID) | 12 | 14,5% |
| Chưa đủ bằng chứng | 1 | 1,2% |

Như vậy 70/83 entry rỗng (84,3%) trích một công trình nghiên cứu mà Semantic Scholar không trả về cho bài đó, kể cả 10 trường hợp đã ghi rõ arXiv ID. Ví dụ, entry `openai2024gpt4technicalreport` ghi `2303.08774` nhưng mã này không nằm trong 24 Reference của bài `2409.12969`. 140 entry auto rỗng nằm ngoài cả hai mẫu số. Điểm chính đo khả năng đưa một đích đã biết lên đầu danh sách; khả năng phát hiện entry không có đích cần một phép đánh giá khác.

Riêng pool tay, mọi đích đã biết đều đứng đầu. Khi tính cả nhãn tay rỗng, trần MRR@5 chính là tỷ lệ entry có đích: valid 164/232 = 0,7069 và test 143/226 = 0,6327. Bảng `references` chỉ giữ Reference có arXiv ID. Với mỗi nhãn rỗng, tập ứng viên không chứa đích theo phiếu gán, nên ngay cả thứ hạng tối ưu cũng chỉ đóng góp 0. Bảng phía trên tính thêm các đích auto nên có mẫu số lớn hơn.

## Benchmark ngoài (DBLP-Scholar)

Trên dữ liệu của nhóm, các cấu hình đầy đủ đều đạt MRR@5 = 1,0000 nên khó quan sát đóng góp riêng lẻ của từng tín hiệu. Để bổ sung cho phần phân tích đặc trưng, nhóm chạy lại nguyên bộ đặc trưng và mô hình trong `scripts/m3_rank.py` trên benchmark công khai **DBLP-Scholar** (nhóm CSDL Đại học Leipzig, giấy phép **CC BY 4.0**, trích dẫn Köpcke, Thor, Rahm, *Evaluation of entity resolution approaches on real-world match problems*, VLDB 2010; nguồn: <https://dbs.uni-leipzig.de/research/projects/benchmark-datasets-for-entity-resolution>). Đây là phân tích bổ sung, không thay thế MRR@5 chính thức trên tập test của nhóm.

**Khung bài toán.** Bộ dữ liệu gồm 2.616 bản ghi DBLP, 64.263 bản ghi Scholar và 5.347 cặp khớp chuẩn (2.408 bản ghi DBLP có ít nhất một đích). Mỗi bản ghi DBLP đóng vai trò một BibTeX entry; tập ứng viên là top `K = 40` bản ghi Scholar chia sẻ nhiều token tiêu đề nhất sau khi bỏ token xuất hiện ở trên 2% bản ghi Scholar (độ phủ blocking đạt 99,83%, trung bình 39,8 ứng viên/entry). Các bản ghi DBLP được chia tất định theo seed `20261120` theo tỷ lệ 60/20/20 (train/valid/test), cho 481 truy vấn valid có đích và 484 truy vấn test có đích (483 được phủ bởi blocking). Khi ablation, tín hiệu bị bỏ được đặt cố định về `-1` ở mọi ứng viên.

| Cấu hình | MRR@5 valid (`n = 481`) | **MRR@5 test toàn bộ (`n = 484`)** | MRR@5 test phủ (`n = 483`) |
|---|---:|---:|---:|
| Đầy đủ (`strict-id`, Naive Bayes) | 0,988 | 0,988 | 0,990 |
| `title` (+ containment char 3-gram) | 0,993 | 0,990 | 0,992 |
| `authors` (+ họ, tác giả đầu, Naive Bayes) | 0,988 | 0,988 | 0,990 |
| `authors`, Logistic Regression | 0,990 | 0,986 | 0,988 |
| Chỉ tiêu đề | 0,971 | 0,969 | 0,971 |
| Chỉ containment char 3-gram | 0,948 | 0,945 | 0,947 |
| Chỉ tác giả | 0,831 | 0,847 | 0,848 |
| Chỉ năm | 0,572 | 0,571 | 0,572 |
| Bỏ tiêu đề | 0,922 | 0,926 | 0,928 |
| Bỏ tác giả | 0,979 | 0,984 | 0,986 |
| Bỏ năm | 0,984 | 0,983 | 0,985 |

Cột test chính tính cả truy vấn có đích nằm ngoài top 40. Truy vấn này đóng góp 0. Cột test phủ chỉ tính 483 truy vấn có ít nhất một đích trong tập ứng viên.

**Giới hạn.** (1) Tập ứng viên đã được lọc theo token tiêu đề, nên các dòng *chỉ tác giả* và *chỉ năm* chỉ đo khả năng phân biệt trong nhóm ứng viên vốn đã giống tiêu đề chứ không phải trên toàn kho 64.263 bản ghi. (2) Chênh lệch giữa các cấu hình đầy đủ hàng đầu tương đương khoảng 1/484 truy vấn và không có ý nghĩa thống kê.

**Tái lập.** Chạy từ gốc repo (tự tải tệp zip, kiểm SHA-256, giải nén vào `data/external/dblp-scholar/` và xuất `results.json`):

```bash
python -m scripts.m3_external_benchmark --out data/external/m3-dblp-scholar-out
```

## Tái lập

Từ gốc repo, chạy hai lệnh `m3_rank` để tái lập kết quả chính thức trên valid và test. Lệnh `m3_ablation` tái lập các bảng phân tích cho poster. Cả ba lệnh dùng cùng snapshot công khai và tệp nhãn auto, không cần token HF.

```bash
python -m scripts.m3_rank --public --revision e95f8ae0bedc932ab1732883f6cb9856ff2e02b2 --auto-file m3-group-20261201-213113.csv --model naive-bayes --variant strict-id --out data/m3-valid-e95f8ae
python -m scripts.m3_rank --public --revision e95f8ae0bedc932ab1732883f6cb9856ff2e02b2 --auto-file m3-group-20261201-213113.csv --model naive-bayes --variant strict-id --final --out data/m3-final-e95f8ae
python -m scripts.m3_ablation --public --revision e95f8ae0bedc932ab1732883f6cb9856ff2e02b2 --auto-file m3-group-20261201-213113.csv --final --out data/m3-poster-e95f8ae
```

Lệnh thứ ba in các bảng và lưu kết quả vào `metrics.json`, gồm SHA đầy đủ của snapshot HF, tên CSV auto, điểm chính thức trong `official`, số đếm tín hiệu valid, ablation, tập con thiếu ID, lỗi train và mô phỏng tiêu đề. Khi chốt lượt mới, thay cả revision, CSV auto và thư mục đầu ra. Chỉ dùng `--final` sau khi đã chốt mô hình.

Kết quả xếp hạng gồm `metrics.json` và 5 file `tables/<member>/predictions.parquet`, tổng 123.812 dòng. Mỗi dòng ghi khóa entry, partition, ground truth và tối đa năm ứng viên. SHA của 5 file được bàn giao trong #87. [Bàn giao lượt #87](https://github.com/hcmus-arxiv-reference/arxiv-reference-matching/issues/87#issuecomment-7316578258) · [Bảng predictions công khai của lượt #87 (123.812 dòng)](https://huggingface.co/datasets/hcmus-arxiv-reference/arxiv_reference_matching_dataset/tree/e95f8ae0bedc932ab1732883f6cb9856ff2e02b2/data/predictions).
