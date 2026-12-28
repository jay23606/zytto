"""Words. One that is in no dictionary is hidden, and a known word inside a longer one stays readable: HouseOfNAME_1a2b3c4d."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator

from ..privacy import _pieces
from ..spans import Span
from .dictionary import Dictionary, Words, normal
from .numbers import digits

_RUN = re.compile(r"(?:[^\W_][\u0300-\u036f]*)+")
_NOT = re.compile(r"n['\u2019]t(?![^\W_])", re.I)  # don't, won't
_OPTIONS = re.compile(r"(?<!\S)-[A-Za-z]{1,4}(?![\w-])")  # letters that each switch on something: tar -xzvf
# A word in a sentence: it stands alone, and a word stands next to it. A colon before it announces a value: client: fontana
_AFTER_A_WORD, _ENDS = re.compile(r"[^\W_](?:[,;]? \(?|['\u2019])$"), re.compile(r"[.,;:!?)]*(?:\s|\Z)")
_BEFORE_A_WORD, _STARTS = re.compile(r"[,;:]? [^\W\d_]"), re.compile(r"(?:\A|\s)$")


def hidden(view: str, shortest: int, dictionary: Dictionary, known: Callable[[str], bool]) -> Iterator[Span]:
    """known(value): was it hidden before in this session?"""
    options = {m.start() + 1 for m in _OPTIONS.finditer(view)}
    for start, end, here in dictionary.paragraphs(view):
        for run in _RUN.finditer(view, start, end):
            if run.start() not in options:
                yield from _in_run(run, shortest, _readable(run, here, dictionary.base, known))


def in_sentence(text: str, start: int, end: int) -> bool:
    before = max(0, start - 4)
    return bool(_AFTER_A_WORD.search(text, before, start) and _ENDS.match(text, end) or _STARTS.search(text, before, start) and _BEFORE_A_WORD.match(text, end))


def _readable(run: re.Match, here: Words, base: Words, known: Callable[[str], bool]) -> Callable[[str], bool]:
    """here: the words of the language of the paragraph. If only that language has a word:
    - What can be a name must stand in a sentence: la fontana, but not "fontana" or fontana_id, which can be a user or a client.
    - What another paragraph hid stays hidden, or this one would show what the placeholder stands for."""
    def readable(word: str) -> bool:
        return here.readable(word) and (base.readable(word) or not known(word) and (normal(word) not in here.names or in_sentence(run.string, *run.span())))
    return readable


def _in_run(found: re.Match, shortest: int, readable: Callable[[str], bool]) -> Iterator[Span]:
    """What is hidden in one run of letters and digits. Digits alone are found before."""
    run, start, end = found[0], *found.span()
    if run.isdigit() or readable(run) or _NOT.match(found.string, end - 1):  # GitHub, sha256
        return
    if any(c.isdigit() for c in run):
        parts = [m.span() for m in re.finditer(r"\d+|\D+", run)]
        letters = [run[a:b] for a, b in parts if not run[a].isdigit()]
        known = len(parts) <= 3 and all(readable(p[a:b]) for p in letters for a, b in _pieces(p))
        if known and digits(run) < shortest:  # utf8, 4B
            return
        if known and len(parts) == 2 and len(letters[0]) > 1:  # invoice2024: only the number is hidden
            yield from (Span(start + a, start + b, "ID", "word") for a, b in parts if run[a].isdigit())
        else:  # GX471KD, A123456
            yield Span(start, end, "ID", "word")
        return
    pieces, last = list(_pieces(run)), None
    ordinary = [readable(run[a:b].capitalize()) for a, b in pieces]
    # In renderWithHooks and IndexOutOfBoundsException a capital only starts the next word, so it is no sign of a name
    starts_a_word = run[0].islower() and ordinary[0] or sum(ordinary) > max(1, len(ordinary) - sum(ordinary))
    for a, b in pieces:
        if readable(run[a:b].lower() if starts_a_word else run[a:b]):
            continue
        if last and last.end == start + a:  # MarioRossi is one name
            last = Span(last.start, start + b, last.label, "word")
            continue
        if last:
            yield last
        last = Span(start + a, start + b, "NAME" if run[a].isupper() and not run[a:b].isupper() else "WORD", "word")
    if last:
        yield last
