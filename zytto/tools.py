"""What each tool of the assistant may see restored. The programs that can send data are in patterns/9-programs.toml."""
from __future__ import annotations

import re

from .patternfiles import PATTERNS
from .policy import LABELS, PLACEHOLDER

FILE_TOOLS = {"Read", "Edit", "MultiEdit", "Write", "NotebookEdit", "Glob", "Grep"}
LOCAL_TOOLS = FILE_TOOLS | {"LSP", "TodoWrite", "TaskCreate",
               "TaskUpdate", "TaskGet", "TaskList", "TaskStop", "Agent", "Task", "AskUserQuestion", "ExitPlanMode",
               "EnterWorktree", "ExitWorktree", "Skill", "StructuredOutput", "SubagentHandback", "ReportFindings", "ToolSearch"}
SHELL_TOOLS = {"Bash", "Monitor", "PowerShell"}
_NETWORK = PATTERNS.regex([r"\b{sends}\b(?!\.{no_program}\b|/\w)",  # not upload.txt or upload/: a document's or folder's name. upload.py may well upload
                           r"|://|/dev/(?:tcp|udp)/|(?<![\w\\])\\\\[\w.-]+\\[\w$]",  # the last one is a file on another Windows computer
                           r"|(?i:\bmailto:|\b{sends_on_windows}\b|\s-{other_computer}\b)"])


def _strings(node) -> str:
    """All text of a tool call, with real line breaks: in repr() the "n" of \\n would hide the word after it."""
    if isinstance(node, str):
        return node
    if isinstance(node, (dict, list, tuple)):
        return "\n".join(_strings(x) for x in (node.values() if isinstance(node, dict) else node))
    return ""


_START = r"(?:^|[;&|(`{\n]|\b(?:sudo|exec|env|time|nohup|xargs)\s)[^\S\n]*[\"']?"  # where a shell expects the name of a program
_RUN = re.compile(rf"{_START}({PLACEHOLDER.pattern})")
_SENDER = PATTERNS.regex([_START, r"(?:[\w.~-]*/)*(?:{sends_as_command}(?![\w./-])|{sends_to_host}\b[^\n;&|]{0,500}?\s(?:-h|--host)\b)"])


def visible_labels(tool: str, tool_input, by_tag=None) -> set[str]:
    """Labels whose real value this tool call may receive."""
    if tool in LOCAL_TOOLS:
        return set(LABELS)
    if tool in SHELL_TOOLS:
        # What the command is said to do is not run.
        text = _strings({k: v for k, v in tool_input.items() if k not in ("description", "toolAction", "toolSummary")} if isinstance(tool_input, dict) else tool_input)
        programs = " ".join((by_tag or {}).get(tag, "") for tag in _RUN.findall(text))  # /usr/bin/curl as a placeholder
        if any(rx.search(x) for rx in (_NETWORK, _SENDER) for x in (text, programs)):
            return {"USERNAME", "REF"}  # needed for paths such as /home/<name>, and for gcloud --project
        return set(LABELS) - {"SECRET"}
    return set()  # web, MCP and unknown tools can send data anywhere
