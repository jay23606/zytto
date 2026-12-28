"""One mistake in a word that the user typed: puhs becomes push. Otherwise the AI would see only a placeholder and could not follow the sentence.
Never in files, logs, quotes, code or after a technical word (git switch devel), and never for a word that the session hides already. The usual words of each language are in typos/*.txt."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .files import find

SHORTEST = 4  # letters. Shorter words are close to too many others
EVERYDAY = 2_000  # so many words of each language
LONG = 10  # from here on a word that is not usual counts too, if it is the only one that is close


@dataclass(frozen=True)
class File:
    key: str
    path: Path
    words: tuple[str, ...] = ()  # the most usual first
    error: str = ""

    @property
    def about(self) -> str:
        return f"a typed word with one mistake becomes one of these {len(self.words):,}"


def _read(key: str, path: Path) -> File:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as e:
        return File(key, path, error=" ".join(str(e).split()))
    return File(key, path, tuple(w.casefold() for line in lines for w in line.partition("#")[0].split()))


@lru_cache(1)
def files() -> tuple[File, ...]:
    return tuple(_read(key, path) for key, path in find("typos", ".txt"))


class Typos:
    def __init__(self, files, known: dict[str, frozenset[str]], right: frozenset[str]):
        """known: language -> all its words that cannot be a name. right: every word of the dictionaries, also of those that are switched off"""
        self.known, self.words = known, right
        self.usual: dict[str, dict[str, int]] = {}  # language -> word -> place in the list
        for f in files:
            places = self.usual.setdefault(f.path.stem, {})
            for word in f.words:
                places.setdefault(word, len(places))
        self.letters = {name: sorted({c for word in places for c in word}) for name, places in self.usual.items()}

    def everyday(self, word: str) -> bool:
        """ok, it and go are names of programs too, but in a message they are normal words."""
        return any(places.get(word, EVERYDAY) < EVERYDAY for places in self.usual.values())

    def right(self, word: str, language: str | None) -> str | None:
        """The usual word that is one mistake away, if there is only one or it is much more usual than the next."""
        if len(word) < SHORTEST or not word.islower() or word in self.words:
            return None
        names = [language] if language in self.usual else list(self.usual)
        cuts = [(word[:i], word[i:]) for i in range(len(word) + 1)]
        # Two swapped letters, one too many and one that is missing are more usual than a wrong one
        rare = set()
        for changed in (lambda _: (a + b[1] + b[0] + b[2:] for a, b in cuts if len(b) > 1),
                        lambda letters: (*(a + b[1:] for a, b in cuts if b), *(a + c + b for a, b in cuts for c in letters)),
                        lambda letters: (a + c + b[1:] for a, b in cuts if b for c in letters)):
            found = {}
            for name in names:
                for w in changed(self.letters[name]):
                    if w in self.known.get(name, ()):
                        rare.add(w)
                    if (place := self.usual[name].get(w)) is not None:
                        found[w] = min(place, found.get(w, place))
            if found:
                first, *others = sorted(found, key=found.get)
                return first if not others or found[others[0]] >= 2 * found[first] + 50 else None
        return rare.pop() if len(word) >= LONG and len(rare) == 1 else None
