"""Measure how many ``.bbl`` records of the sidecar bibliography the Parser turns into BibTeX entries.

The teacher's answer on ``.bbl`` files (Q&A M1 question 18; Book tab question 2): try to convert the
compiled ``.bbl`` back to BibTeX, write the converted entries to the ``bibtex`` table, and record in
the Book what could not be converted. ``src/parse/bibtex_input.py`` reads a sidecar ``.bbl`` in two ways:

- biblatex ``.bbl`` (``\\entry{key}{type}`` records): literal ``\\field``/``\\name`` values become a
  BibTeX record;
- BibTeX ``.bbl`` (``\\bibitem`` records): Structure's bibliography reader collects each item and
  ``_bibitem_candidate`` extracts key, title, authors, year, DOI and URL from the formatted text.

This script applies the same readers to every ``.bbl`` listed in a Range's sidecar manifests and
counts, per file, the records found in the text, the records that became an entry with a key, and
the entries that also have a title (the field M3 matches on). It does not change the tables.

  python -m scripts.measure_bbl_conversion --member bao --supplement-dir data/supplement/bao \\
      --output metrics/bbl_conversion/bao.json
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from src.common.json_io import write_json
from src.parse.bibtex import _bibitem_candidate, _parse_bib
from src.parse.bibtex_input import _biblatex_entries
from src.parse.source import SourceBundle
from src.parse.structure import build_structure

_ENTRY = re.compile(r"(?m)^\s*\\entry\{")
_BIBITEM = re.compile(r"\\bibitem\b")
# Style markers, checked in order; used to explain files whose records lack a title.
STYLES = (
    ("amsrefs", re.compile(r"\\bib\s*\{[^}]+\}\s*\{[a-zA-Z]+\}")),
    ("harvard", re.compile(r"\\harvarditem\b")),
    ("acm", re.compile(r"\\showarticletitle\b|\\bibfield\{")),
    ("springer", re.compile(r"\\begin\{barticle\}|\\batitle\b|\\bctitle\b")),
    ("revtex", re.compile(r"\\BibitemOpen\b|\\BibitemShut\b")),
    ("biblatex", _ENTRY),
)


def style_of(text: str) -> str:
    """First matching style marker of a ``.bbl`` text, else ``other``."""
    return next((name for name, pattern in STYLES if pattern.search(text)), "other")


def convert_bbl(text: str, arxiv_id: str = "2508.00001", version: int = 1) -> dict:
    """Records in a ``.bbl`` text and how many the Parser's readers convert."""
    if _ENTRY.search(text):
        records = len(_ENTRY.findall(text))
        try:
            library = _parse_bib(_biblatex_entries(text))
        except ValueError:
            return {"format": "biblatex", "records": records, "converted": 0, "with_title": 0}
        entries = list(library.entries)
        titled = sum(bool(e.fields_dict.get("title") and e.fields_dict["title"].value.strip()) for e in entries)
        return {"format": "biblatex", "records": records, "converted": len(entries), "with_title": titled}
    records = len(_BIBITEM.findall(text))
    wrapper = SourceBundle(status="ready", text="\\begin{document}\n" + text + "\n\\end{document}")
    try:
        _, extra = build_structure(wrapper, arxiv_id, version)
    except Exception:  # noqa: BLE001 - a broken .bbl is a measured outcome, not a crash
        return {"format": "bibitem", "records": records, "converted": 0, "with_title": 0}
    candidates = [c for c in (_bibitem_candidate(version, raw) for raw in extra.bibitems_raw) if c]
    return {"format": "bibitem", "records": records, "converted": len(candidates),
            "with_title": sum(c.fields["title"] is not None for c in candidates)}


def outcome(row: dict) -> str:
    """``full``: every record has a titled entry; ``partial``; ``none``; ``empty``: no record."""
    if not row["records"]:
        return "empty"
    if row["with_title"] >= row["records"]:
        return "full"
    return "partial" if row["with_title"] else "none"


def measure(supplement_dir: Path, member: str) -> dict:
    """Per-file conversion counts over every ``.bbl`` of a Range's sidecar."""
    rows = []
    for manifest_path in sorted(supplement_dir.glob("*/v*/manifest.json")):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for name in sorted(manifest.get("files", {})):
            if not name.lower().endswith(".bbl"):
                continue
            path = manifest_path.parent / "files" / name
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            row = convert_bbl(text, manifest["arxiv_id"], int(manifest["version"]))
            row.update(arxiv_id=manifest["arxiv_id"], version=int(manifest["version"]), file=name,
                       style=style_of(text))
            row["outcome"] = outcome(row)
            rows.append(row)
    totals = {f: sum(r[f] for r in rows) for f in ("records", "converted", "with_title")}
    return {"format": 1, "member": member, "files": len(rows),
            "by_format": dict(Counter(r["format"] for r in rows)),
            "by_outcome": {k: sum(r["outcome"] == k for r in rows) for k in ("full", "partial", "none", "empty")},
            "style_by_outcome": {k: dict(Counter(r["style"] for r in rows if r["outcome"] == k))
                                 for k in ("full", "partial", "none", "empty")},
            **totals, "rows": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--member", required=True)
    parser.add_argument("--supplement-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    result = measure(args.supplement_dir, args.member)
    write_json(args.output, result)
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
