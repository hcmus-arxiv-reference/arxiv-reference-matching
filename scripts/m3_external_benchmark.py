"""Benchmark ngoài cho ranker M3 (scripts/m3_rank.py) trên bộ dữ liệu DBLP-Scholar.

Nguồn dữ liệu:
- Nhóm CSDL Đại học Leipzig:
  https://dbs.uni-leipzig.de/research/projects/benchmark-datasets-for-entity-resolution
- Tệp tải về: https://dbs.uni-leipzig.de/files/datasets/DBLP-Scholar.zip
- Giấy phép: CC BY 4.0
- Trích dẫn: H. Köpcke, A. Thor, E. Rahm, "Evaluation of entity resolution approaches
  on real-world match problems", Proc. VLDB Endow. 3(1-2), 484-493 (2010).

Khung bài toán (tương tự M3):
- Mỗi bản ghi DBLP đóng vai trò một BibTeX entry; tập ứng viên là K bản ghi Scholar
  có nhiều token tiêu đề chung nhất (bỏ token xuất hiện ở > 2% bản ghi Scholar).
- Chia bản ghi DBLP theo seed tất định thành 60/20/20 (train/valid/test); học trên
  tập train và tính MRR@5 trên valid/test.
- Dùng trực tiếp prepare, features, fit, tokens của scripts/m3_rank.py; ablation đặt
  tín hiệu bị bỏ về -1 (hằng trên mọi ứng viên nên không đổi thứ tự xếp hạng).

Cách chạy:
    python -m scripts.m3_external_benchmark --out data/external/m3-dblp-scholar-out
"""
import argparse
import csv
import hashlib
import json
import random
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from scripts.m3_rank import features, fit, prepare, tokens

DATASET_URL = "https://dbs.uni-leipzig.de/research/projects/benchmark-datasets-for-entity-resolution"
ZIP_URL = "https://dbs.uni-leipzig.de/files/datasets/DBLP-Scholar.zip"
ZIP_SHA256 = "80b9ddbe89d6b78ab583f801e86a8c451e94dbf1a57ba88dfbd180245cff138b"
DATASET_LICENSE = "CC BY 4.0"
DATASET_CITATION = (
    "Köpcke, Thor, Rahm (VLDB 2010), "
    "Evaluation of entity resolution approaches on real-world match problems"
)
REQUIRED_FILES = ("DBLP1.csv", "Scholar.csv", "DBLP-Scholar_perfectMapping.csv")

DEFAULT_DATA_DIR = Path("data/external/dblp-scholar")
DEFAULT_K = 40
DEFAULT_SEED = 20261120
DEFAULT_DF_RATIO = 0.02

FEATURE_NAMES = ("title", "authors", "year", "id", "grams", "authors_cont", "first")
ALL_FEATURES = frozenset(FEATURE_NAMES)

RUNS = (
    ("strict-id", "naive-bayes", ALL_FEATURES, "đầy đủ (strict-id)"),
    ("title", "naive-bayes", ALL_FEATURES, "title (+containment char 3-gram)"),
    ("authors", "naive-bayes", ALL_FEATURES, "authors (+họ, tác giả đầu)"),
    ("authors", "logistic", ALL_FEATURES, "authors, Logistic"),
    ("strict-id", "naive-bayes", frozenset({"title"}), "chỉ tiêu đề"),
    ("strict-id", "naive-bayes", frozenset({"authors"}), "chỉ tác giả"),
    ("strict-id", "naive-bayes", frozenset({"year"}), "chỉ năm"),
    ("strict-id", "naive-bayes", ALL_FEATURES - {"title"}, "bỏ tiêu đề"),
    ("strict-id", "naive-bayes", ALL_FEATURES - {"authors"}, "bỏ tác giả"),
    ("strict-id", "naive-bayes", ALL_FEATURES - {"year"}, "bỏ năm"),
    ("title", "naive-bayes", frozenset({"grams"}), "chỉ containment char 3-gram"),
)


def sha256_file(path: Path) -> str:
    """Tính mã băm SHA-256 dạng hex của một tệp."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Path, expected: str = ZIP_SHA256) -> None:
    """Kiểm tra SHA-256 của tệp zip; báo lỗi nếu không khớp."""
    actual = sha256_file(path)
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {path}: expected {expected}, got {actual}")


def extract_dataset(zip_path: Path, dest_dir: Path, expected_sha256: str = ZIP_SHA256) -> Path:
    """Kiểm SHA-256 rồi giải nén 3 tệp CSV DBLP-Scholar vào dest_dir."""
    verify_sha256(zip_path, expected_sha256)
    dest_dir.mkdir(parents=True, exist_ok=True)
    needed = set(REQUIRED_FILES)
    extracted = set()
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = Path(info.filename).name
            if name in needed:
                with archive.open(info) as src, (dest_dir / name).open("wb") as dst:
                    dst.write(src.read())
                extracted.add(name)
    missing = sorted(needed - extracted)
    if missing:
        raise ValueError(f"Missing files in {zip_path}: {', '.join(missing)}")
    return dest_dir


def download_and_extract(
    data_dir: Path,
    *,
    url: str = ZIP_URL,
    expected_sha256: str = ZIP_SHA256,
    timeout: int = 60,
) -> Path:
    """Tải DBLP-Scholar.zip vào data_dir (nếu chưa có), kiểm SHA-256 và giải nén."""
    data_dir.mkdir(parents=True, exist_ok=True)
    zip_path = data_dir / "DBLP-Scholar.zip"
    if not zip_path.exists():
        tmp_path = data_dir / "DBLP-Scholar.zip.part"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "arxiv-reference-matching-m3-benchmark/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp, tmp_path.open("wb") as out:
                for chunk in iter(lambda: resp.read(1 << 20), b""):
                    out.write(chunk)
            verify_sha256(tmp_path, expected_sha256)
            tmp_path.replace(zip_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
    else:
        verify_sha256(zip_path, expected_sha256)

    if not all((data_dir / name).exists() for name in REQUIRED_FILES):
        extract_dataset(zip_path, data_dir, expected_sha256)
    return data_dir


def read_csv(path: Path) -> list[dict[str, str]]:
    """Đọc CSV chịu được BOM (Scholar.csv) và byte không phải UTF-8 (DBLP1.csv)."""
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as stream:
        return list(csv.DictReader(stream))


def parse_authors(text: str | None) -> list[str]:
    return [author.strip() for author in (text or "").split(",") if author.strip()]


def load_dataset(raw_dir: Path):
    """Đọc DBLP1, Scholar và bảng ánh xạ chuẩn từ thư mục đã giải nén."""
    dblp = read_csv(raw_dir / "DBLP1.csv")
    scholar = read_csv(raw_dir / "Scholar.csv")
    gold: dict[str, set[str]] = defaultdict(set)
    for row in read_csv(raw_dir / "DBLP-Scholar_perfectMapping.csv"):
        gold[row["idDBLP"]].add(row["idScholar"])

    entries = {
        row["id"]: {
            "title": row["title"],
            "authors": parse_authors(row["authors"]),
            "year": row["year"],
        }
        for row in dblp
    }
    refs = {
        row["id"]: {
            "ref_title": row["title"],
            "ref_authors": parse_authors(row["authors"]),
            "ref_submission_date": row["year"],
        }
        for row in scholar
    }
    return entries, refs, gold


def build_candidates(entries: dict, refs: dict, *, k: int = DEFAULT_K, df_ratio: float = DEFAULT_DF_RATIO):
    """Blocking bằng inverted index trên token tiêu đề, bỏ token quá phổ biến."""
    index: dict[str, list[str]] = defaultdict(list)
    for sid, ref in refs.items():
        for token in tokens(ref["ref_title"]):
            index[token].append(sid)
    df_cut = len(refs) * df_ratio
    cands: dict[str, list[str]] = {}
    for did, entry in entries.items():
        score: Counter[str] = Counter()
        for token in tokens(entry["title"]):
            posting = index.get(token, [])
            if len(posting) <= df_cut:
                score.update(posting)
        cands[did] = [sid for sid, _ in sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]
    return cands


def split_entries(entry_ids, *, seed: int = DEFAULT_SEED):
    """Chia danh sách ID DBLP tất định thành 60/20/20 (train/valid/test)."""
    ids = sorted(entry_ids)
    random.Random(seed).shuffle(ids)
    n = len(ids)
    part = {
        did: ("train" if i < 0.6 * n else "valid" if i < 0.8 * n else "test")
        for i, did in enumerate(ids)
    }
    return ids, part


def compute_vectors(entries, refs, cands, ids, variant, keep):
    """Tính vector đặc trưng và che tín hiệu ngoài tập keep về -1."""
    prep_e = {did: prepare(entry, variant) for did, entry in entries.items()}
    prep_r = {}
    out = {}
    for did in ids:
        rows = []
        for sid in cands[did]:
            if sid not in prep_r:
                prep_r[sid] = prepare(refs[sid], variant, reference=True)
            vec = features(prep_e[did], prep_r[sid], sid, variant)
            vec = tuple(val if FEATURE_NAMES[j] in keep else -1 for j, val in enumerate(vec))
            rows.append((sid, vec))
        out[did] = rows
    return out


def score_split(vec, cands, gold, ids, part, score_fn, split: str) -> dict:
    """Tính MRR@5 trên tập split (cả mẫu số phủ bởi blocking và toàn bộ truy vấn có đích)."""
    rr_cov = 0.0
    rr_all = 0.0
    n_cov = 0
    n_all = 0
    for did in ids:
        if part[did] != split or not gold[did]:
            continue
        ranked = sorted(vec[did], key=lambda sv: (-score_fn(sv[1]), sv[0]))[:5]
        rr = next((1.0 / (i + 1) for i, (sid, _) in enumerate(ranked) if sid in gold[did]), 0.0)
        n_all += 1
        rr_all += rr
        if gold[did] & set(cands[did]):
            n_cov += 1
            rr_cov += rr
    return {
        "mrr_covered": round(rr_cov / n_cov, 4) if n_cov else None,
        "n_covered": n_cov,
        "mrr_all_with_match": round(rr_all / n_all, 4) if n_all else None,
        "n_with_match": n_all,
    }


def evaluate_run(entries, refs, cands, gold, ids, part, variant, model, keep, splits=("valid", "test")):
    """Huấn luyện trên train của một cấu hình và đánh giá MRR@5 trên các tập splits."""
    vec = compute_vectors(entries, refs, cands, ids, variant, keep)
    hist = [Counter(), Counter()]
    for did in ids:
        if part[did] == "train":
            for sid, v in vec[did]:
                hist[int(sid in gold[did])][v] += 1
    score_fn = fit(hist, model)
    return {split: score_split(vec, cands, gold, ids, part, score_fn, split) for split in splits}


def run_benchmark(
    raw_dir: Path,
    out_dir: Path,
    *,
    k: int = DEFAULT_K,
    seed: int = DEFAULT_SEED,
    df_ratio: float = DEFAULT_DF_RATIO,
    runs=RUNS,
    emit_json: bool = True,
) -> dict:
    """Chạy toàn bộ benchmark ablation trên thư mục CSV, in JSON và ghi results.json."""
    entries, refs, gold = load_dataset(raw_dir)
    cands = build_candidates(entries, refs, k=k, df_ratio=df_ratio)
    ids, part = split_entries(entries.keys(), seed=seed)

    with_gold = [did for did in ids if gold[did]]
    covered = [did for did in with_gold if gold[did] & set(cands[did])]
    summary = {
        "dblp": len(entries),
        "scholar": len(refs),
        "matches": sum(map(len, gold.values())),
        "dblp_with_match": len(with_gold),
        "K": k,
        "blocking_recall": round(len(covered) / len(with_gold), 4) if with_gold else None,
        "mean_candidates": round(sum(map(len, cands.values())) / len(ids), 1) if ids else 0.0,
    }
    if emit_json:
        print(json.dumps(summary, ensure_ascii=False))

    results = []
    for variant, model, keep, label in runs:
        split_metrics = evaluate_run(entries, refs, cands, gold, ids, part, variant, model, keep)
        for split in ("valid", "test"):
            row = {"config": label, "split": split, **split_metrics[split]}
            results.append(row)
            if emit_json:
                print(json.dumps(row, ensure_ascii=False))

    payload = {
        "dataset": {
            "name": "DBLP-Scholar",
            "source_url": DATASET_URL,
            "zip_url": ZIP_URL,
            "sha256": ZIP_SHA256,
            "license": DATASET_LICENSE,
            "citation": DATASET_CITATION,
        },
        "params": {"k": k, "seed": seed, "df_ratio": df_ratio},
        "summary": summary,
        "results": results,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Thư mục ghi results.json")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"Thư mục tải và giải nén DBLP-Scholar (mặc định: {DEFAULT_DATA_DIR})",
    )
    parser.add_argument(
        "--source",
        type=Path,
        help="Dùng thư mục đã có sẵn 3 tệp CSV (bỏ qua bước tải mạng)",
    )
    parser.add_argument("--k", type=int, default=DEFAULT_K, help="Số ứng viên top-K từ blocking")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Seed chia tập 60/20/20")
    parser.add_argument(
        "--df-ratio",
        type=float,
        default=DEFAULT_DF_RATIO,
        help="Ngưỡng document frequency tối đa của token tiêu đề khi blocking",
    )
    args = parser.parse_args(argv)
    if args.k <= 0:
        parser.error("--k phải lớn hơn 0")
    raw_dir = args.source if args.source is not None else download_and_extract(args.data_dir)
    run_benchmark(raw_dir, args.out, k=args.k, seed=args.seed, df_ratio=args.df_ratio)


if __name__ == "__main__":
    main()
