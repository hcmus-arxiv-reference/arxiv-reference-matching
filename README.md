# arXiv Reference Matching — Nhóm 3 KHDL24

Đồ án Nhập môn Khoa học Dữ liệu (HCMUS): thu thập bài arXiv, parse nguồn LaTeX
thành cây phân cấp, rồi ghép BibTeX entry với Reference của Semantic Scholar
bằng pipeline học máy.

- [Đề tổng quan](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/)
- [Milestone 1: Crawling](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/crawling/)
- [Milestone 2: Parsing](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/parsing/)
- [Milestone 3: Matching](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/matching/)

Nhóm trưởng: [NTBao-coder](https://github.com/NTBao-coder). Thành viên:
[hohuunghiem](https://github.com/hohuunghiem), [ngochai06](https://github.com/ngochai06),
[nhminh107](https://github.com/nhminh107), [langtucod0n](https://github.com/langtucod0n).
Range của từng người: [`configs/ranges.toml`](configs/ranges.toml).

Báo cáo (Jupyter Book):
<https://hcmus-arxiv-reference.github.io/Jupyter-Notebook-report-for-mile1/>.

## Trạng thái (2026-11-10)

- **M1 – Crawling:** `src/crawl/` là Engine duy nhất trên `main`
  ([ADR 0001](docs/adr/0001-src-crawl-la-khung-duy-nhat.md)); mọi lệnh crawl
  (`src.milestone1_crawler`, `scripts.crawl_range`, `scripts.crawl`) đều chạy `CrawlPipeline`.
  Discovery theo lô (`BatchedDiscovery`) và tải references song song với source là
  đóng góp của Liệu (`langtucod0n`), nay là cách cài đặt mặc định.
  - Range của Bảo (`2508.02872`–`2508.07871`): snapshot 25/10 có 4.941/5.000
    Publication hoàn chỉnh; 59 Publication còn thiếu, phần lớn do arXiv trả HTTP 404. Từ C11 (19/11) Version 404 có bản ghi rỗng:
    chạy bù trên bản sao 59 bài đó cho 59/59 hoàn chỉnh.
  - Benchmark chính thức: mỗi thành viên chạy notebook Colab trên Range của mình ở tag
    `m1-bench-v5` (Range đã chạy với v4 chỉ cần chạy bù v5). Kết quả được chép vào repo báo cáo.
- **M2 – Parsing (cập nhật 24/11):** đã ghép Source, Structure, Leaves,
  Normalize và BibTeX thật, xuất ba bảng bằng `scripts.parse_range`, có dùng sidecar
  bibliography và root đã review (thuật ngữ trong `CONTEXT.md`).
  Bộ mẫu 100 Publication / 148 Version: 95 Publication thành công, độ phủ Version
  95,95%; còn 6 Version lỗi và 5 citation key thiếu entry (key vắng trong `.bib` của
  tác giả). Cả 5 Range (24/11, commit `c813d20`, có chọn file gốc theo ADR 0005):
  22.833/24.977 Publication parse đủ (91,4%). Interface: [m2-interfaces](docs/m2-interfaces.md).
- **M3 – Matching:** xem [phân tích đặc trưng, mô hình và MRR@5 chính thức](docs/m3-xep-hang.md) và [quy ước gán nhãn](docs/m3-gan-nhan.md). Việc còn lại, người phụ trách và hạn nằm trong
  milestone ["Nộp bài 4/12"](https://github.com/hcmus-arxiv-reference/arxiv-reference-matching/milestone/2).
- Tag đã chốt: `m1-crawl-v1` (Engine M1), `m1-bench-v5` (code benchmark Colab;
  `m1-bench-v1` đến `m1-bench-v4` đã thay thế).

## Gán nhãn và chia tập (M3)

[Hướng dẫn gán nhãn M3](docs/m3-gan-nhan.md) mô tả cách tạo phiếu, định dạng CSV,
cách kiểm tra nhãn tay, quy tắc của matcher và cách chia `train`, `valid`, `test`
theo Publication.

## Cài đặt và kiểm thử

Cần **Python 3.12 trở lên** (CI kiểm thử trên 3.12 và 3.13). Dependency nằm trong
`requirements.txt`: `pyarrow`, `python-dotenv`, `huggingface_hub`, `filelock`, `psutil`, `pytest`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest -q
```

Nếu đường dẫn repo chứa dấu `:` (ví dụ `HK1_26:27`), Python không tạo được
virtualenv tại đó. Tạo ở đường dẫn khác, ví dụ `python3 -m venv /tmp/arxiv-venv`,
rồi thay `.venv/bin/python` bằng `/tmp/arxiv-venv/bin/python`.

Copy `.env.example` thành `.env` và điền cấu hình cục bộ (`CONTACT_EMAIL` cho
arXiv; `HF_TOKEN`, `HF_REPO_ID`, `MEMBER_NAME` khi upload). Test không cần token.
Không commit `.env` hoặc dữ liệu.

## Crawl (M1)

```sh
# Chạy toàn Range theo lô, có checkpoint/resume và retry phần thiếu.
.venv/bin/python -m src.milestone1_crawler --data-dir data/crawl-smoke

# Range của một thành viên trong configs/ranges.toml (có thể nhiều Đoạn), hoặc cả nhóm.
.venv/bin/python -m src.milestone1_crawler --member minh --data-dir data/minh
.venv/bin/python -m src.milestone1_crawler --member all --data-dir data/group

# Một vài ID hoặc danh sách ID.
.venv/bin/python -m src.milestone1_crawler --id 2508.02872 --data-dir data/crawl-smoke
.venv/bin/python -m src.make_ids 2508.02872 2508.07871 -o ids.txt
.venv/bin/python -m src.milestone1_crawler --ids-file ids.txt --data-dir data/crawl-smoke

# Crawl một đoạn và upload lên dataset Hugging Face private.
.venv/bin/python -m scripts.check_hf
.venv/bin/python -m scripts.crawl --start 2872 --end 2874 --upload
.venv/bin/python -m scripts.crawl --start 2872 --end 2874 --upload-only
```

Chạy lại cùng lệnh để resume; Version đã xác minh checksum không tải lại. Không
chạy hai crawler cùng lúc trên một thư mục dữ liệu (có file lock). API Python:
`from src.crawl.api import run_crawl`. File thô lên
`raw/<member>/<publication-key>/v<n>/`, bảng lên `tables/<member>/<tên bảng>.parquet`.
Chi tiết: [pipeline crawl](docs/crawl-pipeline.md).

## Benchmark và kiểm tra chất lượng

```sh
.venv/bin/python -m src.benchmark --data-dir data/bench --out stats/runs/run_01 -- \
  .venv/bin/python -m src.milestone1_crawler --ids-file ids.txt --data-dir data/bench
.venv/bin/python -m scripts.validate_crawl --data-dir data/bench \
  --benchmark stats/runs/run_01/benchmark.json
# Thống kê cho báo cáo từ manifests/crawl.jsonl (chỉ đọc, chạy được khi crawler đang ghi).
.venv/bin/python -m src.make_stats --data-dir data/bench --ids-file ids.txt --out stats/m1
```

`done_papers_*` của `src/benchmark.py` đếm Publication `done` theo `src.make_stats` trên
layout `src/crawl/`, và đếm `*/done.json` trên layout standalone. `make_stats` không kiểm
checksum; số đã xác minh lấy từ `scripts.validate_crawl` hoặc `scripts.report_m1`.
Engine ghi mỗi lần thăm một Publication vào `manifests/timings.jsonl` (wall time của
Publication, phần dành cho Discovery); `make_stats` cộng lại thành cột `seconds`,
`discovery_seconds` và các số `avg_seconds_per_paper`, `discovery_seconds_total`.

Benchmark trên Colab CPU (testbed của đề): mở
[`notebooks/colab_m1_selftest.ipynb`](notebooks/colab_m1_selftest.ipynb) bằng
<https://colab.research.google.com/github/hcmus-arxiv-reference/arxiv-reference-matching/blob/main/notebooks/colab_m1_selftest.ipynb>.
`ID_MODE="range"` crawl cả Range của `MEMBER`; `member`/`explicit` để tự kiểm thử trên vài ID.
Notebook clone `REF` (benchmark chính thức dùng SHA hoặc tag đã chốt), chạy pytest, crawl vào
`/content/` qua `src.benchmark` theo từng đoạn `SEGMENT_MINUTES`. Giữa hai đoạn, cả lượt chạy
được nén thành một `.tar.gz` kèm sha256 và thay checkpoint trên Drive; phiên Colab mới đặt
`RESTORE_ARCHIVE` để khôi phục và crawl tiếp. Khi xong: chạy lại với mạng bị chặn kèm assertion,
`make_stats`, `merge_benchmarks`, validator, đếm HTTP 429 và thời gian chờ. `CONTACT_EMAIL`,
`S2_API_KEY` (và `HF_TOKEN`, `HF_REPO_ID` nếu upload) đặt trong Colab Secrets.

Định nghĩa trường và quy trình so sánh giữa các thành viên:
[docs/benchmark](docs/benchmark/README.md).

## Gom source cho M2

```sh
.venv/bin/python -m scripts.assemble_source \
  --source-dir data/crawl-smoke/raw/2508-02872/v1 --output out/2508-02872v1.json
```

Chạy pipeline tích hợp trên bộ mẫu đã tải (dùng Python của môi trường dự án,
hoặc `DL_Env` nếu không có môi trường dự án):

```sh
python -m scripts.parse_range --data-dir data/m2-sample \
  --plan configs/m2-sample-100.json --out-dir data/parse \
  --supplement-dir data/supplement/bao --roots configs/m2-reviewed-roots.json \
  --metrics metrics/export.json
```

Chạy toàn Range: thay `--plan ...` bằng `--member <m>`, `--data-dir` là corpus của Range
và `--supplement-dir data/supplement/<m>`. Sidecar tạo bằng
`python -m scripts.recover_bibtex_sources --all`.

Chạy lại để resume; thêm `--no-resume` để đo từ đầu. Pipeline luôn dùng các gói thật.
Có thể chạy M2 khi crawl còn dở: Version chưa về được ghi `missing`, lần chạy sau chỉ parse lại
Publication có đầu vào đổi.

`--workers N` parse song song theo Publication (`0` là dùng mọi CPU); bảng xuất ra giống hệt bản
tuần tự. Trên Range 5.000 Publication, máy 10 nhân, 8 tiến trình cho thời gian 10,9 phút thay vì
25,4 phút, nhưng RAM tăng thêm khoảng 1,3 GB mỗi tiến trình. Với 2 nhân (Colab) thì gần như không
nhanh hơn, nên giữ mặc định `--workers 1`. Khi gọi `run_batch(..., workers>1)` từ code Python,
đặt lời gọi trong `if __name__ == "__main__":` (macOS và Windows khởi động tiến trình con bằng
`spawn`).
Ba bảng nằm ở `tables/`, log nằm ở `log/versions.jsonl` dưới thư mục output.

## Tài liệu

- [`CONTEXT.md`](CONTEXT.md): thuật ngữ (Publication, Version, Range, Stage, Engine).
- [`docs/adr/`](docs/adr/): quyết định kiến trúc đã chốt.
- Việc còn mở và phân công: GitHub Issues, milestone ["Nộp bài 4/12"](https://github.com/hcmus-arxiv-reference/arxiv-reference-matching/milestone/2).
- Nhánh thành viên (`Hai`, `feat/Minh-crawler`, `feat/nghiem-crawler`) và tag
  `lieu-standalone-final` giữ nguyên làm case study, không merge vào `main`.

## Kiến trúc thư viện M1

- `src/crawl/cli.py`: đọc tham số và khởi tạo Engine.
- `src/crawl/runner.py`: chạy Range, retry và checkpoint.
- `src/crawl/pipeline.py`: điều phối Discovery, Source fetch và References.
- `src/crawl/corpus.py`: đọc metadata/references đã xác minh, không sửa corpus.
- `src/crawl/export.py`: xuất bảng batch và bundle cho publisher.
- `src/common/json_io.py`: ghi checkpoint JSON nguyên tử dùng chung.

Các lệnh cũ vẫn dùng được. Chi tiết tương thích:
[ADR 0003](docs/adr/0003-crawl-library-boundaries.md).

## Xếp hạng Reference và MRR@5 (M3)

Ranker học trên các cặp BibTeX entry–Reference thuộc tập train. Mỗi entry được xếp hạng trong các Reference của chính Publication đó. Dùng revision của dataset **public** chứa cả nhãn và sáu bảng. Lệnh sau tải dữ liệu không cần HF token và chấm cả tập test. Ba alias của phiếu tay đã có sẵn trong `configs/m3-manual-aliases.json`.

```bash
python -m scripts.m3_rank --public --final --out data/m3-public-final
```

Lệnh in mã revision đã dùng. Để tái lập đúng lần chạy đó, thêm `--revision SHA_PUBLIC` với mã vừa in và chọn thư mục đầu ra mới. Nếu revision chứa nhiều CSV trong `labels/auto/`, thêm `--auto-file TEN_FILE.csv` để chọn đúng lần chạy matcher.

Mỗi Range cần có đúng một Publication tay và một Publication tự động trong từng tập valid và test. Mặc định ranker xuất top-5 cho cả ba tập, còn `metrics.json` chỉ chấm train và valid. Sau khi chốt mô hình trên valid, thêm `--final` và chọn thư mục đầu ra mới để chấm test.

Với mỗi entry, RR bằng nghịch đảo của hạng Reference đúng nếu hạng từ 1 đến 5, và bằng 0 nếu đích vắng trong top-5. Hai chỉ số dùng chung tổng RR.

| Chỉ số | Công thức | Entry trong mẫu số |
|---|---|---|
| `mrr_at_5` | ΣRR / `n_with_target` | Nhãn tay hoặc nhãn tự động có đích |
| `mrr_at_5_with_empty` | ΣRR / `n_with_empty` | Tập trên cộng các nhãn tay có đích rỗng |

`by_pool` ghi riêng kết quả tay và tự động. Nhãn tự động dựa trên tiêu đề và ID, cũng là tín hiệu của ranker, nên khi đánh giá khả năng khớp với nhãn độc lập cần xem riêng phần tay. Entry ngoài phiếu tay và nhãn tự động rỗng đều nằm ngoài hai mẫu số. Lúc train, nhãn tự động rỗng có `confidence=sure` tạo mẫu âm, còn `unsure` được bỏ qua.

Để so đặc trưng trên cùng split, chạy lần lượt các biến thể `baseline` (4 tín hiệu ban đầu), `strict-id` (ID có tiền tố), `title` (thêm containment trên char 3-gram), và `authors` (so theo họ, thêm containment và họ tác giả đầu). Dùng `--model logistic --variant authors` để so Logistic Regression với Naive Bayes trên cùng đặc trưng. Mỗi lần chạy dùng một thư mục `--out` mới.
