"""Makes the lists of zytto/code/typos: the most usual words, the most usual first.

    uv run --with wordfreq python -m bench.typos

Only words that the dictionaries know and that cannot be a name. With - in front: what looks like a mistake but is used a lot itself, nearly always a name. How usual they are comes from wordfreq, https://github.com/rspeer/wordfreq.
"""
from pathlib import Path

from zytto.code import dictionary, typos

WORDS, NAMES = 20_000, 30_000


def main() -> None:
    import wordfreq
    languages = dictionary.load()
    spoken = {dictionary.ALWAYS: languages.common, **languages.languages}
    right = frozenset().union(*(words for f in dictionary.files() for words in (f.plain, f.names)))
    for name, words in spoken.items():
        usual = [w for w in wordfreq.top_n_list(name, 10 * WORDS) if len(w) > 1 and w in words.all and w not in words.names][:WORDS]
        path = Path(dictionary.__file__).with_name("typos") / f"{name}.txt"
        check = typos.Typos([typos.File(name, path, tuple(usual))], {}, right)
        usual += [f"-{w}" for w in wordfreq.top_n_list(name, NAMES) if len(w) > 3 and w.isalpha() and check.right(w, name)]
        lines = [" ".join(usual[i:i + 20]) for i in range(0, len(usual), 20)]
        path.write_text(
            "# Usual words, the most usual first: a typed word with a mistake becomes one of these. Made by bench/typos.py with the data of wordfreq\n"
            "# by Robyn Speer, https://github.com/rspeer/wordfreq, license CC BY-SA 4.0, which counts for this file too.\n" + "\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
