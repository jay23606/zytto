"""--zytto-code: only the words of its dictionaries stay readable, and short numbers. This is the order of the work. What each step finds:

    patterns/, and the rules of the normal mode     what the text says about itself, such as a password
    pieces.py, numbers.py, words.py, rows.py        the general rules
"""
from __future__ import annotations

import re
from functools import lru_cache

from .. import rules as fixed
from ..columns import is_caption
from ..policy import COMMON
from ..privacy import _long_ago, in_file_names
from ..spans import Span, merge
from . import config, dictionary, numbers, pieces, rules, words
from .rows import NAME, NUMBER, Rows
from .spelling import change, spell
from .view import bare, without

_TOLD = {"SECRET", "USERNAME", "PERSON", "ORG", "ADDRESS"}  # what the text around a value says, or the name of its column


@lru_cache(64)  # each text is read twice: to learn what is in it, and to rewrite it
def _told(view: str) -> tuple[Span, ...]:
    """Passwords, user names, companies and the columns of tables, as the rules of the normal mode find them."""
    out = []
    for s in fixed.detect(view):
        for part in re.finditer(r"^[^\0]+$|^[^\0]*\w(?=\0)|(?<=\0)\w[^\0]*", view[s.start:s.end]):  # what touches a placeholder can belong to it, but not "} or ;echo
            value = part[0]
            if s.label != "ORG":  # a company can end with a full stop, S.r.l., but another value ends before that of the sentence
                value = value.rstrip(".,;:")
            if s.label in _TOLD and value and value.lower() not in COMMON:
                out.append(Span(s.start + part.start(), s.start + part.start() + len(value), s.label, s.source))
    return tuple(out)


def _apart(spans, others) -> list[Span]:
    """The spans that touch none of the others."""
    return [s for s in spans if not any(o.start < s.end and s.start < o.end for o in others)]


class Mode:
    spell = staticmethod(spell)

    def __init__(self, rules: rules.Rules, dictionary: dictionary.Dictionary, hide: set[str] = frozenset()):
        """hide: the choices of the rules that the user ticked, such as dates."""
        self.rules, self.dictionary, self.hide = rules, dictionary, hide
        self.rows = Rows(dictionary, rules.small_words)
        self.in_rows = [self.rows.beside_a_name] * rules.names_in_a_row + [self.rows.in_a_sentence] * rules.names_in_a_sentence
        self.names = {"NAME", "PERSON", "ORG", "ADDRESS", *(r.name for r in rules.rules if r.listed)}

    def described(self, text: str, tags) -> list[Span]:
        """What the text says about itself, and what the files in patterns/ describe, such as an email. The engine hides these values everywhere, not
        only in this text. Not what the user can choose: today's date must not disappear from the instructions of the client."""
        view = bare(text, tags)
        found = [s for s in self._specific(view)[1] if s.source == "rules"]
        told = merge(view, [s for s in (*found, *_told(view)) if s.label in _TOLD and not self._ordinary(view[s.start:s.end])])
        return told + _apart((s for s in found if s.label not in _TOLD), told)

    def aliases(self, text: str, spans: list[Span]):
        """The name of a company in identifiers too: GreenFieldClient, green_field. Not one word alone, which can be a type or a state."""
        for span in spans:
            if span.label == "ORG" and span.source == "rules":
                word = text[span.start:span.end]
                if len(word) <= 100 and re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+)+", word):
                    yield word
                    for style in ("snake", "kebab", "pascal"):
                        yield change(style, word)

    def in_file_names(self, text: str, shown: set[str]) -> list[Span]:
        """What can be a name in the names of files, in the instructions of the client."""
        known = self.dictionary.base
        return in_file_names(text, shown | (known.all - known.names))

    def spans(self, text: str, known: list[Span], tags, hidden=frozenset()) -> list[Span]:
        """Everything that is hidden in the text. known: what is private for other reasons. tags: the placeholders of this session.
        hidden: the values behind them."""
        view, shortest, readable = bare(text, tags), self.rules.hide_from_digits, self.dictionary.base.readable
        known = self._widen(view, known)
        # A user name that is an ordinary word, such as /home/rose, is hidden only there
        known += _apart((s for s in merge(view, list(_told(view))) if self._ordinary(view[s.start:s.end])), known)
        view, found = self._specific(without(view, known))
        if self.rules.mixed_pieces:
            passwords = list(pieces.passwords(view))
            mixed = list(pieces.mixed(without(view, passwords), shortest, readable))
            view, found = without(view, passwords + mixed), found + passwords + mixed
        long = list(numbers.hidden(view, shortest, readable))
        view = without(view, long)
        unknown = list(words.hidden(without(view, numbers.with_letters(view, shortest)), shortest, self.dictionary, hidden.__contains__))
        names = [s for s in (*known, *found, *unknown) if s.label in self.names or s.label == "WORD" and text[s.start].isupper()]
        view = without(without(without(view, unknown), names, NAME), long, NUMBER)
        return [*known, *found, *long, *unknown, *self.rows.hidden([row for step in self.in_rows for row in step(view)])]

    def _ordinary(self, value: str) -> bool:
        """password: window is hidden there, but the word window not in the whole session."""
        return value.islower() and self.dictionary.base.readable(value)

    def _specific(self, view: str) -> tuple[str, list[Span]]:
        """What the files in patterns/ describe. Returns the text without it, and what of it is hidden: the rest is what the user wants to read."""
        out = []
        for rule in self.rules.rules:
            found = []
            for m in rule.regex.finditer(view):
                a, b = m.span(1) if rule.regex.groups and m[1] else m.span()
                if a < b and "\0" not in view[a:b] and not (rule.name == "SECRET" and fixed.is_code(view[a:b]) or rule.name == "ORG" and not rule.listed and is_caption(view[a:b])):
                    found.append(Span(a, b, rule.name, "word" if rule.choice else "rules"))
                    if not rule.readable and (not rule.choice or rule.choice in self.hide or rule.old and _long_ago(view[a:b])):
                        out.append(found[-1])
            view = without(view, found) if found else view
        return view, out

    def _widen(self, view: str, known: list[Span]) -> list[Span]:
        """A known value that is only a part of what the files describe, such as a name in an email, gives way to the whole."""
        if not known:
            return []
        held = bytearray(len(view))
        for s in known:
            held[s.start:s.end] = b"\1" * (s.end - s.start)
        for whole in self._specific(view)[1]:
            if any(held[whole.start:whole.end]):
                inside = [s for s in known if s.start < whole.end and whole.start < s.end]
                if all(whole.start <= s.start and s.end <= whole.end and s.label != "SECRET" for s in inside):
                    known = [s for s in known if s not in inside] + [whole]
        return list(known)


def load() -> Mode:
    """With what the user chose in zytto config."""
    hide, off = config.load()
    found = rules.load(off)
    return Mode(found, dictionary.load(off), hide & found.choices.keys())
