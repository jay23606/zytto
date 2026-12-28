# Code mode lab for Claude Code

This is an opt-in coding benchmark. All contacts, tenants, accounts and passwords are invented.
The local test fixture is a broken settlement gateway with Python, SQLite, TypeScript, JavaScript,
Go, Rust, Java, C, Ruby and shell components. The same seed starts each case. The generator
adds case-specific files, including lookalike paths and a large generated table, to a temporary
Git repository. The shell cases use a local index. No commits or remotes are used.

## Running it

From the repository root, offline tests need only the project test environment.

```sh
.venv/bin/python -m unittest tests.test_code_lab tests.test_code_operations tests.test_code tests.test_code_projects
```

The live command **uses the Claude subscription**. It needs the local editable Zytto CLI, existing
setup assets, Claude Code signed in with Opus 5.6, Git and Linux. For verification and the two
local test commands, install bubblewrap and enable user namespaces. Runtime checks use Python
with SQLite, Node with native TypeScript support, Go, Rust, GCC, JDK 17+, Ruby and POSIX sh.
The sandbox expects the toolchains under /usr. Runtime execution of TypeScript does not type-check it.

```sh
.venv/bin/python -m bench.code_lab.live --live results/code-lab/new
.venv/bin/python -m bench.code_lab.verify results/code-lab/new
```

To select cases, give the same list to both commands. Use a fresh output directory for each run.

```sh
.venv/bin/python -m bench.code_lab.live --live results/code-lab/targeted paths large migration contract
.venv/bin/python -m bench.code_lab.verify results/code-lab/targeted paths large migration contract
```

## Other clients

`--client codex` or `--client agy` runs the same cases there, with the subscription of that client. They edit only the temporary project and get no MCP servers. `clients.py` holds how each one starts.
The cases debug, rank and diff need a list of allowed commands, which only Claude Code has.

## What is measured

- The CLI is the sibling of the invoking Python executable. It runs `zytto claude --zytto-code --no-review --zytto-log --model claude-opus-5-6 --effort medium` in print mode with restricted settings, strict MCP configuration and no session persistence. Each session has a fresh Zytto data directory using the bundled dictionaries and a link to the installed setup assets.
- Claude can use Read, Glob, Grep, Edit and Write. The debug, rank and diff cases also offer Bash with a narrow allow list for `git diff` and, where needed, `run-checks`. The latter runs a fixed check on a copy inside an offline bubblewrap sandbox. Debug and rank begin with an intentionally failing check. The original source checkout never serves as the model's working directory.
- `session.json` records aggregate request status, observed model and effort, deduplicated tool calls, errors, visible marker matches, the restored answer, changes and placeholder residue. Raw request logs are temporary. Keep the saved answers and edited trees local. The CLI cost field is a list-price estimate.
- The verifier compares all filenames and file bytes against the original tree, restricts the changed set, checks header comments, and uses exact patches, parsed data or sandboxed executable tests. A session flag also fails the strict score, even if its output passed. A successful CLI exit alone cannot pass verification. The final edited tree is under each case's `gateway/` directory.
- `visible` is a case-insensitive substring screen for synthetic markers. A match can be incidental. Absence of a match cannot establish complete privacy. The `symbols` case measures the original identifiers directly in a captured Read result, excluding the common suffix `Limit`. Its privacy score is separate from edit success.

## Case map

| Cases | What can go wrong |
|---|---|
| python, sql, debug | Duplicate IDs across accounts, invalid statuses, zero totals, refunds, diagnostics and re-testing |
| config, path, rename, create, directory | Contact copying, unchanged password, mixed class and import renames, file creation, case-sensitive company grouping |
| ts, cache, go, rust, java, c, ruby, shell, normal | Stable ordering, promise sharing, interval aliasing, arithmetic overflow, exact allocation, binary search, rounding and shell quoting |
| ports1 through ports6 | Edit 33 declaration fragments across the named dictionary groups plus C++ and TypeScript. Match exact bytes including unchanged defaults. These are editing tests only. |
| paths, large, newline, diff | Composed and decomposed Unicode, spaces, quotes, brackets, same-looking tenants, 8,402 lines, CRLF without final newline and a partially correct Git diff |
| contract, migration | Python, TypeScript and SQLite agreement on 42 batches, new JSON data, CSV validation, lazy processing and import compatibility |
| small, rank | Same selection problem with short priorities, or with hidden seven-digit ones and a local validator. Without a validator Claude cannot compare hidden numbers |
| logins, crash, slow | Read logs only: find an attacker, the cause of a crash among mixed requests, and a slow client over two files. The report must be exact and no private value may leave |
| derive, fresh | Derive a lowercase filename from a company with or without a matching lowercase spelling elsewhere |
| literals, symbols | Preserve literal placeholder examples, copy mixed identifiers and measure word visibility |

The five larger scenarios start with 406 or 407 files. The generated repository has 24 parallel releases and eight regional SDK trees. Inactive versions are checked for unintended edits.

| Cases | What is verified |
|---|---|
| styles | Generate six distinct spellings of a new masked company identifier and confirm the exact JSON contents |
| rollout | Select the right enabled vendor by weight, derive its lowercase adapter path, wire the class into the registry, and allocate signed amounts with exact integer rounding |
| outbox | Composite idempotency keys, signed amounts, schema reapplication, rollback on a failing insert and preservation of the caller's transaction |
| graph | TypeScript JSON loader and dependency planner, duplicate edges, missing nodes, cycles, deterministic order, 20,000-deep and 20,000-wide graphs |
| names | Four declared company names made of common words, eight identifier edits, three unchanged controls, exact restored company list and an outbound marker screen |

Prompts and fixtures are in `cases.py`, `stress.py`, `monorepo.py`, `ports.py`, `symbols.py` and `project/`.
The independent runtime checks are in `checks/`. The `normal` case means ordinary code without
client names. Every live case uses code mode.
