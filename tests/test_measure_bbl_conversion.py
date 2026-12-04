"""Conversion counts of sidecar .bbl files with the Parser's own readers."""
from scripts.measure_bbl_conversion import convert_bbl, measure, outcome, style_of
from src.common.json_io import write_json

BIBITEM_BBL = r"""\begin{thebibliography}{2}
\bibitem{a} A.~Author and B.~Author, ``A first title,'' J. Phys. 1 (2001).
\bibitem{b} C.~Author, ``Second title,'' 2002.
\end{thebibliography}"""

BIBLATEX_BBL = r"""\refsection{0}
  \entry{k}{article}{}
    \name{author}{1}{}{{{}{family={Doe},given={Jane}}}}
    \field{title}{A biblatex title}
    \field{year}{2020}
  \endentry
\endrefsection"""

AMSREFS_BBL = r"""\begin{bibdiv}\begin{biblist}
\bib{k}{article}{author={A, B.}, title={T}, date={2001}}
\end{biblist}\end{bibdiv}"""


def test_bibitem_and_biblatex_records_convert():
    assert convert_bbl(BIBITEM_BBL) == {"format": "bibitem", "records": 2, "converted": 2, "with_title": 2}
    assert convert_bbl(BIBLATEX_BBL) == {"format": "biblatex", "records": 1, "converted": 1, "with_title": 1}


def test_amsrefs_bbl_has_no_bibitem_record():
    row = convert_bbl(AMSREFS_BBL)
    assert row["records"] == 0 and outcome(row) == "empty"
    assert style_of(AMSREFS_BBL) == "amsrefs"
    assert style_of(r"\bibitem{x} \showarticletitle{T}") == "acm"


def test_outcomes():
    assert outcome({"records": 2, "with_title": 2}) == "full"
    assert outcome({"records": 2, "with_title": 1}) == "partial"
    assert outcome({"records": 2, "with_title": 0}) == "none"


def test_measure_reads_manifest_files(tmp_path):
    version = tmp_path / "2508-00001" / "v1"
    (version / "files").mkdir(parents=True)
    (version / "files" / "main.bbl").write_text(BIBITEM_BBL, encoding="utf-8")
    write_json(version / "manifest.json", {"format": 1, "arxiv_id": "2508.00001", "version": 1,
                                           "files": {"main.bbl": "0" * 64}})
    result = measure(tmp_path, "bao")
    assert (result["files"], result["records"], result["with_title"]) == (1, 2, 2)
    assert result["by_outcome"]["full"] == 1
    assert result["rows"][0]["style"] == "other"
