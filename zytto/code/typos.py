"""Mistakes in a word that the user typed: puhs becomes push. Otherwise the AI would see only a placeholder and could not follow the sentence.
Never in files, logs, quotes, code or in a command (git switch devel), and never for a word that the session hides already. The usual words of each language are in typos/*.txt."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .files import find

LINKS = 45       # so many words of each language only link others: and, the, with
ALWAYS = 300     # and so many are used all the time
EVERYDAY = 2_000
USUAL = 10_000   # the rest of a list is only for the most frequent mistakes
LONGEST = 25     # letters. A longer piece is no word
LONG = 10        # letters. From here on a word that is in no list counts too, if it is the only one that is close


@dataclass(frozen=True)
class File:
    key: str
    path: Path
    words: tuple[str, ...] = ()  # the most usual first
    names: tuple[str, ...] = ()  # written with - in front: they look like a mistake, but are used themselves, such as matteo
    error: str = ""

    @property
    def about(self) -> str:
        return f"a typed word with a mistake becomes one of these {len(self.words):,}"


def _read(key: str, path: Path) -> File:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as e:
        return File(key, path, error=" ".join(str(e).split()))
    words = [w.casefold() for line in lines for w in line.partition("#")[0].split()]
    return File(key, path, tuple(w for w in words if w[0] != "-"), tuple(w[1:] for w in words if w[0] == "-"))


@lru_cache(1)
def files() -> tuple[File, ...]:
    return tuple(_read(key, path) for key, path in find("typos", ".txt"))


def _swapped(word: str) -> Iterator[str]:
    return (word[:i] + word[i + 1] + word[i] + word[i + 2:] for i in range(len(word) - 1))


def _one_more_or_less(word: str, letters) -> Iterator[str]:
    yield from (word[:i] + word[i + 1:] for i in range(len(word)))
    yield from (word[:i] + c + word[i:] for i in range(len(word) + 1) for c in letters)


def _another(word: str, letters) -> Iterator[str]:
    return (word[:i] + c + word[i + 1:] for i in range(len(word)) for c in letters)


def _mask(word: str) -> int:
    """Which letters it has, to leave out quickly what cannot be close."""
    mask = 0
    for c in word:
        mask |= 1 << ord(c) % 64
    return mask


def _mistakes(a: str, b: str) -> int:
    """How many letters are missing, too many or swapped, also with another mistake in between: geebnral (the distance of Damerau and Levenshtein)."""
    far = len(a) + len(b)
    steps = [[far] * (len(b) + 2), [far, *range(len(b) + 1)], *([far, i, *[0] * len(b)] for i in range(1, len(a) + 1))]
    seen: dict[str, int] = {}
    for i, x in enumerate(a, 1):
        same = 0
        for j, y in enumerate(b, 1):
            k = seen.get(y, 0)
            swapped = steps[k][same] + i - k + j - same - 1
            if x == y:
                same = j
            steps[i + 1][j + 1] = min(steps[i][j] if x == y else far, steps[i + 1][j] + 1, steps[i][j + 1] + 1, swapped)
        seen[x] = i
    return steps[-1][-1]


class Typos:
    def __init__(self, files, known: dict[str, frozenset[str]], right: frozenset[str], technical: frozenset[str] = frozenset()):
        """known: language -> all its words that cannot be a name. right: every word of the dictionaries, also of those that are switched off.
        technical: names of programs and the like, such as readme"""
        self.known, self.words = known, right
        self.usual: dict[str, dict[str, int]] = {}  # language -> word -> place in the list
        self.names = {name for f in files for name in f.names}
        self.technical = {w: USUAL for w in technical if len(w) > 4}
        for f in files:
            places = self.usual.setdefault(f.path.stem, {})
            for word in f.words:
                places.setdefault(word, len(places))
        self.nearly: dict[tuple[str, str], list[tuple[str, int]]] = {}  # (language, first letter) -> its everyday words
        for name, places in self.usual.items():
            for word in list(places)[:EVERYDAY]:
                if len(word) > 3:
                    self.nearly.setdefault((name, word[0]), []).append((word, _mask(word)))
        self.letters = {name: sorted({c for word in list(places)[:USUAL] for c in word}) for name, places in self.usual.items()}

    def everyday(self, word: str, most: int = EVERYDAY) -> bool:
        """ok, it and go are names of programs too, but in a message they are normal words."""
        return any(places.get(word, most) < most for places in self.usual.values())

    def _twice(self, word: str, language: str) -> Iterator[str]:
        """Words with two mistakes less. The first letter is nearly always right."""
        mask = _mask(word)
        return (w for w, m in self.nearly.get((language, word[0]), ()) if abs(len(w) - len(word)) < 3 and (m & ~mask).bit_count() < 2 and _mistakes(word, w) == 2)

    def right(self, word: str, language: str | None, most: int | None = None) -> str | None:
        """The word that was meant, if there is only one or it is much more usual than the next. most: only one of so many usual words."""
        if not 3 <= len(word) <= LONGEST or not word.islower() or word in self.words:
            return None
        names = [language] if language in self.usual else list(self.usual)
        careful = ALWAYS if len(word) == 3 else EVERYDAY if word in self.names else most
        # The most frequent mistakes first
        steps = [(lambda _: _swapped(word), careful)]
        if len(word) > 3 and word not in self.names:
            steps += [(lambda name: _one_more_or_less(word, self.letters[name]), most), (lambda name: _another(word, self.letters[name]), min(most or USUAL, USUAL))]
            if len(word) > 5:
                steps.append((lambda name: self._twice(word, name), EVERYDAY))
        rare = set()
        for number, (changed, last) in enumerate(steps):
            found = {}
            for name in names:
                places, known = self.usual[name], self.known.get(name, ())
                for w in changed(name):
                    if number < 3 and w in known:
                        rare.add(w)
                    place = places.get(w, self.technical.get(w) if number == 0 else None)
                    if place is not None and (last is None or place < last):
                        found[w] = min(place, found.get(w, place))
            if found:
                first, *others = sorted(found, key=found.get)
                return first if not others or found[others[0]] >= 2 * found[first] + 50 else None
        return rare.pop() if len(word) >= LONG and len(rare) == 1 and word not in self.names and most is None else None
