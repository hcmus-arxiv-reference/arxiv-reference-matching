"""End-to-end fixture for the issue 68 ranker."""
import csv
import json

import pyarrow.parquet as pq
import pytest

from scripts.m3_rank import run
from src.common.schema import from_records, write_table


@pytest.fixture
def manual_data(tmp_path):
    root = tmp_path / "input"
    ids = ["2410.00001", "2410.00002", "2410.00003"]
    targets = ["2301.00001", "2301.00002"]
    entries, refs, labels, splits = [], [], [], []
    for pid, part in zip(ids, ("train", "valid", "test")):
        splits.append(dict(arxiv_id=pid, pool="manual", partition=part))
        for key, title, year in [("a","Graph ranking",2023), ("b","Learning agents",2024)]:
            entries.append(dict(arxiv_id=pid, citation_key=key, entry_type="article", title=title, year=year))
            rid = targets[int(key=="b")]
            refs.append(dict(arxiv_id=pid, ref_arxiv_id=rid, ref_title=title))
            labels.append(dict(arxiv_id=pid, citation_key=key,
                               ref_arxiv_id="" if key=="b" and part=="test" else rid))
    for name, rows in [("bibtex",entries),("references",refs)]:
        write_table(from_records(rows,name),name,root/"tables/lieu"/(name+".parquet"))
    for path, rows in [("splits.csv",splits),("manual/lieu.csv",labels)]:
        file = root/"labels"/path
        file.parent.mkdir(parents=True,exist_ok=True)
        with file.open("w",newline="") as stream:
            writer = csv.DictWriter(stream,fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    return root, ids, targets, entries, splits, labels


def test_train_only_ranking_and_empty_gold(tmp_path, monkeypatch, manual_data):
    root, ids, targets, entries, splits, labels = manual_data
    output = tmp_path/"out"
    metrics = run(root,output)
    assert metrics["valid"]["mrr_at_5"] == 1
    assert set(json.loads((output/"metrics.json").read_text())) == {"train", "valid"}
    assert "test" not in metrics
    metrics = run(root, tmp_path/"final", final=True, model="logistic")
    assert metrics["test"]["by_pool"]["manual"]["mrr_at_5"] == 1
    assert metrics["test"]["mrr_at_5"] == 1
    assert metrics["test"]["mrr_at_5_with_empty"] == 0.5
    assert metrics["test"]["n_with_target"] == 1
    assert metrics["test"]["n_with_empty"] == 2
    result = pq.read_table(output/"tables/lieu/predictions.parquet").to_pylist()
    assert len(result)==6 and all(r["cand_3"] is None for r in result)
    assert result[-1]["cand_1"] == targets[1] and result[-1]["groundtruth_arxiv_id"] is None
    with pytest.raises(FileExistsError):
        run(root,output)


    # Reclassify the test Publication as automatic: its empty label is an abstention.
    for row in splits:
        if row["partition"] == "test":
            row["pool"] = "auto"
    def rewrite(name, rows):
        file = root / "labels" / name
        file.parent.mkdir(exist_ok=True)
        with file.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)

    rewrite("splits.csv", splits)
    rewrite("manual/lieu.csv", labels[:-2])
    rewrite("auto/run.csv", [dict(row, confidence="sure" if row["ref_arxiv_id"] else "unsure")
                             for row in labels[-2:]])
    stat = run(root, tmp_path / "auto-out", final=True)["test"]
    assert stat["entries"] == 2 and stat["n_with_empty"] == stat["n_with_target"] == 1
    assert stat["mrr_at_5_with_empty"] == stat["mrr_at_5"] == 1


    # Swap train and test, then count candidate pairs used to fit the model.
    from scripts import m3_rank
    from unittest.mock import Mock
    splits[0]["partition"], splits[-1]["partition"] = "test", "train"
    rewrite("splits.csv", splits)
    observed = Mock(wraps=m3_rank.fit)
    monkeypatch.setattr(m3_rank, "fit", observed)
    run(root, tmp_path / "auto-train")
    assert [sum(h.values()) for h in observed.call_args.args[0]] == [1, 1]
    rewrite("auto/run.csv", [dict(row, confidence="sure") for row in labels[-2:]])
    run(root, tmp_path / "sure-train")
    assert [sum(h.values()) for h in observed.call_args.args[0]] == [3, 1]

    # Alias in the manual sheet and an M2 entry from outside that sheet.
    manual = [dict(row) for row in labels[:-2]]
    manual[0]["citation_key"] = "old-a"
    rewrite("manual/lieu.csv", manual[1:] + [manual[0]])
    extra = dict(entries[0], citation_key="other-version")
    write_table(from_records([*entries, extra], "bibtex"), "bibtex", root/"tables/lieu/bibtex.parquet")
    metrics = run(root, tmp_path/"aligned", final=True, key_maps={ids[0]: {"old-a": "a"}})
    assert metrics["test"]["entries"] == 3
    assert metrics["test"]["unlabeled_manual_entries"] == 1
    assert metrics["test"]["n_with_empty"] == 2
    assert metrics["test"]["n_with_target"] == 2
    result = pq.read_table(tmp_path/"aligned/tables/lieu/predictions.parquet").to_pylist()
    assert next(row for row in result if row["citation_key"] == "other-version")["groundtruth_arxiv_id"] is None


def test_group_split_counts_publications_across_ranges():
    from scripts.m3_rank import check_evaluation_split

    splits = {(part, pool, i): dict(partition=part, pool=pool)
              for part in ("valid", "test") for pool in ("manual", "auto") for i in range(5)}
    check_evaluation_split(splits, 5)
    splits.pop(("valid", "auto", 0))
    with pytest.raises(ValueError, match="valid/auto"):
        check_evaluation_split(splits, 5)


def test_pair_evidence_for_short_titles_names_and_ids():
    from scripts.m3_rank import prepare, features

    row = dict(title="Graph theory", authors=["Smith, K."], journal="pages 2301.12345")
    ref = prepare(dict(ref_title="Graph theory: an introduction", ref_authors=["Kyle Smith", "T. Fox"]),
                  "authors", reference=True)
    evidence = features(prepare(row, "authors"), ref, "2301.12345", "authors")
    assert evidence[3:] == (-1, 5, 5, 1)
    row["url"] = "https://arxiv.org/abs/2301.12345v2"
    assert features(prepare(row, "authors"), ref, "2301.12345", "authors")[3] == 1


def test_range_quota_rejects_globally_balanced_split():
    from scripts.m3_rank import check_range_quotas

    splits = {(part, pool, member): dict(partition=part, pool=pool)
              for part in ("valid", "test") for pool in ("manual", "auto")
              for member in ("bao", "minh")}
    owners = {key: key[2] for key in splits}
    check_range_quotas(splits, owners, 2)
    owners["valid", "auto", "minh"] = "bao"
    with pytest.raises(ValueError, match="Range bao: valid/auto"):
        check_range_quotas(splits, owners, 2)


def test_ablation_on_manual_fixture(tmp_path, manual_data):
    from scripts.m3_ablation import run_analysis

    root, ids, targets, entries, _, _ = manual_data
    # A valid entry has an explicit but incorrect ID. The no-ID pool must exclude it.
    next(e for e in entries if (e["arxiv_id"], e["citation_key"]) == (ids[1], "a"))["url"] = (
        f"https://arxiv.org/abs/{targets[1]}")
    write_table(from_records(entries, "bibtex"), "bibtex", root/"tables/lieu/bibtex.parquet")

    report = run_analysis(root, tmp_path / "analysis", final=True)
    assert report["ablation"]["title-only"]["valid"]["first"] == 2
    # Train has no ID observations. Equal weights leave reference IDs as the tie-break.
    assert report["no_id"]["strict-id"]["valid"]["targets"] == 1
    assert report["valid_feature_counts"]["manual"]["id"] == 0
    assert report["ablation"]["id-only"]["valid"]["mrr_at_5"] == 0.75
    assert report["no_id"]["authors-logistic"]["test"]["targets"] == 1
    assert report["official"]["test"]["mrr_at_5_with_empty"] == 0.5
    assert report["train_errors"] == []
    assert report["simulation"]["first-half"]["title"]["targets"] == 2


def test_public_shards_restore_selected_publications_by_range(tmp_path):
    from scripts.m3_rank import prepare_public_tables

    selected = ["2410.12478", "2409.19635", "2410.00404"]
    (tmp_path / "labels").mkdir()
    (tmp_path / "labels/splits.csv").write_text(
        "arxiv_id,pool,partition\n" + "".join(f"{pid},manual,train\n" for pid in selected))
    for table, fields in [("bibtex", {"citation_key": "a", "entry_type": "article"}),
                          ("references", {"ref_arxiv_id": "2301.00001"})]:
        for index, pid in enumerate([*selected, "2410.11715"]):
            shard = tmp_path / "data" / table / f"train-{index}.parquet"
            write_table(from_records([{"arxiv_id": pid, **fields}], table), table, shard)
    prepare_public_tables(tmp_path)
    for table in ("bibtex", "references"):
        for member, expected in [("lieu", selected[:1]), ("minh", selected[1:])]:
            restored = pq.read_table(tmp_path / "tables" / member / f"{table}.parquet")
            assert sorted(restored["arxiv_id"].to_pylist()) == sorted(expected)


def test_public_download_pins_revision_without_token(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    import huggingface_hub

    from scripts.m3_rank import PUBLIC_REPO, download_public
    from src.common.config import load_ranges

    label_paths = ["labels/splits.csv", "labels/auto/current.csv",
                   *(f"labels/manual/{member}.csv" for member in load_ranges())]
    files = [*label_paths, "labels/work/draft.csv", "labels/archived/old.csv"]
    info = SimpleNamespace(sha="fixed-sha", siblings=[SimpleNamespace(rfilename=f) for f in files])
    api = Mock()
    api.return_value.dataset_info.return_value = info
    snapshot = Mock()
    monkeypatch.setattr(huggingface_hub, "HfApi", api)
    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot)

    assert download_public(tmp_path, "main", None) == "fixed-sha"
    api.assert_called_once_with(token=False)
    api.return_value.dataset_info.assert_called_once_with(PUBLIC_REPO, revision="main")
    snapshot.assert_called_once_with(
        PUBLIC_REPO, repo_type="dataset", revision="fixed-sha", token=False,
        local_dir=tmp_path,
        allow_patterns=[*sorted(label_paths), "data/bibtex/*.parquet", "data/references/*.parquet"],
    )
    with pytest.raises(ValueError, match="missing labels/auto/missing.csv"):
        download_public(tmp_path, "main", "missing.csv")


def test_public_cli_runs_ablation_with_resolved_revision(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from scripts import m3_rank

    output = tmp_path / "analysis"
    download = Mock(return_value="fixed-sha")
    prepare = Mock()
    runner = Mock(return_value={})
    monkeypatch.setattr(m3_rank, "download_public", download)
    monkeypatch.setattr(m3_rank, "prepare_public_tables", prepare)
    monkeypatch.setattr("sys.argv", [
        "m3_ablation", "--public", "--revision", "main", "--auto-file", "current.csv",
        "--final", "--out", str(output),
    ])

    m3_rank.main(runner)

    source = download.call_args.args[0]
    download.assert_called_once_with(source, "main", "current.csv")
    prepare.assert_called_once_with(source)
    runner.assert_called_once_with(
        source, output, group_size=5, auto_file="current.csv", key_maps=None,
        final=True, revision="fixed-sha",
    )
