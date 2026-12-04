"""Classify TeX Versions that ship no bibliography, and try to split their reference lists.

``scripts/measure_bib_coverage.py`` puts a TeX Version in ``no_bibliography`` when it ships no
``.bib``, contains no ``\\bibitem`` and declares no ``\\bibliography``/``\\addbibresource``/``.bbl``.
The teacher asked how such papers were handled (Q&A M1, questions 18 and 25): try something, then
report what was tried and how far it got. This script looks inside those Versions (static scan,
comments ignored, no TeX run) and sorts each into one class, checked in this order:

- ``structured``: entries written with a structured macro instead of ``\\bibitem``: amsrefs
  ``\\bib{key}{type}{field={...}}``, or AMS-TeX ``\\Bibitem{key} \\by ... \\paper ...`` and
  ``\\Refs \\ref \\by ... \\endref \\endRefs``. Each entry has a
  key and named fields, so it maps onto the ``bibtex`` columns;
- ``declared_other``: the bibliography is declared with a form that the coverage count does not match
  (``\\input main.bbl`` without braces, ``\\printbibliography``, ``\\begin{bibliography}{file}``,
  ``\\bibliographyfoo{...}``, ``\\putbib``, amsrefs ``\\bibselect{file}``), and its file is not shipped, like ``declared_missing``;
- ``handwritten``: the author typed the list as text: a References/Bibliography heading,
  ``thebibliography``/``references``/``CSLReferences`` without ``\\bibitem``, or a run of ``[n]`` lines;
- ``cite_without_list``: ``\\cite`` is used but no list is present (for example a supplement that
  cites the main paper's list);
- ``no_citation``: neither citations nor a list.

For ``structured`` and ``handwritten`` the list is split into entries; a split entry counts as
having a year (``19xx``/``20xx``), a DOI or an arXiv ID when those appear in its text. For
``structured`` the share of ``\\cite`` keys found among the entry keys is also reported.

  python -m scripts.classify_no_bibliography --member bao --data-dir data/crawl-smoke \\
      --output metrics/no_bibliography/bao.json
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import statistics

from scripts.measure_bib_coverage import classify_version
from src.common.json_io import write_json
from src.common.schema import publication_key

CLASSES = ("structured", "declared_other", "handwritten", "cite_without_list", "no_citation")

_COMMENT = re.compile(r"(?<!\\)%.*")
_CITE = re.compile(r"\\(?:cite[a-zA-Z]*|parencite|textcite|autocite|footcite)\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]*)\}")
_AMSREFS = re.compile(r"\\bib\s*\{([^}]+)\}\s*\{[a-zA-Z]+\}\s*\{")
_AMSTEX = re.compile(r"\\Bibitem\s*\{([^}]+)\}")
_AMSTEX_REF = re.compile(r"\\ref\b(?!\s*\{)(?:\s*\\(?:key|no)\s+([^\s\\]+))?")
_AMSTEX_REFS = re.compile(r"\\Refs\b")
_DECLARED_OTHER = re.compile(
    r"\\(?:input|include)\s+[^\s{}]+\.bbl\b|\\(?:input|include)\s*\{[^}]*\.bbl_?\}|\\printbibliography\b"
    r"|\\begin\{bibliography\}|\\bibliography[a-zA-Z]+\s*\{|\\putbib\b|\\bibdata\b|\\bibselect\s*\{")
_HEADING = re.compile(
    r"(?:\\(?:section|subsection|subsubsection|chapter|paragraph)\*?\s*\{|\\textbf\s*\{|\{\\bf\b|\\large\b|\\Large\b"
    r"|\\centerline\s*\{)\s*(?:\\[a-zA-Z]+\s*)*\{?\s*(?:References?|Bibliography|Literature Cited|Works Cited)\s*\.?\s*\}",
    re.IGNORECASE)
_LIST_ENV = re.compile(r"\\begin\{(?:thebibliography|references|CSLReferences)\}|\\references\b")
_BRACKET_LINE = re.compile(r"^\s*\[[0-9]{1,3}\]", re.MULTILINE)
_LIST_END = re.compile(r"\\end\{(?:thebibliography|references|CSLReferences)\}|\\endreferences\b|\\end\{document\}"
                       r"|\\appendix\b|\\section\*?\s*\{")
_ITEM = re.compile(r"\\item\b")
_NUMBERED_LINE = re.compile(r"^\s*(?:\\hspace\*?\{[^}]*\}\s*|\\noindent\s*)?(?:\[[^\]\n]{1,12}\]|\d{1,3}[.)])", re.MULTILINE)
_CSL_ENTRY = re.compile(r"\\hypertarget\{ref-")
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_DOI = re.compile(r"\b10\.\d{4,9}/\S+")
_ARXIV = re.compile(r"arXiv\s*:?\s*\d{4}\.\d{4,5}|\b\d{4}\.\d{4,5}(?:v\d+)?\b|arxiv\.org/abs/", re.IGNORECASE)


def version_text(directory: Path) -> str:
    """All ``.tex`` files of a Version, comments removed, in path order."""
    parts = []
    for path in sorted(p for p in directory.rglob("*") if p.is_file() and p.suffix.lower() == ".tex"):
        text = path.read_text(encoding="utf-8", errors="replace")
        parts.append("\n".join(_COMMENT.sub("", line) for line in text.splitlines()))
    return "\n".join(parts)


def cite_keys(text: str) -> set[str]:
    """Keys used in ``\\cite``-like commands."""
    return {key.strip() for group in _CITE.findall(text) for key in group.split(",") if key.strip()}


def _list_region(text: str) -> str:
    """Text of the typed reference list: from its heading or environment to the next boundary."""
    starts = [m.end() for m in (_HEADING.search(text), _LIST_ENV.search(text)) if m]
    if not starts:
        lines = list(_BRACKET_LINE.finditer(text))
        starts = [lines[0].start()] if lines else [0]
    start = min(starts)
    end = _LIST_END.search(text, start)
    return text[start:end.start() if end else len(text)]


def split_handwritten(region: str) -> list[str]:
    """Split a typed list into entries: ``\\item``, CSL targets, ``[n]``/``n.`` lines, else paragraphs."""
    for pattern in (_ITEM, _CSL_ENTRY, _NUMBERED_LINE):
        marks = [m.start() for m in pattern.finditer(region)]
        if len(marks) >= 2:
            return [region[a:b].strip() for a, b in zip(marks, marks[1:] + [len(region)])]
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", region)]
    return [p for p in paragraphs if len(re.sub(r"\\[a-zA-Z]+\*?(?:\{[^}]*\})?|[{}\s]", "", p)) >= 30]


def split_structured(text: str) -> list[tuple[str, str]]:
    """``(key, entry text)`` for each amsrefs ``\\bib`` or AMS-TeX ``\\Bibitem`` entry."""
    marks = list(_AMSREFS.finditer(text)) or list(_AMSTEX.finditer(text))
    if not marks and _AMSTEX_REFS.search(text):
        marks = list(_AMSTEX_REF.finditer(text, _AMSTEX_REFS.search(text).end()))
    out = []
    for i, (mark, nxt) in enumerate(zip(marks, marks[1:] + [None])):
        key = (mark.group(1) or f"#{i + 1}").strip()
        out.append((key, text[mark.start():nxt.start() if nxt else mark.start() + 2000]))
    return out


def classify_text(text: str) -> str:
    """Class of a ``no_bibliography`` Version from its text (see module docstring)."""
    if _AMSREFS.search(text) or _AMSTEX.search(text) or (_AMSTEX_REFS.search(text) and "\\endref" in text):
        return "structured"
    if _DECLARED_OTHER.search(text):
        return "declared_other"
    if _HEADING.search(text) or _LIST_ENV.search(text) or len(_BRACKET_LINE.findall(text)) >= 3:
        return "handwritten"
    return "cite_without_list" if cite_keys(text) else "no_citation"


def _entry_flags(entries: list[str]) -> dict:
    return {"entries": len(entries),
            "with_year": sum(bool(_YEAR.search(e)) for e in entries),
            "with_doi": sum(bool(_DOI.search(e)) for e in entries),
            "with_arxiv_id": sum(bool(_ARXIV.search(e)) for e in entries)}


def analyse_version(directory: Path) -> dict:
    """Class and split result of one ``no_bibliography`` Version."""
    text = version_text(directory)
    kind = classify_text(text)
    row = {"class": kind, "cite_keys": len(cite_keys(text))}
    if kind == "structured":
        entries = split_structured(text)
        keys = {k for k, _ in entries}
        used = cite_keys(text)
        row.update(_entry_flags([e for _, e in entries]))
        row["with_title"] = sum(bool(re.search(r"\btitle\s*=|\\paper\b|\\book\b", e)) for _, e in entries)
        row["cite_keys_resolved"] = len(used & keys)
    elif kind == "handwritten":
        row.update(_entry_flags(split_handwritten(_list_region(text))))
    return row


def measure(data_dir: Path, member: str) -> dict:
    """Per-class counts over the ``no_bibliography`` Versions of one Range."""
    rows = []
    for metadata in sorted((data_dir / "metadata").glob("*.json")):
        aid = json.loads(metadata.read_text(encoding="utf-8"))["publication"]["arxiv_id"]
        root = data_dir / "raw" / publication_key(aid)
        if not root.is_dir():
            continue
        for directory in sorted(p for p in root.iterdir() if p.name.startswith("v")):
            if classify_version(directory) == "no_bibliography":
                rows.append({"arxiv_id": aid, "version": directory.name, **analyse_version(directory)})
    by_class = Counter(r["class"] for r in rows)
    split = {}
    for kind in ("structured", "handwritten"):
        part = [r for r in rows if r["class"] == kind]
        fields = ["entries", "with_year", "with_doi", "with_arxiv_id"]
        if kind == "structured":
            fields += ["with_title", "cite_keys", "cite_keys_resolved"]
        split[kind] = {f: sum(r[f] for r in part) for f in fields}
        split[kind]["versions_with_entries"] = sum(r["entries"] > 0 for r in part)
        split[kind]["median_entries"] = statistics.median([r["entries"] for r in part]) if part else 0
    return {"format": 1, "member": member, "versions": len(rows),
            "by_class": {k: by_class[k] for k in CLASSES}, "split": split, "rows": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--member", required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    result = measure(args.data_dir, args.member)
    write_json(args.output, result)
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
