"""A literal region nested in another environment must not reject the whole Version.

From the 5-Range run (30/11/2026): 255 Versions failed validate_B because `%` inside code
(lstlisting in a figure, minted in a listing float) or a `comment` environment inside
`frontmatter` was read as an unremoved LaTeX comment.
"""
from src.parse.leaves import build_leaves
from src.parse.source import SourceBundle
from src.parse.structure import build_structure
from src.parse.types import Block, Leaf, Section, StructureTree, validate_B, validate_C


def _parse(body: str):
    tex = "\\documentclass{article}\n\\begin{document}\n\\section{A}\n" + body + "\n\\end{document}\n"
    tree, _ = build_structure(SourceBundle(status="ready", text=tex), "2508.00001", 1)
    assert validate_B(tree, raise_on_error=False) == []
    leaves = build_leaves(tree)
    assert validate_C(leaves, tree, raise_on_error=False) == []
    return leaves


def _text(node):
    return " ".join(c.raw if isinstance(c, Leaf) else _text(c) for c in node.children)


def test_code_with_percent_inside_a_figure_is_kept():
    leaves = _parse("Intro.\n\\begin{figure}\n\\begin{lstlisting}\nif n % 2 == 0:\n    pass\n"
                    "\\end{lstlisting}\n\\caption{Code.}\n\\end{figure}\nAfter.")
    assert "n % 2" in _text(leaves.root)


def test_minted_inside_a_listing_float_is_kept():
    leaves = _parse("\\begin{listing}\n\\begin{minted}{python}\nx = 5 % 3\n\\end{minted}\n"
                    "\\caption{C.}\n\\end{listing}")
    assert "5 % 3" in _text(leaves.root)


def test_inline_verb_with_percent_inside_a_theorem_is_kept():
    _parse("\\begin{theorem}Use \\verb|a%b| here.\\end{theorem}")


def test_nested_comment_environment_is_not_content():
    leaves = _parse("\\begin{center}\nKept text.\n\\begin{comment}\n% hidden\nHidden text.\n"
                    "\\end{comment}\n\\end{center}")
    assert "Kept text." in _text(leaves.root)
    assert "Hidden" not in _text(leaves.root)


def test_real_unremoved_comment_still_fails_validation():
    raw = "\\begin{center}Text % not blanked\\end{center}"
    block = Block("env", "center", raw, (0, len(raw)))
    root = Section("document", "", False, (0, len(raw)), [block])
    tree = StructureTree("2508.00001", 1, root, [], [], "4")
    assert any("comment" in e for e in validate_B(tree, raise_on_error=False))


def test_nested_comment_without_percent_is_not_content():
    # Without `%` the old validator passed, and the text inside leaked into elements.
    leaves = _parse("\\begin{proof}\nVisible step.\n\\begin{comment}\nSecret draft sentence.\n"
                    "\\end{comment}\nDone.\n\\end{proof}")
    text = _text(leaves.root)
    assert "Visible step." in text and "Done." in text
    assert "Secret" not in text
