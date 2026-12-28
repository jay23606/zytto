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
