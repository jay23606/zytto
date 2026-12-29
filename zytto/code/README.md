# `--zytto-code` (alpha)

`--zytto-code`, for every client, is an experiment for source code. Without AI, it hides every word of the conversation that is in no dictionary, and every long number.
The normal mode does not use this folder. `--zytto-max` uses both: the engine then has the models and this mode, and hides what either of them finds.

| What | Where |
|---|---|
| Specific rules, and the settings of the general ones | [patterns](patterns/README.md) |
| Languages that people speak | [languages](languages/README.md) |
| Programming languages | [programming](programming/README.md) |
| The usual words that a typo is corrected to, in what the user types: `typos.py` | typos |
| Other words that stay readable: companies, software, commands, packages | [whitelist](whitelist/README.md) |

`menu.py` is the menu at the start of a session, where the user chooses this mode, the one with AI, or both.

`zytto config` shows every file. Untick what you don't want.

The code knows only general rules, one kind in each file: `numbers.py`, `pieces.py` (letters and digits in one piece), `words.py` and `rows.py` (names of several words).
`mode.py` puts them in order, after what the text says by itself, such as `password: …` or the column of a table. That part is shared with the normal mode.

`spelling.py` writes a hidden name in another way, such as `blue_river`, inside the local file tools.

## How to remove it

Everything is here, except a few lines elsewhere that use it. `tests/test_code.py` fails if another file of Zytto starts to use it.

1. Delete `zytto/code`, `tests/test_code.py`, `tests/test_code_projects.py`, `tests/test_code_operations.py`, `tests/test_code_lab.py`, `bench/code_lab/`, `bench/code.py`, `bench/codewords.*`, `bench/dictionary.py` and `bench/language.py`.
2. Search for `code_mode`, `engine.code`, `self.code`, `said`, `heard`, `as_text` and `without_typos` in `zytto/`, and delete these lines: in `cli.py` (with the menu), `engine.py`, `collect.py`, `policy.py`, `typed.py` and `formats/`. Remove `FILE_TOOLS` and the `identifier` argument from `restore.py` and `engine.py`.
3. Delete its lines in `README.md` and `GUIDE.md`.
