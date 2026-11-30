"""Recognize LaTeX that carries no prose: front matter and page formatting.

The course asks M2 to drop meaningless formatting commands
(https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/parsing/). The 5-Range run of
30/11/2026 still produced Sentence leaves such as ``\\maketitle``, ``\\newpage``,
``\\bibliographystyle{IEEEtran}``, a lone ``}``, and ``\\title{...} \\author{...}`` blocks
at the top of the document. This module only *measures* how far such text reaches from
a position; ``leaves.py`` decides what to drop and records it in ``LeafTree.dropped``.
"""
from __future__ import annotations

import re

from .normalize import _FORMATTING, _group_end
from .source import _control

# Page layout and spacing commands with no argument.
_BARE = frozenset({
    "maketitle", "IEEEpeerreviewmaketitle", "newpage", "clearpage", "cleardoublepage",
    "pagebreak", "nopagebreak", "linebreak", "newline", "medskip", "smallskip", "bigskip",
    "vfill", "hfill", "par", "indent", "raggedright", "raggedleft", "onecolumn", "twocolumn",
    "balance", "tableofcontents", "listoffigures", "listoftables", "null", "\\",
}) | frozenset(name for name, arg in _FORMATTING.items() if arg != "required")
# Commands whose single braced argument is layout data, not prose.
_ONE_ARG = frozenset({
    "thispagestyle", "pagestyle", "bibliographystyle", "vspace", "hspace",
    "enlargethispage", "addvspace",
})
_TWO_ARGS = frozenset({"setcounter", "addtocounter", "setlength", "addtolength"})
# Followed by a TeX dimension instead of a braced argument (``\vskip 2em``).
_DIMENSION = frozenset({"vskip", "hskip"})
_DIMENSION_RE = re.compile(
    r"\s*-?(?:\d+\.?\d*|\.\d+)\s*(?:pt|em|ex|cm|mm|in|bp|sp|pc|dd|cc|mu)"
    r"|\s*-?(?:\d+\.?\d*)?\s*\\[A-Za-z]+"
)
# Only checked when a whole Sentence is tested for prose: a lone label or macro
# definition is noise, but the same command in front of prose stays (labels are
# referenced by \ref; trimming them is a separate decision).
_STANDALONE_ONE_ARG = frozenset({"label"})
_DEFINITIONS = frozenset({"newcommand", "renewcommand", "providecommand"})
# Title block of the document: metadata for `papers`, not body text.
FRONT_MATTER = frozenset({
    "title", "subtitle", "author", "affiliation", "affil", "address", "email", "date",
    "institution", "orcid", "thanks", "authornote", "authornotemark", "authormark",
    "altaffiliation", "additionalauthors", "and", "IEEEauthorblockN",
    "IEEEauthorblockA", "icmltitle", "icmltitlerunning", "icmlauthor", "icmlaffiliation",
    "icmlcorrespondingauthor", "icmlsetsymbol", "titlerunning", "authorrunning",
    "shorttitle", "shortauthors", "maketitle",
})


def _skip_space(text: str, pos: int) -> int:
    while pos < len(text) and text[pos].isspace():
        pos += 1
    return pos


def _skip_options(text: str, pos: int) -> int:
    while (end := _group_end(text, pos, "[")) is not None:
        pos = end
    return pos


def _skip_groups(text: str, pos: int, count: int | None) -> int | None:
    """Skip ``count`` braced groups (``None``: every adjacent group). None if missing."""
    taken = 0
    while count is None or taken < count:
        start = pos if (count is None and taken) else _skip_space(text, pos)
        if start >= len(text) or text[start] != "{":
            break
        end = _group_end(text, start, "{")
        if end is None:
            return None
        pos, taken = end, taken + 1
    if count is not None and taken < count:
        return None
    return pos


def _command_end(text: str, pos: int, name: str, *, front: bool, standalone: bool) -> int | None:
    """End of one noise command starting after its name at ``pos``, or None."""
    if text.startswith("*", pos):
        pos += 1
    if front and name in FRONT_MATTER:
        return _skip_groups(text, _skip_options(text, pos), None)
    if name in _BARE:
        return _skip_options(text, pos) if name == "\\" else pos
    if name in _ONE_ARG or (standalone and name in _STANDALONE_ONE_ARG):
        return _skip_groups(text, pos, 1)
    if name in _TWO_ARGS:
        return _skip_groups(text, pos, 2)
    if name in _DIMENSION:
        match = _DIMENSION_RE.match(text, pos)
        return match.end() if match else None
    if standalone and name in _DEFINITIONS:
        start = _skip_space(text, pos)
        if text.startswith("\\", start):
            _, pos = _control(text, start)
        else:
            pos = _skip_groups(text, pos, 1)
            if pos is None:
                return None
        return _skip_groups(text, _skip_options(text, pos), 1)
    return None


def skip_noise(text: str, pos: int = 0, *, front: bool = False,
               standalone: bool = False) -> tuple[int, bool]:
    """Skip leading whitespace and noise commands from ``pos``.

    ``front`` also skips title-block commands (only valid at the top of the document).
    ``standalone`` also skips lone labels, macro definitions and stray braces; use it to
    ask whether a whole Sentence has any prose. Returns (end, skipped front matter).
    """
    saw_front = False
    while True:
        pos = _skip_space(text, pos)
        if pos >= len(text):
            return pos, saw_front
        if standalone and text[pos] in "{}":
            pos += 1
            continue
        if text[pos] != "\\":
            return pos, saw_front
        name, after = _control(text, pos)
        end = _command_end(text, after, name, front=front, standalone=standalone)
        if end is None:
            return pos, saw_front
        saw_front = saw_front or (front and name in FRONT_MATTER)
        pos = end


__all__ = ["FRONT_MATTER", "skip_noise"]
