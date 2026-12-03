"""Dựng dataset Hugging Face để nộp (đề Matching, mục "Final Data Submission").

Gộp bảng của 5 Range thành một dataset với layout đề yêu cầu::

    <out>/README.md                 dataset card, YAML ``configs`` trỏ mỗi bảng tới file của nó
    <out>/data/<bảng>/train-0000i-of-0000n.parquet

Đầu vào là ``<source>/<member>/<bảng>.parquet``, cùng layout với ``tables/<member>/`` trên dataset
private. Thêm ``--from-hf`` để tải layout đó về ``<source>`` trước. Script chỉ ghi cục bộ; việc đẩy
lên dataset public là bước riêng, cần nhóm trưởng đồng ý.

Mỗi bảng được kiểm theo ``src.common.schema`` sau khi gộp. Khóa chính được kiểm trên toàn bảng
(xuyên Range), và các quan hệ giữa bảng được kiểm như sau:

- mọi ``hierarchy.element_id`` và ``parent_id`` có trong ``elements``;
- mọi ``arxiv_id`` của ``references``, ``elements``, ``bibtex`` có trong ``papers``;
- mọi dòng ``predictions`` trỏ tới một dòng ``bibtex``.

Dòng được sắp theo khóa chính, nên cùng đầu vào thì cho cùng file.

Ví dụ::

    python -m scripts.build_hf_dataset --source data/hf-tables --from-hf --out data/hf-public
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from src.common.schema import PRIMARY_KEYS, SCHEMAS, validate

MEMBERS = ("bao", "minh", "nghiem", "hai", "lieu")
# Nhãn Range theo dải arXiv ID (configs/ranges.toml), cùng nhãn với Jupyter Book.
RANGE_LABEL = {"bao": "2508.02872–2508.07871", "minh": "2409.18594–2410.03024",
               "nghiem": "2409.08594–2409.13593", "hai": "2412.08848–2412.13847",
               "lieu": "2410.08025–2410.13024"}
GROUP_DATASET = "https://huggingface.co/datasets/hcmus-arxiv-reference/arxiv_reference_matching_dataset"
TABLES = ("papers", "references", "elements", "hierarchy", "bibtex", "predictions")
# predictions do M3 sinh ra; dataset vẫn dựng được khi chưa có, card ghi rõ bảng còn thiếu.
OPTIONAL = {"predictions"}
SHARD_BYTES = 200 * 1024 * 1024  # theo dung lượng trong bộ nhớ, file Parquet nhỏ hơn nhiều


def load_table(source: Path, name: str, members: tuple[str, ...] = MEMBERS) -> pa.Table | None:
    """Gộp ``<source>/<member>/<name>.parquet`` của các Range; ``None`` nếu không Range nào có."""
    parts = [pq.ParquetFile(path).read() for m in members
             if (path := source / m / f"{name}.parquet").is_file()]
    if not parts:
        return None
    table = pa.concat_tables([p.cast(SCHEMAS[name]) for p in parts])
    return table.sort_by([(column, "ascending") for column in PRIMARY_KEYS[name]])


def _missing(values: pa.ChunkedArray, allowed: pa.ChunkedArray) -> int:
    """Số giá trị khác nhau trong ``values`` không có trong ``allowed``."""
    unique = pc.unique(values)
    return len(unique) - pc.sum(pc.is_in(unique, value_set=pc.unique(allowed))).as_py()


def cross_table_errors(tables: dict[str, pa.Table]) -> list[str]:
    """Lỗi tham chiếu giữa các bảng (validate() của schema chỉ kiểm từng bảng)."""
    errors = []
    papers = tables["papers"]["arxiv_id"]
    for name in ("references", "elements", "bibtex"):
        if (n := _missing(tables[name]["arxiv_id"], papers)):
            errors.append(f"[{name}] {n} arxiv_id không có trong papers")
    ids = tables["elements"]["element_id"]
    for column in ("element_id", "parent_id"):
        if (n := _missing(tables["hierarchy"][column], ids)):
            errors.append(f"[hierarchy] {n} {column} không có trong elements")
    if "predictions" in tables:
        key = lambda t: pc.binary_join_element_wise(t["arxiv_id"], t["citation_key"], "\x1f")
        if (n := _missing(key(tables["predictions"]), key(tables["bibtex"]))):
            errors.append(f"[predictions] {n} (arxiv_id, citation_key) không có trong bibtex")
    return errors


def write_shards(table: pa.Table, directory: Path) -> list[Path]:
    """Ghi bảng thành ``train-0000i-of-0000n.parquet``, mỗi shard khoảng ``SHARD_BYTES``."""
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.parquet"):
        old.unlink()
    # Không tạo shard rỗng: số shard không vượt quá số dòng.
    count = max(1, min(table.num_rows, math.ceil(table.nbytes / SHARD_BYTES)))
    rows = math.ceil(table.num_rows / count) if table.num_rows else 0
    paths = []
    for i in range(count):
        path = directory / f"train-{i:05d}-of-{count:05d}.parquet"
        pq.write_table(table.slice(i * rows, rows), path, compression="zstd")
        paths.append(path)
    return paths


def _size_category(rows: int) -> str:
    """Nhãn ``size_categories`` của Hub theo bảng lớn nhất."""
    for limit, label in ((1_000, "n<1K"), (10_000, "1K<n<10K"), (100_000, "10K<n<100K"),
                         (1_000_000, "100K<n<1M"), (10_000_000, "1M<n<10M")):
        if rows < limit:
            return label
    return "10M<n<100M"


def dataset_card(counts: dict[str, int], members: tuple[str, ...] = MEMBERS) -> str:
    """README.md có YAML ``configs`` (mỗi bảng một config, split ``train``) và mô tả bảng."""
    configs = "".join(
        f"- config_name: {name}\n  data_files:\n  - split: train\n    path: data/{name}/*.parquet\n"
        for name in TABLES if name in counts)
    rows = "\n".join(f"| `{name}` | {counts[name]:,} |".replace(",", ".") if name in counts
                     else f"| `{name}` | chưa có |" for name in TABLES)
    papers = f"{counts.get('papers', 0):,}".replace(",", ".")
    scope = (f"{papers} Publication arXiv thuộc {len(members)} dải ID" if len(members) > 1 else
             f"{papers} Publication arXiv thuộc dải {RANGE_LABEL[members[0]]}, phần do một thành viên "
             f"phụ trách (dataset đầy đủ của nhóm: <{GROUP_DATASET}>)")
    columns = "\n".join(f"- `{name}`: " + ", ".join(f"`{f.name}`" for f in SCHEMAS[name])
                        for name in TABLES)
    label_section = ""
    if set(members) == set(MEMBERS):
        label_section = """

## Nhãn M3

- `labels/manual/{bao,hai,lieu,minh,nghiem}.csv` chứa nhãn tay theo Range.
- `labels/auto/*.csv` chứa một lượt nhãn tự động dùng để tái lập.
- `labels/archived/*.csv` lưu nhãn tay của các bài đã thay.
- `labels/splits.csv` có ba cột `arxiv_id,pool,partition`. Mỗi Publication thuộc
  một pool (`manual` hoặc `auto`) và một tập (`train`, `valid` hoặc `test`).

Mỗi CSV nhãn dùng sáu cột chung `arxiv_id,citation_key,ref_arxiv_id,confidence,labeler,note`.
Nhãn tự động có thể kèm `score`. Cặp `(arxiv_id, citation_key)` định danh entry.
`ref_arxiv_id` rỗng khi chưa gán được Reference cùng Publication. `confidence`
nhận `sure` hoặc `unsure`. Với nhãn tay, `unsure` đánh dấu trường hợp cần xem lại
và có thể đi kèm một đích đề xuất. Với nhãn tự động, `unsure` nghĩa là matcher
thiếu bằng chứng và để đích rỗng.

[Xem quy tắc gán nhãn](https://github.com/hcmus-arxiv-reference/arxiv-reference-matching/blob/main/docs/m3-gan-nhan.md).
"""
    return f"""---
pretty_name: arXiv Reference Matching (HCMUS, nhóm 3 KHDL24)
language:
- en
- vi
size_categories:
- {_size_category(max(counts.values(), default=0))}
configs:
{configs}---

# arXiv Reference Matching

Dữ liệu của đồ án Nhập môn Khoa học Dữ liệu (HCMUS): {scope},
metadata và reference Semantic Scholar có arXiv ID (Milestone 1), mã nguồn LaTeX được parse thành
cây phân cấp và BibTeX entry đã khử trùng lặp (Milestone 2), và kết quả ghép BibTeX entry với
reference (Milestone 3).

Mã nguồn: <https://github.com/hcmus-arxiv-reference/arxiv-reference-matching>.
Báo cáo: <https://hcmus-arxiv-reference.github.io/Jupyter-Notebook-report-for-mile1/>.

## Bảng

| Bảng | Số dòng |
|---|---|
{rows}

Mỗi bảng là một config, đọc bằng `datasets.load_dataset("<repo>", "<bảng>", split="train")`.

Cột:

{columns}

- Ba cột `authors`, `revised_dates`, `ref_authors` là list of strings; mọi cột khác là kiểu nguyên thủy.
- `element_id` có dạng `<publication key>#<kind>-<hash>`; một Element giống hệt nhau giữa các
  Version chỉ có một dòng trong `elements`.
- Một dòng `hierarchy` là một cạnh nút → cha của một Version.
- `bibtex` chỉ giữ entry được trích dẫn trong bài.
{label_section}"""


def build(source: Path, out: Path, members: tuple[str, ...] = MEMBERS) -> dict[str, object]:
    """Gộp, kiểm và ghi dataset; trả số dòng và lỗi. Không ghi gì nếu có lỗi."""
    tables, errors = {}, []
    for name in TABLES:
        table = load_table(source, name, members)
        if table is None:
            if name not in OPTIONAL:
                errors.append(f"[{name}] không có file nào trong {source}")
            continue
        errors += validate(table, name)
        tables[name] = table
    if not errors:
        errors += cross_table_errors(tables)
    counts = {name: t.num_rows for name, t in tables.items()}
    if errors:
        return {"counts": counts, "errors": errors, "files": []}
    files = []
    for name, table in tables.items():
        files += [p.relative_to(out).as_posix() for p in write_shards(table, out / "data" / name)]
    (out / "README.md").write_text(dataset_card(counts, members), encoding="utf-8")
    return {"counts": counts, "errors": [], "files": files}


def download(source: Path, members: tuple[str, ...] = MEMBERS) -> None:
    """Tải ``tables/<member>/<bảng>.parquet`` từ dataset private về ``<source>/<member>/``."""
    from src.common.config import get_settings
    from src.common.hf_io import download_table

    settings = get_settings()
    for member in members:
        for name in TABLES:
            try:
                path = download_table(settings, member, name, source / ".hf")
            except Exception:
                if name in OPTIONAL:
                    continue
                raise
            target = source / member / f"{name}.parquet"
            target.parent.mkdir(parents=True, exist_ok=True)
            Path(path).replace(target)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--source", type=Path, required=True, help="<source>/<member>/<bảng>.parquet")
    parser.add_argument("--out", type=Path, required=True, help="Thư mục dataset sẽ ghi")
    parser.add_argument("--member", choices=MEMBERS, action="append",
                        help="Chỉ lấy Range của thành viên này (lặp lại được); mặc định cả 5 Range")
    parser.add_argument("--from-hf", action="store_true", help="Tải tables/<member>/ từ dataset private trước")
    args = parser.parse_args(argv)
    members = tuple(args.member) if args.member else MEMBERS
    if args.from_hf:
        download(args.source, members)
    report = build(args.source, args.out, members)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
