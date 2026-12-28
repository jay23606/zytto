"""--zytto-code, ALPHA: for source code. In the conversation only the words of dictionaries stay readable. No AI looks at it.

    files.py       finds the text files: those of this folder and those of the user
    rules.py       patterns/*.toml    what a specific kind of data looks like, and the settings of the general rules
    dictionary.py  languages/*.txt, programming/*.txt and whitelist/*.txt    the words that stay readable
    mode.py        the general rules, which use the other two
    config.py      zytto config: which files count

The code holds nothing specific: no list of names, companies, streets or kinds of numbers. That belongs in the text files.
The rest of Zytto uses only what is in this file, and the Mode that start() puts into the engine. README.md says how to remove it all.
"""
from __future__ import annotations

OPTION = "--zytto-code"
WORDS = ["NAME", "WORD"]  # the placeholders of words that no dictionary has, with a capital or without
IN_USE = "ALPHA, only words of the dictionaries are readable, no AI"
NOTE = (
    " In this session only common words and words of programming are readable. NAME_ and WORD_ placeholders stand for any other word, with a capital or without, "
    "and often for one part of a longer name, as in HouseOfNAME_1a2b3c4d or get_WORD_1a2b3c4d.py. Many are harmless words, code or another language. "
    "ID_ placeholders often stand for long numbers. Write them exactly as they are, also inside longer names, and never guess what they stand for."
    " For a NEW spelling of a masked name in file tool arguments, use {{lower:NAME_1a2b3c4d}} to lowercase the real name locally. "
    "Example path of a new file: src/{{lower:NAME_1a2b3c4d}}/index.ts. Also supported: upper, snake, camel, pascal, kebab. "
    "Use this syntax only for deliberate conversions in file tools, never in shell commands or replies. Copy existing tags unchanged. "
    "Resolve project-relative paths from the working directory unless an explicit relative prefix or the project says otherwise.")


def labels() -> list[str]:
    """Every placeholder that this mode can make, also those of files that the user added."""
    from . import rules
    return list(dict.fromkeys(WORDS + rules.names()))


def check(options: set[str]) -> None:
    """Raises SystemExit if the option does not work here."""
    if options & {"--zytto-strict", "--zytto-images"}:
        raise SystemExit(f"[zytto] {OPTION} cannot be combined with --zytto-strict or --zytto-images")


def start(engine) -> str:
    """From now on the Mode decides what of the conversation is hidden. Returns what to tell the user."""
    from . import config, mode
    from .identity import identity
    engine.code = mode.load()
    engine.hide_always(identity(engine.code.dictionary.base.all))
    off = config.load()[1]
    return ("ALPHA, for source code: names made of normal words stay readable. Use the normal mode for mails, documents and customer data. "
            f"Also hidden: {', '.join(sorted(engine.code.hide)) or 'nothing ticked'}. Files not used: {', '.join(sorted(off)) or 'none'}. To change it: zytto config")
