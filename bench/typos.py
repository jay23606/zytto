"""Makes the lists of zytto/code/typos: the most usual words, the most usual first.

    uv run --with wordfreq python -m bench.typos

Only words that the dictionaries know and that cannot be a name. How usual they are comes from wordfreq, https://github.com/rspeer/wordfreq.
"""
from pathlib import Path

from zytto.code import dictionary

WORDS = 10_000


def main() -> None:
    import wordfreq
    languages = dictionary.load()
    for name, words in {dictionary.ALWAYS: languages.common, **languages.languages}.items():
        usual = [w for w in wordfreq.top_n_list(name, 5 * WORDS) if len(w) > 1 and w in words.all and w not in words.names][:WORDS]
        lines = [" ".join(usual[i:i + 20]) for i in range(0, len(usual), 20)]
        Path(dictionary.__file__).with_name("typos").joinpath(f"{name}.txt").write_text(
            "# Usual words, the most usual first: a typed word with one mistake becomes one of these. Made by bench/typos.py with the data of wordfreq\n"
            "# by Robyn Speer, https://github.com/rspeer/wordfreq, license CC BY-SA 4.0, which counts for this file too.\n" + "\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
