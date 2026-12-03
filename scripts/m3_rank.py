"""Fit a Reference ranker on train and report MRR on the frozen valid split.

python -m scripts.m3_rank --source data/m3-input --out data/m3-ranked
Source layout: tables/<member>/{bibtex,references}.parquet, labels/splits.csv,
labels/manual/*.csv and labels/auto/*.csv (one active run per Publication).
Use --public to download the public dataset anonymously or --hf for the labelling workspace.
Outputs are local until reviewed. No network writes are performed.
"""
import argparse
import csv
import json
import math
import os
import re
import tempfile
import unicodedata
from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from scripts.m3_auto_match import ID_PATTERN, normalize, surnames
from src.common.config import load_ranges
from src.common.schema import from_records, write_table


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def tokens(value):
    text = unicodedata.normalize("NFKD", str(value or "").casefold())
    return set(re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c))))


DEFAULT_ALIASES = Path(__file__).resolve().parents[1] / "configs/m3-manual-aliases.json"
PUBLIC_REPO = "hcmus-arxiv-reference/arxiv_reference_matching_dataset"
VARIANTS = ("baseline", "strict-id", "title", "authors")
LEGACY_ID = re.compile(r"(?<!\w)(?:\d{4}\.\d{4,5}|[a-zA-Z.-]+/\d{7})(?:v\d+)?(?!\d)")


@dataclass
class Evidence:
    title: set
    authors: set
    year: int | None
    ids: set
    grams: set
    family: set
    first: set


def prepare(row, variant, *, reference=False):
    """Normalize once per entry or candidate before comparing pairs."""
    prefix = "ref_" if reference else ""
    title = row.get(prefix + "title") or ""
    authors = row.get(prefix + "authors") or []
    year = str(row.get("ref_submission_date") or "")[:4] if reference else str(row.get("year"))
    ids = set()
    if not reference:
        source = " ".join(str(row.get(k) or "") for k in ("url", "journal", "doi", "title"))
        pattern = LEGACY_ID if variant == "baseline" else ID_PATTERN
        ids = {re.sub(r"v\d+$", "", rid.casefold()) for rid in pattern.findall(source)}
    normalized = normalize(title) if variant in ("title", "authors") else ""
    return Evidence(tokens(title), tokens(" ".join(authors)), int(year) if year.isdigit() else None,
                    ids, {normalized[i:i+3] for i in range(len(normalized)-2)},
                    surnames(authors) if variant == "authors" else set(),
                    surnames(authors[:1]) if variant == "authors" else set())


def overlap(left, right, *, containment=False):
    if not left or not right:
        return -1
    common = len(left & right)
    size = min(len(left), len(right)) if containment else len(left) + len(right) - common
    return 5 * common // size


def features(entry, ref, rid, variant):
    """Return categorical evidence, with a separate bin for a missing observation."""
    date = min(2, abs(entry.year - ref.year)) if None not in (entry.year, ref.year) else -1
    names = (entry.family, ref.family) if variant == "authors" else (entry.authors, ref.authors)
    result = (overlap(entry.title, ref.title), overlap(*names), date,
              int(rid.casefold() in entry.ids) if entry.ids else -1)
    if variant in ("title", "authors"):
        result += (overlap(entry.grams, ref.grams, containment=True),)
    if variant == "authors":
        result += (overlap(*names, containment=True),
                   int(entry.first == ref.first) if entry.first and ref.first else -1)
    return result


def fit(histograms, model):
    """Aggregate identical training vectors, retaining the exact pair multiplicities."""
    totals = [sum(hist.values()) for hist in histograms]
    if not all(totals):
        raise ValueError("Training requires positive and negative candidate pairs")
    sizes = [7, 7, 4, 3, 7, 7, 3][:len(next(iter(histograms[0])))]
    if model == "logistic":
        from sklearn.linear_model import LogisticRegression

        vectors, labels, weights = [], [], []
        for label, hist in enumerate(histograms):
            for vector, count in hist.items():
                vectors.append(vector)
                labels.append(label)
                weights.append(count)
        model_fit = LogisticRegression(max_iter=1000).fit(vectors, labels, sample_weight=weights)
        coefficients = model_fit.coef_[0].tolist()
        return lru_cache(None)(lambda vector: sum(x * w for x, w in zip(vector, coefficients)))

    counts = [Counter(), Counter()]
    for label, hist in enumerate(histograms):
        for vector, count in hist.items():
            for pair in enumerate(vector):
                counts[label][pair] += count
    weights = {}
    for j, size in enumerate(sizes):
        for value in range(-1, size-1):
            pair = j, value
            weights[pair] = math.log((counts[1][pair]+1)/(totals[1]+size)) - math.log(
                (counts[0][pair]+1)/(totals[0]+size))
    return lru_cache(None)(lambda vector: sum(weights[pair] for pair in enumerate(vector)))


def check_evaluation_split(splits, group_size):
    """Check the agreed Publication counts before an official evaluation."""
    counts = Counter((row["partition"], row["pool"]) for row in splits.values())
    for part in ("valid", "test"):
        for pool in ("manual", "auto"):
            actual = counts[part, pool]
            if actual != group_size:
                raise ValueError(f"{part}/{pool}: expected {group_size} Publications, got {actual}")


def check_range_quotas(splits, owners, group_size):
    """Ensure each Range contributes one manual and one auto Publication per held-out split."""
    members = set(owners.values())
    if len(members) != group_size or owners.keys() != splits.keys():
        raise ValueError("Expected every Publication to have a Range in the M2 tables")
    for member in sorted(members):
        member_split = {pid: row for pid, row in splits.items() if owners[pid] == member}
        try:
            check_evaluation_split(member_split, 1)
        except ValueError as error:
            raise ValueError(f"Invalid evaluation split for Range {member}: {error}") from error


def load_inputs(source, group_size, auto_file, key_maps, variant):
    if key_maps is None:
        key_maps = json.loads(DEFAULT_ALIASES.read_text(encoding="utf-8"))
    splits = {}
    for r in read_csv(source / "labels/splits.csv"):
        pid = r["arxiv_id"]
        if pid in splits or r["partition"] not in {"train","valid","test"} or r["pool"] not in {"auto","manual"}:
            raise ValueError(f"Invalid split: {r}")
        splits[pid] = r
    if group_size is not None:
        check_evaluation_split(splits, group_size)
    gold = {}
    abstentions = set()
    for pool in ("manual", "auto"):
        directory = source / "labels" / pool
        paths = sorted(directory.glob("*.csv"))
        if pool == "auto" and auto_file:
            paths = [directory / auto_file]
        elif pool == "auto" and len(paths) > 1:
            raise ValueError("Multiple automatic runs found. Select the active CSV with --auto-file.")
        for path in paths:
            for r in read_csv(path):
                key = r["arxiv_id"], r["citation_key"]
                if key in gold or splits.get(key[0], {}).get("pool") != pool:
                    raise ValueError(f"Conflicting label or split: {key} in {path}")
                if pool == "auto":
                    confidence = r.get("confidence")
                    if confidence not in {"unsure", "sure"} or (confidence == "unsure" and r["ref_arxiv_id"]):
                        raise ValueError(f"Invalid automatic label: {key}, confidence={confidence}")
                    if confidence == "unsure":
                        abstentions.add(key)
                gold[key] = r["ref_arxiv_id"] or None
    refs = defaultdict(dict)
    entries = {}
    owners = {}
    subsets = [("arxiv_id", "in", list(splits))]
    for path in sorted((source / "tables").glob("*/bibtex.parquet")):
        for r in pq.read_table(path, filters=subsets).to_pylist():
            pid = r["arxiv_id"]
            key = pid, r["citation_key"]
            if key in entries or owners.setdefault(pid, path.parent.name) != path.parent.name:
                raise ValueError(f"Duplicate BibTeX key or owner: {key}")
            entries[key] = r
        for r in pq.read_table(path.with_name("references.parquet"), filters=subsets).to_pylist():
            pid, rid = r["arxiv_id"], r["ref_arxiv_id"]
            if rid in refs[pid]:
                raise ValueError(f"Duplicate reference: {pid}/{rid}")
            refs[pid][rid] = prepare(r, variant, reference=True)
    if group_size is not None:
        check_range_quotas(splits, owners, group_size)
    # Manual sheets cover one Version; M2 also keeps entries from other Versions.
    # Resolve manual aliases using M2's per-Publication key_map for the sheet Version.
    aligned = {}
    for (pid, cite), truth in gold.items():
        target = cite
        if splits[pid]["pool"] == "manual":
            target = (key_maps or {}).get(pid, {}).get(cite, cite)
        key = pid, target
        if key not in entries:
            raise ValueError(f"Missing M2 citation_key for {pid}/{cite}; supply the sheet Version key_map")
        if key in aligned and aligned[key] != truth:
            raise ValueError(f"Conflicting ground truth after alias resolution: {key}")
        aligned[key] = truth
    gold = aligned
    unlabeled = entries.keys() - gold.keys()
    if any(splits[pid]["pool"] == "auto" for pid, _ in unlabeled):
        raise ValueError("Automatic labels do not cover all BibTeX entries")
    if {pid for pid, _ in gold} != splits.keys() or owners.keys() != splits.keys():
        raise ValueError("Missing Publication in labels or M2 tables")
    for (pid, cite), truth in gold.items():
        if truth and truth not in refs[pid]:
            raise ValueError(f"Reference outside Publication: {(pid, cite)} -> {truth}")
    return splits, gold, abstentions, refs, entries, owners


def training_pairs(splits, gold, abstentions, refs, entries, variant):
    """Yield train-only candidate vectors in the same order as each Publication's refs."""
    for key, entry in entries.items():
        pid = key[0]
        if splits[pid]["partition"] == "train" and key in gold and key not in abstentions:
            evidence = prepare(entry, variant)
            pairs = [(rid, features(evidence, ref, rid, variant)) for rid, ref in refs[pid].items()]
            yield key, pairs


def run(source, output, *, group_size=None, auto_file=None, key_maps=None, final=False,
        variant="strict-id", model="naive-bayes"):
    """Fit only on train pairs, score within Publication and write one shard per Range."""
    if output.exists():
        raise FileExistsError(output)
    if variant not in VARIANTS or model not in ("naive-bayes", "logistic"):
        raise ValueError(f"Unknown model or feature variant: {model}/{variant}")
    splits, gold, abstentions, refs, entries, owners = load_inputs(
        source, group_size, auto_file, key_maps, variant)
    unlabeled = entries.keys() - gold.keys()
    histograms = [Counter(), Counter()]
    train_vectors = {}
    vector_ids = {}
    for key, pairs in training_pairs(splits, gold, abstentions, refs, entries, variant):
        indices = array("I")
        for rid, vector in pairs:
            indices.append(vector_ids.setdefault(vector, len(vector_ids)))
            histograms[int(gold[key] == rid)][vector] += 1
        train_vectors[key] = indices
    score = fit(histograms, model)
    train_scores = [score(vector) for vector in vector_ids]
    rows = defaultdict(list)
    pool_stats = defaultdict(lambda: {"entries": 0, "rr_sum": 0.0, "n_with_target": 0, "n_with_empty": 0})
    for key, entry in sorted(entries.items()):
        pid, cite = key
        part = splits[pid]["partition"]
        candidates = refs[pid]
        if key in train_vectors:
            scores = dict(zip(candidates, (train_scores[i] for i in train_vectors.pop(key))))
        else:
            evidence = prepare(entry, variant)
            scores = {rid: score(features(evidence, ref, rid, variant))
                      for rid, ref in candidates.items()}
        top = sorted(scores, key=lambda rid: (-scores[rid], rid))[:5]
        truth = gold.get(key)
        if final or part != "test":
            stat = pool_stats[part, splits[pid]["pool"]]
            stat["entries"] += 1
            if key in unlabeled:
                stat["unlabeled_manual_entries"] = stat.get("unlabeled_manual_entries", 0) + 1
            if truth is not None:
                stat["n_with_target"] += 1
            if truth is not None or (key in gold and splits[pid]["pool"] == "manual"):
                stat["n_with_empty"] += 1
            if truth in top:
                stat["rr_sum"] += 1 / (1 + top.index(truth))
        rows[owners[pid]].append(dict(arxiv_id=pid, citation_key=cite, partition=part,
            groundtruth_arxiv_id=truth, **{f"cand_{i}": rid for i,rid in enumerate(top,1)}))
    if {r["partition"] for r in splits.values()} != {"train", "valid", "test"}:
        raise ValueError("Expected non-empty train, valid and test")
    metrics = {}
    for part in sorted({part for part, _ in pool_stats}):
        pools = {pool: stat for (p, pool), stat in pool_stats.items() if p == part}
        total = Counter()
        for stat in pools.values():
            total.update(stat)
        for stat in [total, *pools.values()]:
            for name, denominator in [("mrr_at_5", "n_with_target"), ("mrr_at_5_with_empty", "n_with_empty")]:
                stat[name] = stat["rr_sum"] / stat[denominator] if stat[denominator] else None
        metrics[part] = dict(total, by_pool=pools)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp)/"result"
        for member, records in rows.items():
            write_table(from_records(records,"predictions"), "predictions", stage/"tables"/member/"predictions.parquet")
        (stage/"metrics.json").write_text(json.dumps(metrics,indent=2), encoding="utf-8")
        stage.rename(output)
    return dict(metrics)


def prepare_public_tables(source):
    """Restore the per-Range inputs from the merged public Parquet shards."""
    selected = {row["arxiv_id"] for row in read_csv(source / "labels/splits.csv")}
    by_member = {
        member: sorted(pid for pid in selected if pid in config.range)
        for member, config in load_ranges().items()
    }
    for table in ("bibtex", "references"):
        rows = pq.read_table(source / "data" / table, filters=[("arxiv_id", "in", sorted(selected))])
        for member, ids in by_member.items():
            if ids:
                subset = rows.filter(pc.field("arxiv_id").isin(ids))
                write_table(subset, table, source / "tables" / member / f"{table}.parquet")


def download_public(source, revision, auto_file):
    """Download only the Parquet tables and label files used by the ranker."""
    from huggingface_hub import HfApi, snapshot_download

    info = HfApi(token=False).dataset_info(PUBLIC_REPO, revision=revision)
    names = {file.rfilename for file in info.siblings}
    required = {"labels/splits.csv"} | {
        f"labels/manual/{member}.csv" for member in load_ranges()
    }
    if auto_file:
        required.add(f"labels/auto/{auto_file}")
    missing = required - names
    if missing:
        raise ValueError(f"Public revision {info.sha} is missing {', '.join(sorted(missing))}")
    auto_paths = sorted(name for name in names if Path(name).parent.as_posix() == "labels/auto"
                        and name.endswith(".csv"))
    if not auto_file:
        if len(auto_paths) != 1:
            raise ValueError(f"Public revision {info.sha} has {len(auto_paths)} auto CSVs. "
                             "Choose the active CSV with --auto-file.")
        required.add(auto_paths[0])
    snapshot_download(PUBLIC_REPO, repo_type="dataset", revision=info.sha, token=False,
                      local_dir=source, allow_patterns=[
                          *sorted(required), "data/bibtex/*.parquet", "data/references/*.parquet"])
    return info.sha


def main(runner=run):
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--source", type=Path)
    inputs.add_argument("--hf", action="store_true")
    inputs.add_argument("--public", action="store_true", help="Download the public group dataset anonymously")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--auto-file", help="Active CSV filename under labels/auto/")
    parser.add_argument("--revision", help="HF dataset revision to evaluate with --hf or --public")
    parser.add_argument("--key-maps", type=Path, help="JSON mapping Publication to sheet-Version M2 citation aliases")
    parser.add_argument("--final", action="store_true", help="Include held-out test metrics")
    if runner is run:
        parser.add_argument("--variant", choices=VARIANTS, default="strict-id")
        parser.add_argument("--model", choices=("naive-bayes", "logistic"), default="naive-bayes")
    args = parser.parse_args()
    key_maps = json.loads(args.key_maps.read_text(encoding="utf-8")) if args.key_maps else None
    if args.auto_file and (Path(args.auto_file).name != args.auto_file or not args.auto_file.endswith(".csv")):
        parser.error("--auto-file must name one CSV under labels/auto/")
    if args.revision and not (args.hf or args.public):
        parser.error("--revision requires --hf or --public")
    options = dict(group_size=5, auto_file=args.auto_file, key_maps=key_maps,
                   final=args.final)
    if runner is run:
        options.update(variant=args.variant, model=args.model)
    if args.public:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            revision = download_public(source, args.revision, args.auto_file)
            prepare_public_tables(source)
            print("Dataset revision:", revision)
            if runner is not run:
                options["revision"] = revision
            print(json.dumps(runner(source, args.out, **options), indent=2))
        return
    if args.hf:
        os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
        from huggingface_hub import HfApi, hf_hub_download
        from src.common.config import get_settings, load_ranges
        settings = get_settings()
        api = HfApi(token=settings.hf_token)
        repo = settings.hf_repo_id
        revision = api.dataset_info(repo, revision=args.revision).sha
        files = ["labels/splits.csv"]
        for pool in ("manual", "auto"):
            files.extend(item.path for item in api.list_repo_tree(
                repo, f"labels/{pool}", repo_type="dataset", revision=revision)
                if item.path.endswith(".csv") and (pool != "auto" or not args.auto_file
                    or item.path == f"labels/auto/{args.auto_file}"))
        files.extend(f"tables/{member}/{table}.parquet" for member in load_ranges()
                     for table in ("references", "bibtex"))
        with tempfile.TemporaryDirectory() as directory:
            for name in files:
                hf_hub_download(repo, name, repo_type="dataset", revision=revision,
                                token=settings.hf_token, local_dir=directory)
            print("Dataset revision:", revision)
            if runner is not run:
                options["revision"] = revision
            print(json.dumps(runner(Path(directory), args.out, **options), indent=2))
        return
    print(json.dumps(runner(args.source, args.out, **options), indent=2))


if __name__ == "__main__":
    main()
