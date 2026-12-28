"""zytto config

Choose what sessions with --zytto-code (alpha) hide besides unknown words and long numbers, and which files they use:
rules, languages, programming languages and whitelists. What is in them: the README.md files in the folder zytto/code.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

from .. import DATA

FILE = DATA / "zytto" / "config.json"  # not in STATE: these are settings and hold no private value, so zytto clear leaves them
KINDS = {"patterns": "Rules", "languages": "Words", "programming": "Code ", "whitelist": "Allow", "typos": "Typos"}  # folder -> how the list calls its files


def load() -> tuple[set[str], set[str]]:
    """(choices that the user ticked, files that the user unticked). A new file is used until the user unticks it."""
    try:
        saved = json.loads(FILE.read_text(encoding="utf-8"))
        return {name for name, on in saved["hide"].items() if on is True}, {str(key) for key in saved.get("off", [])}
    except FileNotFoundError:
        return set(), set()
    except (OSError, ValueError, KeyError, AttributeError, TypeError):  # never show silently what the user wants hidden
        raise SystemExit(f"[zytto] {FILE} cannot be read. Delete it and run: zytto config") from None


def save(hide: set[str], off: set[str]) -> None:
    FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, part = tempfile.mkstemp(prefix="config-", dir=FILE.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"hide": dict.fromkeys(sorted(hide), True), "off": sorted(off)}, f)
    os.replace(part, FILE)


def rows() -> list[tuple[str, str, bool, str]]:
    """(hide or file, name, ticked, line)"""
    from . import dictionary, rules, typos
    hide, off = load()
    files = [*rules.files(), *dictionary.files(), *typos.files()]
    short = {f.key: f.key.partition("/")[2] for f in files}
    width = max(map(len, short.values()), default=0)
    return [("hide", name, name in hide, f"Hide   {line}") for name, line in rules.choices(rules.files()).items()] + [
        ("file", f.key, f.key not in off, f"{KINDS[f.key.partition('/')[0]]}  {short[f.key]:<{width}}  " + (f"MISTAKE: {f.error}" if f.error else f.about)) for f in files]


def main(args: list[str]) -> int:
    if args:
        print(__doc__)
        return 0 if args[0] in ("-h", "--help") else 2
    found = rows()
    lines = ["".join(c if c.isprintable() else " " for c in line) for *_, line in found]
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(*(f"[{'x' if row[2] else ' '}] {line}" for row, line in zip(found, lines)), sep="\n")
        return 0
    from ..scan import FZF, tick
    if not FZF.exists():
        raise SystemExit("[zytto] setup is not complete. Run: zytto setup")
    answer = tick(lines, [n for n, row in enumerate(found) if row[2]],
                  "For --zytto-code. Hide: ticked = hidden, not ticked = the AI can read it.\n"
                  "Rules: ticked = the file is used. Without it only the general rules decide: unknown words and longer numbers are hidden.\n"
                  "Words, Code and Allow: ticked = the words in the file stay readable. A language counts only in paragraphs written in it, English always.\n"
                  "Typos: ticked = a small mistake in what you type is corrected, so that the AI can read the word.\n"
                  "Space or click = tick   Ctrl-A = all   Ctrl-D = none   Enter = save   Esc = cancel", add=False)
    if answer is None:
        print("Nothing changed.")
        return 0
    on = {found[n][:2] for n in answer[2]}
    save({name for kind, name, *_ in found if (kind, name) in on and kind == "hide"}, {name for kind, name, *_ in found if (kind, name) not in on and kind == "file"})
    print("Saved. This counts from the next session with --zytto-code.")
    return 0
