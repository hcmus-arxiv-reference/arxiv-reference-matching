"""Reproduce M3 poster tables on one snapshot, with the official ranker's inputs."""
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.m3_rank import features, fit, load_inputs, main, prepare, run, training_pairs

# Positions in the strict-id feature vector (title, author tokens, year, ID).
MASKS = {
    "title-only": (0,), "without-title": (1, 2, 3), "without-id": (0, 1, 2),
    "without-authors": (0, 2, 3), "without-year": (0, 1, 3), "strict-id": (0, 1, 2, 3),
    "authors-only": (1,), "year-only": (2,), "id-only": (3,), "authors-year": (1, 2),
}


def training_histograms(splits, gold, abstentions, refs, entries, variant):
    histograms = [Counter(), Counter()]
    for key, pairs in training_pairs(splits, gold, abstentions, refs, entries, variant):
        for rid, vector in pairs:
            histograms[int(gold[key] == rid)][vector] += 1
    return histograms


def empty_table(names, partitions):
    return {name: {part: dict(targets=0, first=0, rr_sum=0.0, mrr_at_5=None)
                   for part in partitions} for name in names}


def record(table, name, part, scores, truth):
    top = sorted(scores, key=lambda rid: (-scores[rid], rid))[:5]
    rank = top.index(truth) + 1 if truth in top else None
    stat = table[name][part]
    stat["targets"] += 1
    stat["first"] += rank == 1
    stat["rr_sum"] += 1 / rank if rank else 0
    stat["mrr_at_5"] = stat["rr_sum"] / stat["targets"]


def damaged_titles(title):
    words = title.split()
    yield "before-colon", title.partition(":")[0]
    yield "first-half", " ".join(words[:(len(words) + 1) // 2])
    yield "typos", " ".join(w[0] + w[2] + w[1] + w[3:] if len(w) >= 4 else w for w in words)


def run_analysis(source, output, *, group_size=None, auto_file=None, key_maps=None,
                 final=False, revision=None):
    if output.exists():
        raise FileExistsError(output)
    options = dict(group_size=group_size, auto_file=auto_file, key_maps=key_maps)
    parts = ("valid", "test") if final else ("valid",)
    result = dict(revision=revision, auto_file=auto_file, ablation=empty_table(MASKS, parts),
                  no_id=empty_table(("strict-id", "title", "authors", "authors-logistic"), parts),
                  simulation=empty_table(("before-colon", "first-half", "typos"), ("strict-id", "title")),
                  train_errors=[], valid_feature_counts={})
    for variant in ("strict-id", "title", "authors"):
        splits, gold, abstentions, refs, entries, _ = load_inputs(source, **options, variant=variant)
        hist = training_histograms(splits, gold, abstentions, refs, entries, variant)
        score = fit(hist, "naive-bayes")
        models = {variant: score}
        if variant == "authors":
            models["authors-logistic"] = fit(hist, "logistic")
        for key, truth in gold.items():
            pid, cite = key
            part, pool = splits[pid]["partition"], splits[pid]["pool"]
            if not truth or (part == "test" and not final):
                continue
            if pool != "manual" and (part != "valid" or variant != "strict-id"):
                continue
            if part == "train" and variant != "strict-id":
                continue
            entry = entries[key]
            evidence = prepare(entry, variant)
            if variant == "strict-id" and part == "valid":
                bins = features(evidence, refs[pid][truth], truth, variant)
                counts = result["valid_feature_counts"].setdefault(pool, Counter())
                counts.update(dict(targets=1, title=int(bins[0] >= 4), authors=int(bins[1] >= 4),
                                   year=int(bins[2] in (0, 1)), id=int(bins[3] == 1)))
            if pool != "manual":
                continue
            vectors = {rid: features(evidence, ref, rid, variant) for rid, ref in refs[pid].items()}
            if part == "train":
                ordered = sorted(vectors, key=lambda rid: (-score(vectors[rid]), rid))
                if ordered[0] != truth:
                    result["train_errors"].append(dict(arxiv_id=pid, citation_key=cite, truth=truth,
                        rank=ordered.index(truth)+1, first=ordered[0], truth_bins=vectors[truth],
                        first_bins=vectors[ordered[0]]))
                continue
            if variant == "strict-id":
                for name, keep in MASKS.items():
                    scores = {rid: score(tuple(v if i in keep else -1 for i, v in enumerate(vec)))
                              for rid, vec in vectors.items()}
                    record(result["ablation"], name, part, scores, truth)
            if not evidence.ids:
                for name, predict in models.items():
                    record(result["no_id"], name, part,
                           {rid: predict(vec) for rid, vec in vectors.items()}, truth)
            if part == "valid" and variant in ("strict-id", "title"):
                for damage, title in damaged_titles(entry.get("title") or ""):
                    changed = prepare(dict(entry, title=title), variant)
                    # Perturb only the title comparison, holding explicit ID evidence fixed.
                    changed = replace(evidence, title=changed.title, grams=changed.grams)
                    scores = {rid: score(features(changed, ref, rid, variant))
                              for rid, ref in refs[pid].items()}
                    record(result["simulation"], damage, variant, scores, truth)

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "result"
        result["official"] = run(source, stage, **options, final=final)
        (stage / "metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        stage.rename(output)
    for section in ("ablation", "no_id", "simulation"):
        print(f"\n{section}\n| Configuration | Split / variant | MRR@5 | Rank 1 / targets |")
        print("|---|---|---:|---:|")
        for name, rows in result[section].items():
            for split, stat in rows.items():
                mrr = f"{stat['mrr_at_5']:.4f}" if stat["targets"] else "n/a"
                print(f"| {name} | {split} | {mrr} | {stat['first']}/{stat['targets']} |")
    return result


if __name__ == "__main__":
    main(run_analysis)
