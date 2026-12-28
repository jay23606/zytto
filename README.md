<div align="center">

<h1>
<picture>
<source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/webinadvance/zytto/main/assets/logo-dark.svg">
<img src="https://raw.githubusercontent.com/webinadvance/zytto/main/assets/logo.svg" width="300" alt="Zytto">
</picture>
</h1>

### Your AI doesn't need to know who John Smith is

Zytto masks private data on your computer before Claude Code, Antigravity CLI and Codex CLI send it.<br>
The AI works with placeholders. You see the real values.

[![PyPI](https://img.shields.io/pypi/v/zytto?style=flat-square&labelColor=1b2240&color=22a5c4&label=pypi)](https://pypi.org/project/zytto/)
[![Tests](https://img.shields.io/github/actions/workflow/status/webinadvance/zytto/test.yml?branch=main&style=flat-square&labelColor=1b2240&label=tests)](https://github.com/webinadvance/zytto/actions/workflows/test.yml)
[![Linux, macOS, Windows](https://img.shields.io/badge/runs_on-Linux_%7C_macOS_%7C_Windows-7b3fa8?style=flat-square&labelColor=1b2240)](https://github.com/webinadvance/zytto#install)
[![License: MIT](https://img.shields.io/badge/license-MIT-7b3fa8?style=flat-square&labelColor=1b2240)](https://github.com/webinadvance/zytto/blob/main/LICENSE)

<img src="https://raw.githubusercontent.com/webinadvance/zytto/main/assets/code-mode.png" width="820" alt="The same log twice. Left, your log: IP addresses, email, name, phone, address, card, key, password and IBAN are readable. Right, what the AI sees: placeholders in their place, while times, the error, the file and the line stay.">

<sub>Real output of <code>--zytto-code</code>. The values in the log are invented.</sub>

<img src="https://raw.githubusercontent.com/webinadvance/zytto/main/assets/code-mode.gif" width="820" alt="Recording of a terminal. Left: Claude Code reads a log, explains why a payment failed and writes an email to the customer with her real name and address. Right: what the AI gets, with placeholders for every private value.">

<sub>A real session with invented data, sped up. Right: the log of what was sent, shortened.</sub>

</div>

You ask "Why can't John Smith log in?" Your AI tool opens `users.csv`, and his name, phone and password are on a server you don't control. With Zytto it gets `PERSON_7e4ee2b2`, and that is all it needs.

## Install

You need [Claude Code](https://code.claude.com/docs), [Antigravity CLI](https://antigravity.google/docs/cli/overview) or [Codex CLI](https://github.com/openai/codex), signed in, and about 3 GB of disk and memory.

**Linux and macOS** (Apple silicon)

```sh
curl -LsSf https://raw.githubusercontent.com/webinadvance/zytto/main/install.sh | sh
```

**Windows**

```powershell
powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/webinadvance/zytto/main/install.ps1 | iex"
```

## Use

Put `zytto` in front of the command you already use:

```sh
zytto claude
```

That's it. Private data is hidden by itself. If Zytto is not sure about something, a window asks you.

**New, for source code:** [`--zytto-code`](#experimental---zytto-code) finds client names inside your code, almost without a wait. Alpha.

**Help us test it:** start with `zytto claude --zytto-log`, work as usual, then run `zytto check`. It shows what got through and writes a report with invented values that you can [post here](https://github.com/webinadvance/zytto/issues/1). See also the [roadmap](https://github.com/webinadvance/zytto/issues/17).

## Commands

| Command | What it does |
|---|---|
| `zytto claude` | Starts Claude Code, anonymized |
| `zytto agy` | Starts Antigravity CLI, anonymized |
| `zytto codex` | Starts Codex CLI, anonymized (experimental) |
| `zytto mail` | Lets the AI search and read your mail, anonymized. It cannot send or delete |
| `zytto mcp` | Shows your MCP servers. Untick those you don't want to use |
| `zytto scan FOLDER` | Checks a folder and lets you pick what to hide |
| `zytto config` | Chooses what `--zytto-code` hides and which word lists it uses |
| `zytto check` | Looks for private data that got through in your last session with `--zytto-log`. Claude and Codex |
| `zytto watch` | Shows what really leaves your computer, for sessions started with `--zytto-log` |
| `zytto forget` | Removes one saved choice, `--all` removes all |
| `zytto clear` | Deletes everything Zytto saved: key, choices, mail password, cache and logs |
| `zytto update` | Installs the newest version |
| `zytto setup` | Repairs the installation. `--documents` adds PDFs and images |

## Options

Add them after `zytto claude`, `zytto agy` or `zytto codex`. The options of the client itself work too, such as `zytto claude --continue`.

| Option | What it does |
|---|---|
| `--no-review` | Never asks, only hides |
| `--zytto-strict` | Also hides all dates, all places and partial names |
| `--zytto-preview` | Shows you each request and waits for your OK |
| `--zytto-scan=FOLDER` | Checks a folder first, then starts |
| `--zytto-log` | Keeps a copy of what is sent, for `zytto watch` |
| `--zytto-images` | Sends images and PDFs as they are, **unchecked**. Claude only |
| `--zytto-code` | **Alpha, experimental.** For source code: hides every word that is in no dictionary, without AI. [More](#experimental---zytto-code) |
| `--zytto-type` | Lets the AI type real values into windows, but no passwords. Hyprland on Linux only |

## Good to know

> [!WARNING]
> This is a beta. **It finds most private data, not all of it.** Try it with invented examples first, and don't rely on it as your only protection.

- **Everything is checked on your computer.** The AI gets stand-ins such as `PERSON_7e4ee2b2`, and you see the real values.
- **Images and PDFs** are read on your computer. Only their text is sent, anonymized.
- **MCP servers** work and are anonymized. They get the names and contacts **you type**, so that they can search for them. Connectors added on claude.ai are off.
- **Shell commands** can receive real values, but no passwords. Read them before you approve.
- **Still visible**: what a text is about, also in the memory and CLAUDE.md that Claude Code sends every time, names of repositories, recent dates, and towns that stand alone.

## Experimental: `--zytto-code`

```sh
zytto claude --zytto-code   # or agy, or codex
```

Code is full of client names: in classes, paths and branches. AI models often take them for ordinary code and let them through.
This mode works the other way round: **it keeps what is known to be harmless and hides the rest.** No AI model, so it is almost instant.

**Typos are corrected.** A mistyped word is in no dictionary, so it would be hidden and the AI could not follow you. In what you type, in English and Italian, Zytto corrects most of them first: `puhs teh brnach` reaches the AI as `push the branch`. Files and logs are never changed.

| Your code | What the AI gets |
|---|---|
| `class FerrettoInvoice(Invoice):` | `class NAME_e0a4d14eInvoice(Invoice):` |
| `# ask Marco Ferretto, 059 1234567` | `# ask NAME_fa8a70cc NAME_e0a4d14e, ID_2c66cf2a` |
| `DB_PASSWORD=Tulip!77river` | `DB_PASSWORD=SECRET_dbcab6af` |
| `if (order.status === "paid") return total * 0.9;` | the same |

It knows English, Italian and more than 30 programming languages, and keeps numbers of up to 6 digits. The AI can read, edit and create files with the hidden names, also in a new spelling such as `ferretto_app.py`. `zytto config` shows every rule and word list, and you can untick each one.

> [!CAUTION]
> **Alpha.** It can change or disappear.
> - A name made of normal words, such as Bluebird, stays readable. [Add yours to a text file](https://github.com/webinadvance/zytto/blob/main/zytto/code/patterns/README.md) and it is hidden everywhere.
> - For mails, documents and customer data use the normal mode, which finds more.

<!-- code results -->
| Hidden by itself | `--zytto-code` | Normal mode |
|---|---|---|
| Private data in project files: SQL, .env, JSON, CSV, YAML, logs, diffs | 99.7% | 99.8% |
| Names of clients in source code | 94.4% | 33.3% |
| The same if the name is an ordinary word, such as Bluebird | 25.4% | 28.7% |
| Private data in documents | 86.0% | 97.6% |
| Harmless words of code hidden by mistake | 1.8% | 4.1% |
| Time for a new file of 10,000 characters | 0.05 s | 3.93 s |
<!-- /code results -->

**Can the AI still work?** We gave it invented tasks in 10 languages, from bug fixes and renames to reading logs, and compared every file with the right result:

| | Exactly right |
|---|---|
| Claude Code | 42 of 43 |
| Codex CLI | 16 of 16 |
| Antigravity CLI | 15 of 16, one ran out of time |

No placeholder was left in a file, and in the log tasks no private value left the computer. [Repeat it](https://github.com/webinadvance/zytto/blob/main/bench/code_lab/README.md)

## Test results

<!-- results -->
Version 0.3.0b28, 2026-12-27, invented people only.

| Tested on | Private values | Hidden by itself | Hidden, or it asks you |
|---|---|---|---|
| 400 public documents written by others | 1,659 | **97.1%** | 97.7% |
| 336 requests of our own test sessions | 2,015 | **99.8%** | 99.8% |

**By kind of data**, in the public documents:

| Kind | Values | Hidden by itself | |
|---|---|---|---|
| Names | 485 | `███████████████████░` | 95.2% |
| Companies | 372 | `███████████████████░` | 95.6% |
| Addresses | 188 | `███████████████████░` | 98.4% |
| Phones and emails | 251 | `████████████████████` | 100% |
| Birth dates | 39 | `████████████████████` | 100% |
| Bank data | 59 | `████████████████████` | 100% |
| User names | 161 | `███████████████████░` | 98.1% |
| Documents | 25 | `███████████████████░` | 96.0% |
| Passwords and keys | 79 | `███████████████████░` | 98.7% |

**Speed**, Linux x86_64, 24 threads, no GPU:

| What | Extra time |
|---|---|
| A usual turn | 0.2 s |
| A slow turn (1 in 20 takes longer) | 0.5 s |
| A new file of 10,000 characters | 3.7 s |
| Something it has seen before | 0.001 s |

**False alarms**: 44 in 152 KB of source code.

[All results, and how to repeat them](https://github.com/webinadvance/zytto/blob/main/GUIDE.md#how-much-it-catches)
<!-- /results -->

[Guide](https://github.com/webinadvance/zytto/blob/main/GUIDE.md) · [How it works](https://github.com/webinadvance/zytto/blob/main/GUIDE.md#how-it-works) · [Contributing](https://github.com/webinadvance/zytto/blob/main/CONTRIBUTING.md) · [Report a security problem](https://github.com/webinadvance/zytto/blob/main/SECURITY.md) · [MIT license](https://github.com/webinadvance/zytto/blob/main/LICENSE) · Made by [Matteo Maggiolini](https://matteomaggiolini.com)
