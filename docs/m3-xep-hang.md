# Xếp hạng Reference và đánh giá M3

Với mỗi BibTeX entry, mô hình xếp hạng các Reference thuộc cùng Publication. Khóa của truy vấn là `(arxiv_id, citation_key)`. Xem [quy ước nhãn và chia tập](m3-gan-nhan.md).

## Vì sao chọn bốn tín hiệu?

Trên 5 Publication gán tay của Liệu, phương pháp đối chứng chỉ dùng tiêu đề đưa 151/156 đích lên hạng 1. Một đích đứng hạng 2, một đứng hạng 4 và ba nằm ngoài top 5. Cả năm trường hợp đều thuộc bài `2410.11155`. Nếu tính cả 79 entry rỗng, MRR@5 của phép thử này là (151 + 1/2 + 1/4) / 235 = 0,6457. Mẫu này giải thích việc thử thêm tín hiệu nhận dạng và thư mục. Nó có tập bài và mẫu số riêng.

Trên valid chính thức có 164 cặp đúng gán tay và 88 cặp đúng gán tự động. Bảng sau đếm các cặp đúng thỏa từng điều kiện, nên một cặp có thể xuất hiện ở nhiều dòng.

| Tín hiệu | Cách tính và lý do sử dụng | Tay / 164 | Auto / 88 |
|---|---|---:|---:|
| Tiêu đề | Jaccard trên tập từ sau khi chuẩn hóa Unicode, bỏ dấu và chuyển chữ thường. Đếm các cặp có Jaccard ≥ 0,8 để đo mức trùng nội dung. | 163 | 88 |
| Tác giả | Jaccard trên tập từ trong danh sách tên. Trùng tác giả giúp phân biệt công trình có tiêu đề gần nhau. Ngưỡng đếm cũng là 0,8. | 47 | 40 |
| Năm | Lấy trị tuyệt đối của hiệu giữa năm BibTeX và năm nộp arXiv. Đếm độ lệch 0 hoặc 1 năm để bao quát chênh lệch giữa preprint và bản xuất bản. | 87 | 40 |
| arXiv ID | Tìm mã có tiền tố arXiv, URL abs/pdf hoặc DOI arXiv trong URL, journal, DOI và title. Bỏ hậu tố version rồi so với mã ứng viên. Đếm số mã khớp chính xác. | 39 | 15 |

Trong Naive Bayes, Jaccard được mã hóa bằng phần nguyên của 5 × Jaccard, độ lệch năm từ 2 trở lên gộp chung, và giá trị thiếu có mức riêng. Ngưỡng 0,8 trong bảng chỉ dùng để mô tả dữ liệu. Nhãn tự động cũng dùng tiêu đề và ID, nên nhóm nhãn tay là căn cứ độc lập hơn để đọc kết quả.

## Huấn luyện và chọn mô hình

Tách theo Publication. Trong train, ghép từng entry với từng Reference của cùng bài. Cặp trùng đích là mẫu dương. Nhãn auto rỗng nhưng chắc chắn tạo mẫu âm, nhãn auto chưa chắc và entry ngoài phiếu tay được bỏ qua. Naive Bayes cộng log tỉ số xác suất của từng mức đặc trưng giữa hai lớp, với làm trơn cộng một. Sắp điểm giảm dần, nếu hòa thì sắp theo mã Reference, lấy tối đa 5 ứng viên.

Trên cùng valid, bốn biến thể Naive Bayes (baseline, strict-id, thêm char 3-gram tiêu đề, thêm họ tác giả) và Logistic Regression trên bộ đặc trưng cuối đều đạt MRR@5 1,0000, kể cả riêng nhóm nhãn tay. Chọn Naive Bayes strict-id theo thứ tự ưu tiên khi hòa. Regex có tiền tố hạn chế nhận nhầm chuỗi số trong DOI hoặc số trang. Sau khi chốt cấu hình mới chấm test một lần. Lượt chính thức sử dụng bốn tín hiệu trên. Phần đặc trưng ngữ cảnh từ hierarchy được theo dõi riêng tại [issue #69](https://github.com/hcmus-arxiv-reference/arxiv-reference-matching/issues/69).

## MRR@5 chính thức

Entry có đích ở hạng r ≤ 5 đóng góp 1/r, ngoài top 5 đóng góp 0. MRR chính chia tổng điểm cho số entry có đích. MRR phụ giữ nguyên tử số và thêm nhãn tay rỗng vào mẫu số. Mỗi tập valid/test gồm một Publication tay và một Publication auto từ mỗi Range.

| Tập | Entry | Đích tay ở hạng 1 | Đích auto ở hạng 1 | MRR@5 có đích | Gồm nhãn tay rỗng |
|---|---:|---:|---:|---:|---:|
| Valid | 435 | 164/164 | 88/88 | 252/252 = 1,0000 | 252/320 = 0,7875 |
| Test | 450 | 143/143 | 84/84 | 227/227 = 1,0000 | 227/310 = 0,7323 |

Trên test, 83 nhãn tay rỗng đóng góp 0 vào chỉ số phụ. 140 entry auto rỗng nằm ngoài cả hai mẫu số. Điểm chính đo khả năng đưa một đích đã biết lên đầu danh sách; khả năng phát hiện entry không có đích cần một phép đánh giá khác.

## Tái lập

Từ gốc repo ở commit `61367e9`, dùng tài khoản có quyền đọc dataset private và cấu hình HF của nhóm. Hai lệnh dưới chạy cấu hình đã chọn vào hai thư mục đầu ra mới.

```bash
python -m scripts.m3_rank --hf --revision e4f0cdc06673067e911b09f17b5f6923caa7deb6 --auto-file m3-group-20261127-150330.csv --model naive-bayes --variant strict-id --out data/m3-valid
python -m scripts.m3_rank --hf --revision e4f0cdc06673067e911b09f17b5f6923caa7deb6 --auto-file m3-group-20261127-150330.csv --model naive-bayes --variant strict-id --final --out data/m3-final
```

Kết quả gồm `metrics.json` và 5 file `tables/<member>/predictions.parquet`, tổng 123.660 dòng. Mỗi dòng ghi khóa entry, partition, ground truth và tối đa năm ứng viên. [Kết quả và so sánh trên PR #89](https://github.com/hcmus-arxiv-reference/arxiv-reference-matching/pull/89) · [Commit HF chứa predictions](https://huggingface.co/datasets/hcmus-arxiv-reference/arXiv-reference-matching/commit/9b75167af7faafa1069be672e57c1f0e5d48d34e).
