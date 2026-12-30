"""--zytto-code: only the words of its dictionaries stay readable, and short numbers. This is the order of the work. What each step finds:

    patterns/, and the rules of the normal mode     what the text says about itself, such as a password
    pieces.py, numbers.py, words.py, rows.py        the general rules
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from functools import lru_cache

from .. import rules as fixed
from ..columns import is_caption
from ..policy import COMMON
from ..privacy import _long_ago, in_file_names
from ..spans import Span, merge
from . import config, dictionary, numbers, pieces, rules, typos, words
from .files import used
from .rows import NAME, NUMBER, Rows
from .spelling import change, spell
from .view import bare, joined, without

_QUOTED = re.compile(r"""```.*?(?:```|\Z)|`[^`\n]*`|"[^"\n]*"|“[^”\n]*”|‘[^’\n]*’|(?<!\w)'[^'\n]*'(?!\w)""", re.S)  # code, and names of files with spaces
_WORD, _CLAUSE = re.compile(r"(?<![^\s(])[a-z][\w.+-]*(?= )"), re.compile(r"(?:(?![,;.!?](?:\s|\Z)).)*")  # git switch devel, then
_FIRST = re.compile(r"(?:\A|[\n.!?])\s*(?:\d+[.)] |- )?\Z")  # of a sentence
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
    held = bytearray(max((o.end for o in others), default=0))
    for o in others:
        held[o.start:o.end] = b"\1" * (o.end - o.start)
    return [s for s in spans if not any(held[s.start:s.end])]


def _fused(spans: list[Span]) -> list[Span]:
    """Spans that overlap become one: a number that goes on in the next line, and the part of it that was found alone."""
    out: list[Span] = []
    for s in sorted(spans, key=lambda s: (s.start, -s.end)):
        if out and s.start < out[-1].end:
            p = out[-1]
            best = min(p, s, key=lambda x: (x.label != "SECRET", x.start - x.end))
            s = Span(p.start, max(p.end, s.end), best.label, best.source)
            out.pop()
        out.append(s)
    return out


class Mode:
    spell = staticmethod(spell)

    def __init__(self, rules: rules.Rules, dictionary: dictionary.Dictionary, hide: set[str] = frozenset(), typos: typos.Typos | None = None):
        """hide: the choices of the rules that the user ticked, such as dates."""
        self.rules, self.dictionary, self.hide, self.typos = rules, dictionary, hide, typos
        self._specific = lru_cache(64)(self._specific)  # each text is looked at more than once
        self.corrected: dict[str, str] = {}  # message -> what is sent instead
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
            if span.label == "ORG":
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
        broken = self._over_lines(view, shortest, readable)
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
        return _fused([*known, *found, *long, *unknown, *broken, *self.rows.hidden([row for step in self.in_rows for row in step(view)])])

    def with_models(self, text: str, known: list[Span], tags, hidden=frozenset()) -> list[Span]:
        """For --zytto-max. What the models find can end in the middle of a date or a number: so also all that is hidden without them."""
        return _fused([*known, *self.spans(text, known, tags, hidden), *self.spans(text, [], tags, hidden)])

    def without_typos(self, text: str, own: str, engine) -> str:
        """A message with small mistakes of the user corrected, see typos.py. own: the part that the user typed. A long one is a pasted text.
        The same message stays the same in the whole session."""
        if not self.typos or not own or len(own) >= 4000 or own not in text:
            return text
        if text not in self.corrected:
            with engine.lock:
                hidden = {w for v in (*engine.by_value, *engine.chosen) for w in (v.casefold(), *re.findall(r"\w+", v.casefold()))}
            view = _QUOTED.sub(lambda m: "\0" * len(m[0]), bare(own, engine.by_tag))
            commands = [m.start() for m in _WORD.finditer(view) if m[0] in self.dictionary.whitelist.all and not self.typos.everyday(m[0])]
            view = without(view, [Span(a, self._command_end(view, a), "", "") for a in commands])
            language, out, pos = self.dictionary.language(own), [], 0
            for s in words.hidden(view, self.rules.hide_from_digits, self.dictionary, hidden.__contains__):
                word, first = own[s.start:s.end], own[s.start].isupper() and _FIRST.search(view, 0, s.start)  # Puhs it now
                # A name that the session knows is no mistake, and neither is a value: client: fontana
                if (s.label == "WORD" or first) and word.casefold() not in hidden and words.in_sentence(view, s.start, s.end) and view[max(0, s.start - 9):s.start].rstrip()[-1:] != ":" \
                        and (right := self.typos.right(word[0].lower() + word[1:] if first else word, language, typos.EVERYDAY if first else None)):
                    out += [own[pos:s.start], right.capitalize() if first else right]
                    pos = s.end
            self.corrected[text] = text.replace(own, "".join(out) + own[pos:], 1)
        return self.corrected[text]

    def _command_end(self, view: str, start: int) -> int:
        """git switch devel and tell me: a command ends where the sentence goes on."""
        end = _CLAUSE.match(view, start).end()
        return next((m.start() for m in _WORD.finditer(view, start, end) if m.start() > start and self.typos.everyday(m[0], typos.LINKS)), end)

    def _ordinary(self, value: str) -> bool:
        """password: window is hidden there, but the word window not in the whole session."""
        return value.islower() and self.dictionary.base.readable(value)

    def never_a_name(self, word: str) -> bool:
        """mail, but not conti, which is also a surname, and not Mail."""
        return self._ordinary(word) and word not in self.dictionary.base.names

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

    def _over_lines(self, view: str, shortest: int, readable) -> Iterator[Span]:
        """Dates and numbers that are broken at the end of a line."""
        whole, places = joined(view)
        rest, found = self._specific(whole)
        for s in (*found, *numbers.hidden(rest, shortest, readable)):
            start, end = places[s.start], places[s.end - 1] + 1
            if end - start > s.end - s.start:
                yield Span(start, end, s.label, s.source)

    def _widen(self, view: str, known: list[Span]) -> list[Span]:
        """A known value that is only a part of what the files describe, such as a name in an email, gives way to the whole."""
        if not known:
            return []
        holder: list[Span | None] = [None] * len(view)  # of each character
        for s in known:
            holder[s.start:s.end] = [s] * (s.end - s.start)
        left = dict.fromkeys(known)
        for whole in self._specific(view)[1]:
            inside = {s for s in holder[whole.start:whole.end] if s}
            if inside and all(whole.start <= s.start and s.end <= whole.end and s.label != "SECRET" for s in inside):
                for s in inside:
                    left.pop(s, None)
                left[whole] = None
                holder[whole.start:whole.end] = [whole] * (whole.end - whole.start)
        return list(left)


def load(everything: bool = False) -> Mode:
    """With what the user chose in zytto config. everything: hide all that can be chosen, such as dates."""
    hide, off = config.load()
    found = rules.load(off)
    words_ = dictionary.load(off)
    spoken = {dictionary.ALWAYS: words_.common, **words_.languages}
    return Mode(found, words_, set(found.choices) if everything else hide & found.choices.keys(), typos.Typos(used(typos.files(), off), {name: w.all - w.names for name, w in spoken.items()},
                                                                      frozenset().union(*(words for f in dictionary.files() for words in (f.plain, f.names))), words_.whitelist.all))
