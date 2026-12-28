"""A text in which something is blanked out. It keeps its length, so that every position stays the same."""
from __future__ import annotations

import re

from ..policy import PLACEHOLDER

_ESCAPE = re.compile(r"(?<![^\W_])[A-Za-z]:\\[^\s\"'<>|]*|(\\[nrtbf])")  # a line break in JSON or code: its letter is no part of the next word. In C:\\todd it is


def without(text: str, spans, mark: str = "\0") -> str:
    view = list(text)
    for s in spans:
        view[s.start:s.end] = mark * (s.end - s.start)
    return "".join(view)


def bare(text: str, tags) -> str:
    """The text without the placeholders of this session."""
    view = list(_ESCAPE.sub(lambda m: "\n\n" if m[1] else m[0], text).replace("\0", "\n"))  # /proc/1/environ has \0 between its lines
    for m in PLACEHOLDER.finditer(text):
        if m[0] in tags:
            view[m.start():m.end()] = "\0" * len(m[0])
    return "".join(view)


_BROKEN = re.compile(r"(?<=\d-)[ \t]*\r?\n([ \t]*)(?=\d+([-:])?)|(?<=[^\W\d_]{3})[ \t]*\r?(\n)[ \t]*(?=(?:19|20)\d\d(?!\d))")


def joined(view: str) -> tuple[str, list[int]]:
    """The text with everything in one piece that goes on in the next line, as in a narrow column of a PDF: 2031-04-\n   17, or April\n   2031.
    And where each of its characters stands in the view. Empty if there is none."""
    parts, places, end = [], [], 0
    for m in _BROKEN.finditer(view):
        line = view[view.rfind("\n", 0, m.start()) + 1:m.start() - 1]
        if m[2] and not m[1] and line.isdigit():  # the line numbers of grep: 101-\n102-
            continue
        parts.append(view[end:m.start()])
        places += range(end, m.start())
        if m[3]:
            parts.append(" ")
            places.append(m.start(3))
        end = m.end()
    if not end:
        return "", []
    return "".join(parts) + view[end:], places + list(range(end, len(view)))
