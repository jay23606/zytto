"""The menu at the start of a session: with AI, with the dictionaries, or with both. It is only there while Zytto has more than one mode."""
from __future__ import annotations

import hmac
import json
import os
import subprocess
from contextlib import suppress
from pathlib import Path

from .. import STATE
from . import AI, MAX, OPTION

NUMBERS = Path(__file__).with_name("numbers.json")  # written by bench.code on GitHub, together with the table in README.md
_SHARE = {name: {what: f"{int(share)}%" for what, share in one.items()} for name, one in json.loads(NUMBERS.read_text(encoding="utf-8")).items()}
MODES = {AI: f"Documents (AI)\n  Best for names, companies, addresses: {_SHARE['Documents (AI)']['documents']} hidden. Dates stay readable",
         OPTION: f"Code (alpha)\n  Best for source code: {_SHARE['Code']['names']} of client names hidden. In documents {_SHARE['Code']['documents']}",
         MAX: f"Max (alpha)\n  Both, with dates and places: {_SHARE['Max']['documents']} in documents, {_SHARE['Max']['names']} in code. Slow"}
HEADER = ("How should Zytto hide your private data?\n"
          "Up/Down = choose   Enter = start   Esc = cancel\n"
          "Tested on invented data, no guarantee.\n"
          "A client called like a normal word, such as Bluebird? zytto hide")
FIRST = "\nDocuments and Max first download their AI models, 1.9 GB. Code does not."


class Choices:
    """What was chosen last in each folder. A contract must not be opened in the mode of the last code project."""

    def __init__(self, state: Path):
        self.file, self.state = state / "modes.json", state

    def _name(self, folder: Path) -> str:
        """The path of a folder can hold the name of a client, so only a keyed hash is saved."""
        from ..engine import load_key
        return hmac.digest(load_key(self.state), b"zytto/modes/v1\0" + os.fsencode(folder.resolve()), "sha256").hex()

    def _all(self) -> dict[str, str]:
        try:
            saved = json.loads(self.file.read_text(encoding="utf-8"))
            return saved if isinstance(saved, dict) else {}
        except (OSError, ValueError):  # the menu is shown in any case
            return {}

    def last(self, folder: Path) -> str:
        mode = self._all().get(self._name(folder))
        return mode if isinstance(mode, str) and mode in MODES else AI

    def save(self, folder: Path, mode: str) -> None:
        saved = self._all() | {self._name(folder): mode}
        with suppress(OSError):  # then the cursor stands on Documents next time
            self.file.write_text(json.dumps(saved), encoding="utf-8")


def show(first: str) -> str | None:
    """The mode that the user picked with the arrow keys, first is under the cursor. None after Esc."""
    from ..scan import FZF, fzf_env
    from ..setup import has_models
    if not FZF.exists():
        raise SystemExit("[zytto] setup is not complete. Run: zytto setup")
    modes = list(MODES)
    r = subprocess.run([str(FZF), "--sync", "--no-sort", "--no-multi", "--no-input", "--no-info", "--no-scrollbar", "--wrap", "--wrap-sign=  ", "--gap", "--gap-line= ", "--read0", "--layout=reverse", "--height=17", "--delimiter=\t", "--with-nth=2..",
                        f"--bind=start:pos({modes.index(first) + 1})", "--header", HEADER + ("" if has_models() else FIRST)],
                       input="\0".join(f"{mode}\t{text}" for mode, text in MODES.items()).encode(), stdout=subprocess.PIPE, env=fzf_env())
    if r.returncode == 130:
        return None
    mode = r.stdout.decode("utf-8", "replace").partition("\t")[0]
    if r.returncode or mode not in MODES:
        raise SystemExit(f"[zytto] the menu cannot be shown here. Start with {', '.join(MODES)}")
    return mode


def choose(folder: Path, state: Path = STATE) -> str | None:
    """The mode for a session in this folder. None if the user does not want to start."""
    choices = Choices(state)
    mode = show(choices.last(folder))
    if mode:
        choices.save(folder, mode)
    return mode
