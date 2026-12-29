"""zytto mcp

Shows the MCP servers of your clients. Tick those you trust: they get the names, companies, emails and phones that you type, and
what they answer is masked before the AI gets it. The others are off in sessions of Zytto. Every start of a session shows this list too, with your last choice.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import adapters, servers


def everywhere(folder: Path) -> list[tuple[servers.Server, str]]:
    """(server, client) for each server of each client."""
    return [(s, a.name) for a in map(adapters.load, adapters.names()) for s in servers.with_choices(a.servers(folder, [], dict(os.environ))) if not s.unavailable]


def rows(all_of_them: list[tuple[servers.Server, str]]) -> list[tuple[servers.Server, str]]:
    """(server, clients): one row for each server, also if several clients have it."""
    found: dict[str, tuple[servers.Server, dict[str, None]]] = {}
    for s, client in all_of_them:
        found.setdefault(s.key, (s, {}))[1][client] = None
    return sorted(((s, ", ".join(clients)) for s, clients in found.values()), key=lambda row: (row[0].name.lower(), row[1]))


def _printable(text: str) -> str:
    """The name of a server can come from a project that somebody else wrote."""
    return "".join(c if c.isprintable() else " " for c in text)


def _lines(found: list[tuple[servers.Server, str]]) -> list[str]:
    width, wide = max(len(s.name) for s, _ in found), max(len(clients) for _, clients in found)
    return [_printable(f"{s.name:<{width}}  {clients:<{wide}}  {s.host}".rstrip()) for s, clients in found]


def _pick(all_of_them: list[tuple[servers.Server, str]], title: str) -> None:
    from .scan import FZF, tick
    if not FZF.exists():
        raise SystemExit("[zytto] setup is not complete. Run: zytto setup")
    found = rows(all_of_them)
    answer = tick(_lines(found), [n for n, (s, _) in enumerate(found) if s.on], f"{title}\n"
                  "Ticked = used and anonymized. It gets the names and contacts you type. Not ticked = off.\n"
                  "Space or click = tick   Ctrl-A = all   Ctrl-D = none   Enter = save   Esc = cancel", add=False)
    if answer is None:
        print("Nothing changed.")
        return
    on, off = ([s for n, (s, _) in enumerate(found) if (n in answer[2]) is ticked] for ticked in (True, False))
    servers.choose(on, off)
    print(f"MCP servers: {len(on)} on, {len(off)} off. To change it: zytto mcp")


def ask(client: str, found: list[servers.Server]) -> None:
    """At every start of a session, with the last choice ticked. A new server is not ticked, and Esc leaves everything as it was."""
    if there := [(s, client) for s in servers.with_choices(found) if not s.unavailable]:
        new = ", ".join(sorted({s.name for s, _ in there if not s.known}))
        _pick(there, "Which MCP servers do you want to use?" + (f" New: {_printable(new)}" if new else ""))


def main(args: list[str]) -> int:
    if args:
        print(__doc__)
        return 0 if args[0] in ("-h", "--help") else 2
    all_of_them = everywhere(Path.cwd())
    if not all_of_them:
        print("No MCP servers found for this folder. Add your mail with zytto mail, or any server in your client, such as: claude mcp add")
        return 0
    if sys.stdin.isatty() and sys.stdout.isatty():
        _pick(all_of_them, "Your MCP servers. Connectors added on claude.ai are not here: they are always off. For your mail run: zytto mail")
    else:
        found = rows(all_of_them)
        print(*(f"[{'x' if s.on else ' '}] {line}" for (s, _), line in zip(found, _lines(found))), sep="\n")
    return 0
