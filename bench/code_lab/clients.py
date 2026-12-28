"""How the lab starts agy and Codex, and what it reads in their requests. They may edit the temporary project only, and get no MCP server."""
import collections
import json
import os
from pathlib import Path

from zytto import adapters, servers

NOTE = ' Where this names Read, Glob, Grep, Edit or Write, use your own tool for the same work.'
MODELS = {'agy': 'gemini-4-neon-high', 'codex': 'gpt-6.3-astra'}


def command(client, prompt, answer):
    """answer: the file that Codex writes its last message to."""
    model = MODELS[client]
    if client == 'agy':
        return ['agy', '--model', model, '--sandbox', '--mode', 'accept-edits', '-p', prompt + NOTE]
    return ['codex', 'exec', '--ephemeral', '--ignore-user-config', '--skip-git-repo-check', '--sandbox', 'workspace-write',
            '-m', model, '-c', 'model_reasoning_effort="medium"', '-o', str(answer), prompt + NOTE]


def no_servers(client, repo, state):
    """Unticks every MCP server of the user for this session, as `zytto mcp` does."""
    found = adapters.load(client).servers(repo, [], dict(os.environ))
    servers.choose([], found, state)


def _calls(node):
    if isinstance(node, dict):
        if node.get('type') in ('function_call', 'custom_tool_call'):
            yield node.get('call_id'), node.get('name')
        for key, value in node.items():
            if key in ('functionCall', 'function_call') and isinstance(value, dict):
                yield value.get('id') or json.dumps(value, sort_keys=True), value.get('name')
            yield from _calls(value)
    elif isinstance(node, list):
        for value in node:
            yield from _calls(value)


def audit(folder):
    """Counts of what was sent: models, answers of the provider and tools."""
    models, status, calls = collections.Counter(), collections.Counter(), {}
    for path in sorted(Path(folder).glob('*.json')):
        data = json.loads(path.read_bytes())
        http = path.with_suffix('.status')
        status[http.read_text().split()[-1] if http.exists() else 'missing'] += 1
        models[data.get('model')] += 1
        calls.update(_calls(data))
    return dict(models=models, status=status, tools=collections.Counter(calls.values()), failed_tools={})
