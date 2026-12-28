"""Names of several words: if one of them is hidden, the others in the row are hidden too."""
from __future__ import annotations

import re
from collections.abc import Iterator

from ..spans import Span
from .dictionary import Dictionary

NAME, NUMBER = "\1", "\2"  # what stands in the view for a hidden name and for a hidden number. HouseOf\1 stays as it is

# Words with a capital, short forms such as S.p.A., numbers
_PART = r"(?:[A-ZÀ-Þ](?:\.\w{1,3})+\.?|[A-ZÀ-Þ]\w{0,2}\.(?=[ ])|[A-ZÀ-Þ\x01][\w\x01'\u2019-]*|\x02+|\d\w*+(?![.,:]\d|[%+]))"
_ROW = re.compile(rf"(?<![\w\x01\x02/\\@.,-]){_PART}(?:[ ](?:&[ ])?{_PART})+(?![\w\x01\x02'\u2019-]*=)")  # not TOS in LEN=32 TOS=0, a key. \2 Evergreen \1, Bramble & Co. Retail \1, \1 M. \1
_READABLE = r"[A-ZÀ-Þ\d][^\s\x01\x02&-]*"
_WORD = re.compile(r"(?:(?<!\S)|(?<=['\u2019]))[A-ZÀ-Þ][a-zß-ÿ]+(?!\w)")  # Blue, but not LEFT JOIN or AppState
_SENTENCE = re.compile(r"[a-zß-ÿ][,)]? $")  # what stands before a name inside a sentence


class Rows:
    def __init__(self, dictionary: Dictionary, small_words: tuple[str, ...] = ()):
        """small_words: those that can stand inside a name, as in Bank of the West."""
        self.dictionary = dictionary
        link = rf"(?:(?:{'|'.join(map(re.escape, small_words)) or '(?!)'})[ ]){{0,2}}(?:[a-zß-ÿ]{{1,5}}['\u2019])?"  # Banca d'Italia
        self._linked = re.compile(rf"(?<![\w\x01\x02/\\@.,-]){_PART}(?:[ ](?:&[ ])?{link}{_PART})+")
        self._rest = re.compile(rf"(?<![^\s-]){_READABLE}(?:(?: & | |-){link}{_READABLE})*(?![^\s-])")  # what of a row is not hidden yet, without small words at its ends

    def beside_a_name(self, view: str) -> Iterator[re.Match]:
        """Redwood \\1 Systems"""
        return (row for row in _ROW.finditer(view) if NAME in row[0])

    def in_a_sentence(self, view: str) -> Iterator[re.Match]:
        """At least two words with a capital inside a sentence: at Bank of the West. The same name at the start of a line is found too."""
        names = {row[0] for row in self._linked.finditer(view) if _SENTENCE.search(view, max(0, row.start() - 4), row.start()) and self._can_be_a_name(row[0])}
        if names:
            yield from re.finditer(rf"(?<![^\W_])(?:{'|'.join(map(re.escape, sorted(names, key=lambda n: (-len(n), n))))})(?![^\W_])", view)

    def _can_be_a_name(self, row: str) -> bool:
        words = _WORD.findall(row)
        return len(words) > 1 and not any(map(self.dictionary.special, words))  # Microsoft Azure is no secret

    def hidden(self, rows: list[re.Match]) -> Iterator[Span]:
        """What of these rows is not hidden yet. Two of them can have the same words."""
        end = 0
        for a, b in sorted((row.start() + m.start(), row.start() + m.end()) for row in rows for m in self._rest.finditer(row[0])):
            if b > end:
                yield Span(max(a, end), b, "NAME", "word")
                end = b
