"""Classes and list splitting for TeX Versions that ship no bibliography."""
from scripts.classify_no_bibliography import (
    _list_region, classify_text, measure, split_handwritten, split_structured)
from tests.test_measure_bib_coverage import _version

DOC = "\\documentclass{article}\\begin{document}\n%s\n\\end{document}"

AMSREFS = r"""See \cite{a,b}.
\begin{bibdiv}\begin{biblist}
\bib{a}{article}{author={A, X.}, title={One}, date={2001}}
\bib{b}{book}{author={B, Y.}, title={Two}, date={2010}}
\end{biblist}\end{bibdiv}"""

AMSTEX_REFS = r"""\Refs
\ref\key 1 \by G. Szeg\H o \paper Bemerkungen \jour Sitz. \yr 1934 \endref
\ref\key 2 \by I. Schur \paper Untersuchungen \yr 1918 \endref
\endRefs"""

HANDWRITTEN = r"""Text.
\section*{References}
[1] A. Author, First paper, J. Phys. 1 (1999). doi:10.1000/xyz

[2] B. Author, Second paper, arXiv:2101.01234, 2021.

[3] C. Author, A book without year.
\appendix
\section{Proofs}
[9] not a reference."""


def test_classes_in_order():
    assert classify_text(AMSREFS) == "structured"
    assert classify_text(AMSTEX_REFS) == "structured"
    assert classify_text(r"\cite{a} \input main.bbl") == "declared_other"
    assert classify_text(r"\cite{a} \printbibliography") == "declared_other"
    assert classify_text(r"\begin{bibdiv}\begin{biblist}\bibselect{refs}\end{biblist}\end{bibdiv}") == "declared_other"
    assert classify_text(HANDWRITTEN) == "handwritten"
    assert classify_text(r"\begin{thebibliography}{9}\item A. B, Title, 2000.\end{thebibliography}") == "handwritten"
    assert classify_text("Body.\n[1] A.\n[2] B.\n[3] C.\n") == "handwritten"
    assert classify_text(r"As in \citep[p.~2]{main}.") == "cite_without_list"
    assert classify_text(r"No references; see Section \ref{s}.") == "no_citation"


def test_handwritten_split_stops_at_appendix_and_flags_fields():
    entries = split_handwritten(_list_region(HANDWRITTEN))
    assert len(entries) == 3
    assert entries[0].startswith("[1] A. Author")
    assert "not a reference" not in entries[-1]


def test_handwritten_split_prefers_items_then_paragraphs():
    items = r"\section*{References}\begin{enumerate}\item A, 2001.\item B, 2002.\end{enumerate}"
    assert len(split_handwritten(_list_region(items))) == 2
    paragraphs = ("\\section*{References}\n\nAuthor, A. (2001). A long enough title of a paper.\n\n"
                  "Author, B. (2002). Another long enough title here.\n\n\\vspace{1em}\n")
    assert len(split_handwritten(_list_region(paragraphs))) == 2


def test_structured_split_keys():
    assert [k for k, _ in split_structured(AMSREFS)] == ["a", "b"]
    assert [k for k, _ in split_structured(AMSTEX_REFS)] == ["1", "2"]


def test_measure_reports_only_no_bibliography_versions(tmp_path):
    _version(tmp_path, "2508.00001", {"m.tex": DOC % AMSREFS})
    _version(tmp_path / "x", "2508.00002", {"m.tex": DOC % r"\bibitem{k} A."})
    _version(tmp_path / "y", "2508.00003", {"m.tex": DOC % HANDWRITTEN})
    for sub in ("x", "y"):
        for path in (tmp_path / sub).rglob("*"):
            target = tmp_path / path.relative_to(tmp_path / sub)
            if path.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
    result = measure(tmp_path, "bao")
    assert result["versions"] == 2  # the \bibitem Version is not ``no_bibliography``
    assert result["by_class"]["structured"] == 1 and result["by_class"]["handwritten"] == 1
    assert result["split"]["structured"]["entries"] == 2
    assert result["split"]["structured"]["cite_keys_resolved"] == 2
    hw = result["split"]["handwritten"]
    assert (hw["entries"], hw["with_year"], hw["with_doi"], hw["with_arxiv_id"]) == (3, 2, 1, 1)
