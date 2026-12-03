"""Offline unit tests for scripts/m3_external_benchmark.py using small CSV fixtures."""
import csv
import json
import zipfile
from pathlib import Path

import pytest

from scripts.m3_external_benchmark import (
    ALL_FEATURES,
    build_candidates,
    extract_dataset,
    load_dataset,
    main,
    run_benchmark,
    score_split,
    sha256_file,
    split_entries,
)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict], *, encoding: str = "utf-8") -> None:
    with path.open("w", encoding=encoding, newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _make_mini_fixture(raw_dir: Path) -> Path:
    """Create a 10-entry DBLP / 12-entry Scholar fixture with BOM and a non-UTF-8 byte."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    topics = [
        ("d01", "s01", "Graph neural ranking methods", "Alice Smith, Bob Lee", "2020"),
        ("d02", "s02", "Bayesian citation alignment", "Carol Kim, Dan Wu", "2021"),
        ("d03", "s03", "Sparse matrix factorization", "Eve Chen, Frank Li", "2019"),
        ("d04", "s04", "Relational database blocking", "Grace Park, Henry Cho", "2018"),
        ("d05", "s05", "Probabilistic entity linkage", "Ivan Petrov, Julia Novak", "2022"),
        ("d06", "s06", "Structured query optimization", "Ken Ito, Lisa Tan", "2017"),
        ("d07", "s07", "Streaming sketch estimation", "Mina Rao, Noah Roy", "2023"),
        ("d08", "s08", "Distributed consensus protocols", "Omar Ali, Priya Das", "2016"),
        ("d09", "s09", "Adaptive index compression", "Quinn Fox, Rose Hill", "2020"),
        ("d10", "s10", "Incremental schema matching", "Sam Bell, Tina Cruz", "2021"),
    ]
    dblp_rows = [
        {"id": did, "title": title, "authors": authors, "venue": "VLDB", "year": year}
        for did, _, title, authors, year in topics
    ]
    scholar_rows = [
        {"id": sid, "title": title, "authors": authors, "venue": "VLDB", "year": year}
        for _, sid, title, authors, year in topics
    ]
    # Distractors that share one title token with several entries so every train query has negatives.
    scholar_rows.extend([
        {"id": "s11", "title": "Graph Bayesian Sparse Relational Probabilistic", "authors": "Zoe Xu", "year": "2015", "venue": ""},
        {"id": "s12", "title": "Structured Streaming Distributed Adaptive Incremental", "authors": "Yuri Sato", "year": "2014", "venue": ""},
    ])
    mapping_rows = [{"idDBLP": did, "idScholar": sid} for did, sid, _, _, _ in topics]

    _write_csv(raw_dir / "DBLP1.csv", ["id", "title", "authors", "venue", "year"], dblp_rows)
    # Inject a Latin-1 byte (0xe9) in DBLP1.csv to verify errors="replace" handling.
    raw_bytes = (raw_dir / "DBLP1.csv").read_bytes().replace(b"Alice Smith", b"Alic\xe9 Smith")
    (raw_dir / "DBLP1.csv").write_bytes(raw_bytes)

    _write_csv(
        raw_dir / "Scholar.csv",
        ["id", "title", "authors", "venue", "year"],
        scholar_rows,
        encoding="utf-8-sig",
    )
    _write_csv(
        raw_dir / "DBLP-Scholar_perfectMapping.csv",
        ["idDBLP", "idScholar"],
        mapping_rows,
    )
    return raw_dir


def test_blocking_filters_high_df_tokens_and_breaks_ties_deterministically():
    entries = {
        "d1": {"title": "common alpha beta", "authors": [], "year": "2020"},
        "d2": {"title": "common only", "authors": [], "year": "2020"},
    }
    # With 5 refs and df_ratio=0.6 (df_cut=3.0): "common" appears in 4 refs (> 3, dropped),
    # while "alpha" appears in 3 refs (<= 3, kept) and "beta" appears in 1 ref (kept).
    refs = {
        "s2": {"ref_title": "common alpha", "ref_authors": [], "ref_submission_date": "2020"},
        "s1": {"ref_title": "common alpha", "ref_authors": [], "ref_submission_date": "2020"},
        "s3": {"ref_title": "common alpha beta", "ref_authors": [], "ref_submission_date": "2020"},
        "s4": {"ref_title": "common unrelated", "ref_authors": [], "ref_submission_date": "2020"},
        "s5": {"ref_title": "other topic", "ref_authors": [], "ref_submission_date": "2020"},
    }
    cands = build_candidates(entries, refs, k=2, df_ratio=0.6)
    # s3 matches 2 non-common tokens (alpha, beta); s1 and s2 tie at 1 -> s1 wins by ID order.
    assert cands["d1"] == ["s3", "s1"]
    # d2 only shares "common", which is dropped by df_cut.
    assert cands["d2"] == []


def test_split_entries_is_deterministic_and_60_20_20():
    entry_ids = [f"d{i:02d}" for i in range(10)]
    ids_a, part_a = split_entries(entry_ids, seed=20261120)
    ids_b, part_b = split_entries(reversed(entry_ids), seed=20261120)
    assert ids_a == ids_b
    assert part_a == part_b
    counts = {split: sum(1 for v in part_a.values() if v == split) for split in ("train", "valid", "test")}
    assert counts == {"train": 6, "valid": 2, "test": 2}


def test_score_split_computes_exact_mrr_at_5():
    # Three test queries with gold:
    # - q1: gold s1 ranked 1st -> RR = 1.0 (covered)
    # - q2: gold s2 ranked 2nd -> RR = 0.5 (covered)
    # - q3: gold s9 missing from candidates -> RR = 0.0 (not covered)
    # - q4: gold s4 ranked 6th (outside top-5) -> RR = 0.0 (covered)
    ids = ["q1", "q2", "q3", "q4", "q_train"]
    part = {"q1": "test", "q2": "test", "q3": "test", "q4": "test", "q_train": "train"}
    gold = {"q1": {"s1"}, "q2": {"s2"}, "q3": {"s9"}, "q4": {"s4"}, "q_train": {"s1"}}
    cands = {
        "q1": ["s1", "s2"],
        "q2": ["s1", "s2"],
        "q3": ["s1", "s2"],
        "q4": ["x1", "x2", "x3", "x4", "x5", "s4"],
        "q_train": ["s1"],
    }
    vec = {
        "q1": [("s1", (10,)), ("s2", (1,))],
        "q2": [("s1", (10,)), ("s2", (5,))],
        "q3": [("s1", (10,)), ("s2", (5,))],
        "q4": [("x1", (9,)), ("x2", (8,)), ("x3", (7,)), ("x4", (6,)), ("x5", (5,)), ("s4", (1,))],
        "q_train": [("s1", (10,))],
    }
    metrics = score_split(vec, cands, gold, ids, part, lambda v: v[0], "test")
    assert metrics["n_covered"] == 3
    assert metrics["n_with_match"] == 4
    # Covered RR = (1.0 + 0.5 + 0.0) / 3 = 0.5; All RR = (1.0 + 0.5 + 0.0 + 0.0) / 4 = 0.375
    assert metrics["mrr_covered"] == 0.5
    assert metrics["mrr_all_with_match"] == 0.375


def test_run_benchmark_end_to_end_on_small_fixture(tmp_path, capsys):
    raw_dir = _make_mini_fixture(tmp_path / "raw")
    entries, refs, gold = load_dataset(raw_dir)
    assert len(entries) == 10
    assert len(refs) == 12
    assert sum(map(len, gold.values())) == 10
    # Verify BOM was stripped in Scholar.csv and non-UTF-8 byte was replaced cleanly in DBLP1.csv.
    assert "s01" in refs
    assert entries["d01"]["authors"][0] == "Alic\ufffd Smith"

    out_dir = tmp_path / "out"
    mini_runs = (
        ("strict-id", "naive-bayes", ALL_FEATURES, "đầy đủ (strict-id)"),
        ("strict-id", "naive-bayes", frozenset({"title"}), "chỉ tiêu đề"),
    )
    payload = run_benchmark(raw_dir, out_dir, k=5, seed=20261120, df_ratio=0.5, runs=mini_runs)

    assert payload["summary"]["dblp"] == 10
    assert payload["summary"]["scholar"] == 12
    assert payload["summary"]["blocking_recall"] == 1.0
    assert len(payload["results"]) == 4
    for row in payload["results"]:
        assert row["mrr_covered"] == 1.0
        assert row["mrr_all_with_match"] == 1.0

    results_path = out_dir / "results.json"
    assert results_path.exists()
    saved = json.loads(results_path.read_text(encoding="utf-8"))
    assert saved == payload

    stdout_lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    assert stdout_lines[0] == payload["summary"]
    assert stdout_lines[1:] == payload["results"]


def test_extract_dataset_verifies_sha256_and_handles_nested_paths(tmp_path):
    raw_dir = _make_mini_fixture(tmp_path / "raw")
    zip_path = tmp_path / "DBLP-Scholar.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for name in ("DBLP1.csv", "Scholar.csv", "DBLP-Scholar_perfectMapping.csv"):
            archive.write(raw_dir / name, arcname=f"nested/{name}")

    good_sha = sha256_file(zip_path)
    dest = tmp_path / "extracted"
    extract_dataset(zip_path, dest, expected_sha256=good_sha)
    assert (dest / "DBLP1.csv").exists()
    assert (dest / "Scholar.csv").exists()
    assert (dest / "DBLP-Scholar_perfectMapping.csv").exists()

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        extract_dataset(zip_path, tmp_path / "bad", expected_sha256="0" * 64)


def test_cli_with_source_dir_runs_offline(tmp_path):
    raw_dir = _make_mini_fixture(tmp_path / "raw")
    out_dir = tmp_path / "cli-out"
    main(["--source", str(raw_dir), "--out", str(out_dir), "--k", "5", "--df-ratio", "0.5"])
    saved = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
    assert saved["params"] == {"k": 5, "seed": 20261120, "df_ratio": 0.5}
    assert saved["dataset"]["license"] == "CC BY 4.0"
    assert len(saved["results"]) == 22
