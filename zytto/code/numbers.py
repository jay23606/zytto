"""Numbers. A long one can be somebody's: a phone, an account, a customer."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator

from ..spans import Span

# A number, or groups of digits that can be one: 0425 555 018, 1,250,000. In 10,20,30 each is a number of its own
_ROW = re.compile(r"(?<![^\W_])\+?(?:\((?=\d+\)))?\d+(?:(?:\) ?|[ ./\u00a0-]|,(?=\d{3}(?!\d)))\(?\d+)*(?![^\W_])")
_GROUP = re.compile(r"\d+")
# Numbers that need letters: 1e-9, 656.1KB, 480px, 0xFF12, #ff5733
_WITH_LETTERS = re.compile(r"(?<![\w.])(?:\d[\d.]*[eE][+-]?\d+|\d[\d.,]*[^\W\d_]{1,3}|0[xX][0-9a-fA-F]{1,6}|#(?:[0-9a-f]{3,6}|[0-9A-F]{3,6}))(?!\w)")


def digits(text: str) -> int:
    return sum(c.isdigit() for c in text)


def with_letters(view: str, shortest: int) -> Iterator[Span]:
    """What code writes as a number, although it has letters. The digits decide, as in any number."""
    return (Span(*m.span(), "ID", "word") for m in _WITH_LETTERS.finditer(view) if digits(m[0]) < shortest)


def hidden(view: str, shortest: int, known: Callable[[str], bool]) -> Iterator[Span]:
    """Every number with so many digits, but not those that everybody uses, such as 2147483647."""
    for row in _ROW.finditer(view):
        for number in _numbers(row):
            if digits(number[0]) >= shortest and not known(number[0]):
                yield Span(*number.span(), "ID", "word")


def _numbers(row: re.Match) -> list[re.Match]:
    """0425 555 018 is one number. But nobody leaves a single digit in the middle of one: 0 0 1200 630 are four. With - it is one: 48-002917-0."""
    groups = list(_GROUP.finditer(row.string, *row.span()))
    several = "-" not in row[0] and any(len(g[0]) == 1 for g in groups[1:]) and any(len(g[0]) > 1 for g in groups)
    return groups if several else [row]
