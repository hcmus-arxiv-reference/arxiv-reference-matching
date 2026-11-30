"""Front matter and formatting-only text must not become Sentence leaves.

Cases come from the 5-Range M2 run (tables v5, 30/11/2026): 41% of Versions had a
`\\title{...} \\author{...}` Sentence under `document`, and 92% had a Sentence made only
of commands such as `\\maketitle`, `\\newpage`, `\\bibliographystyle{...}` or a lone `}`.
"""
from src.parse.leaves import build_leaves
from src.parse.source import SourceBundle
from src.parse.structure import build_structure
from src.parse.types import Leaf, ListNode, Section, validate_C


def _leaves(body: str):
    tex = "\\documentclass{article}\n\\begin{document}\n" + body + "\n\\end{document}\n"
    tree, _ = build_structure(SourceBundle(status="ready", text=tex), "2508.00001", 1)
    result = build_leaves(tree)
    assert validate_C(result, tree, raise_on_error=False) == []
    for leaf in _walk(result.root):
        assert tex[leaf.span[0]:leaf.span[1]] == leaf.raw
    return tree, result


def _walk(node):
    for child in node.children:
        if isinstance(child, Leaf):
            yield child
        else:
            yield from _walk(child)


def _sentences(result):
    return [leaf.raw for leaf in _walk(result.root) if leaf.kind == "sentence"]


def test_front_matter_before_first_section_is_dropped():
    _, result = _leaves(
        "\\title{A Study. Of Things}\n\\author{Ann \\thanks{Equal.} \\and Bob}\n"
        "\\affiliation{\\institution{Some Univ.}}\n\\date{\\today}\n\\maketitle\n"
        "We study things. They matter.\n\\section{Intro}\nBody text."
    )
    assert _sentences(result) == ["We study things.", "They matter.", "Body text."]
    reasons = {d["reason"] for d in result.dropped}
    assert "front_matter" in reasons


def test_icml_and_ieee_author_blocks_are_front_matter():
    _, result = _leaves(
        "\\icmltitle{Title}\n\\icmlauthor{Ann}{uni}\n\\icmlaffiliation{uni}{Univ}\n"
        "\\author{\\IEEEauthorblockN{Ann}\\IEEEauthorblockA{Univ}}\n\\authornotemark[1]\n"
        "\\altaffiliation{Corresponding: a@b.c}\n\\maketitle\nAbstract text."
    )
    assert _sentences(result) == ["Abstract text."]


def test_title_inside_a_section_is_kept():
    # Only the opening of the document is front matter; elsewhere we keep the text.
    _, result = _leaves("\\section{Intro}\nThe macro \\title{x} sets a title.")
    assert _sentences(result) == ["The macro \\title{x} sets a title."]


def test_formatting_only_sentences_are_dropped():
    _, result = _leaves(
        "\\section{Intro}\nFirst point.\n\n\\newpage\n\n\\section{Next}\nSecond point.\n"
        "\\clearpage\n\\bibliographystyle{IEEEtran}\n\\section{Last}\n\\label{sec:last}\n"
        "\\vspace{2mm}\\medskip\n\\vskip 2em\n\\renewcommand{\\thefootnote}{}\n"
        "\\section{End}\nDone."
    )
    assert _sentences(result) == ["First point.", "Second point.", "Done."]
    assert {d["reason"] for d in result.dropped} >= {"formatting"}


def test_leading_formatting_is_trimmed_but_prose_kept():
    _, result = _leaves("\\section{A}\nOne.\n\\clearpage\nTwo starts here.")
    assert _sentences(result) == ["One.", "Two starts here."]


def test_prose_starting_with_a_command_is_kept():
    _, result = _leaves(
        "\\section{A}\n\\textbf{Setup.} We train. \\cite{key} shows it. $x$ is small.\n"
        "\\label{eq:x} The label stays with its sentence."
    )
    assert _sentences(result) == [
        "\\textbf{Setup.} We train.", "\\cite{key} shows it.", "$x$ is small.",
        "\\label{eq:x} The label stays with its sentence.",
    ]


def test_item_with_only_a_label_is_removed_and_list_stays_valid():
    _, result = _leaves(
        "\\section{A}\n\\begin{itemize}\n\\item \\label{it:a}\n\\item Real item.\n\\end{itemize}"
    )
    section = result.root.children[0]
    assert isinstance(section, Section)
    itemize, = section.children
    assert isinstance(itemize, ListNode) and len(itemize.children) == 1
    assert _sentences(result) == ["Real item."]


def test_list_with_only_noise_items_is_removed():
    _, result = _leaves(
        "\\section{A}\nText.\n\\begin{itemize}\n\\item \\newpage\n\\end{itemize}"
    )
    assert [type(c).__name__ for c in result.root.children[0].children] == ["Leaf"]


def test_dropping_text_without_record_fails_validation():
    tree, result = _leaves("\\section{A}\nOne.\n\\clearpage\nTwo.")
    result.dropped = [d for d in result.dropped if d["reason"] != "formatting"]
    assert validate_C(result, tree, raise_on_error=False)
