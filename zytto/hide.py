"""zytto hide [WORD ...]
zytto hide --list

Words that are always hidden, in every mode: clients, projects or places whose name is an ordinary word, such as Bluebird or "Green Valley".
Without a word it asks for them, one per line, so that they do not stay in the history of your shell.
--list shows what is always hidden. Untick a line to remove it.
The words are saved encrypted on this computer. They count from the next session.
"""
from __future__ import annotations

import sys

from . import scan

SHORTEST = 3  # two letters stand in half of all words that programs use


def add(words: list[str]) -> int:
    """Returns how many are new. Raises SystemExit before anything is saved if one cannot be used."""
    words = [w for w in map(scan.tidy, words) if w]
    if any(len(w) < SHORTEST for w in words):
        raise SystemExit(f"[zytto] a word needs at least {SHORTEST} characters. Nothing was saved")
    known = {value.casefold() for value in scan.load()["hide"]}
    new = {w.casefold(): w for w in words if w.casefold() not in known}
    if new:
        scan.decide([], [{"value": w, "label": "MANUAL"} for w in new.values()])
    return len(new)


def ask() -> list[str]:
    print("Words to hide always, one per line. An empty line ends.")
    words = []
    try:
        while word := input("> ").strip():
            words.append(word)
    except EOFError:  # Ctrl-D ends a list too
        print()
    return words


def choose() -> int:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):  # a program that reads this could send it to somebody
        raise SystemExit("[zytto] the list is only shown in a terminal")
    words = sorted(scan.load()["hide"], key=str.casefold)
    if not words:
        print("Nothing is saved yet. Add words with: zytto hide")
        return 0
    if not scan.FZF.exists():
        raise SystemExit("[zytto] setup is not complete. Run: zytto setup")
    lines = ["".join(c if c.isprintable() else " " for c in word) for word in words]
    answer = scan.tick(lines, list(range(len(words))), "Always hidden, in every mode. Untick = remove it from this list.\n"
                       "Space or click = tick   Enter = save   Esc = cancel", add=False)
    if answer is None:
        print("Nothing changed.")
        return 0
    gone = set(words) - {words[n] for n in answer[2]}
    with scan.locked():
        store = scan.load()
        scan.save(store | {"hide": {word: label for word, label in store["hide"].items() if word not in gone}})
    print(f"Saved, {len(answer[2])} of {len(words)} stay hidden. This counts from the next session.")
    return 0


def main(args: list[str]) -> int:
    if args == ["--list"]:
        return choose()
    if any(a.startswith("-") for a in args):
        print(__doc__)
        return 0 if args[0] in ("-h", "--help") else 2
    try:
        new = add(args or (ask() if sys.stdin.isatty() else sys.stdin.read().splitlines()))
    except KeyboardInterrupt:
        print("\nNothing was saved.")
        return 1
    print(f"{new} new, always hidden from the next session. To see or remove them: zytto hide --list")
    return 0
