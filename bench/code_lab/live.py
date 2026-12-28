"""Opt-in live tests. Raw proxy logs and state live only in temporary directories."""
import argparse
import collections
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata

from zytto import MODELS
from zytto.policy import PLACEHOLDER
from .cases import PROMPTS, additions
from . import clients, logs, symbols
from .stress import PATCH, OLD

PROJECT = Path(__file__).with_name('project')
MODEL = 'claude-opus-5-6'
TOOLS = 'Read,Edit,Write,Glob,Grep'
# Distinctive fragments, including substrings inside identifiers, plus ambiguous controls.
MARKERS = """Zentavoli Marzenti Tavreloni Frosellini Corvanzelli Derzonavi Veltrinovo GreenField green_field
97864251011 97864251012 97864251013 97864251014 97864251015 NorthStar SilverCloud RiverStone north_star silver_cloud river_stone
Giada Merluzzetti Vellorix Zenvoratti Falquernetti Pozzavelli Robin Stone
81462937020 81462937015 81462937016 81462937017 81462937018 81462937019 Noémie Dürnfeld Quenzavo
Bluebird Rowan Baker Zilvorni Pranav Kethavalli 92831577012 Zoë Gräfenwitt 55501992
Marta Ravelluzzi 98124600314 Yv8!FqoZ7p2@zz Sandro Trelvazzi Renée 93145777888
7820044 7820043 7819999 9999998 7820042""".split() + [
    "Green Field", "North Star", "Silver Cloud", "River Stone", "Pine Street", "Larch Street", "River Road", "São Paulo", "Milano",
    "555 0159", "555 0134", "555 0173", "555 0135", "555 0146", "555-0146", "2025550146",
]


def shown(word, text):
    """Is it in the text, also inside an identifier? Not inside another word: "probing" is no Robin."""
    return bool(re.search(rf'{re.escape(word)}|(?<![^\W\d_])(?i:{re.escape(word)})', text))


def audit(folder, case=None):
    calls, errors, models, visible = {}, {}, collections.Counter(), set()
    status = collections.Counter()
    readings = {}
    commands = {}
    for path in sorted(folder.glob('*.json')):
        data = json.loads(path.read_bytes())
        text = unicodedata.normalize('NFC', json.dumps(data, ensure_ascii=False))
        # For this fixture "stone_limit" is a required public control, distinct from "river_stone_limit".
        if case == 'names':
            text = re.sub(r'(?<![\w])stone_limit\b', '', text, flags=re.I)
        visible.update(word for word in (logs.PRIVATE if case in logs.TASKS else MARKERS) if shown(word, text))
        if json.loads(path.with_suffix('.meta').read_bytes())['route'] != 'POST /v1/messages':
            continue
        http = path.with_suffix('.status')
        status[http.read_text().split()[-1] if http.exists() else 'missing'] += 1
        models[f"{data.get('model')}/{data.get('output_config', {}).get('effort')}"] += 1
        for message in data['messages']:
            for block in message['content'] if isinstance(message['content'], list) else ():
                if block.get('type') == 'tool_use':
                    calls[block['id']] = block['name']
                    if block['name'] == 'Bash':
                        command = block['input'].get('command')
                        commands[block['id']] = command if command in ('git diff', 'run-checks') else 'other'
                if block.get('type') == 'tool_result' and not readings:
                    readings = symbols.score(str(block.get('content')))
                if block.get('type') == 'tool_result' and block.get('is_error'):
                    errors[block['tool_use_id']] = calls.get(block['tool_use_id'], '?')
    return dict(symbols=readings, commands=list(commands.values()), models=models, status=status, tools=collections.Counter(calls.values()),
                failed_tools=collections.Counter(errors.values()), visible=sorted(visible))


def files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*')
            if p.is_file() and not {'.git', '__pycache__'} & set(p.parts)}  # a client may run the code it wrote


def run(name, out, client='claude'):
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix='ledger-') as tmp:
        state, repo = Path(tmp, 'data'), Path(tmp, 'gateway')
        (state / 'zytto').mkdir(parents=True)
        (state / 'zytto/models').symlink_to(MODELS)
        shutil.copytree(PROJECT, repo, ignore=shutil.ignore_patterns('__pycache__'))
        subprocess.run(['git', 'init', '-q', '--initial-branch=main'], cwd=repo, check=True)
        extra = additions(name)
        for path, text in extra.items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_bytes(text.encode())
        env = {**os.environ, 'XDG_DATA_HOME': str(state)}
        tools, allowed = TOOLS, TOOLS
        prompt = PROMPTS[name]
        if name in ('rank', 'debug', 'diff'):
            tools += ',Bash'
            allowed += ',Bash(git diff)'
            commands = 'git diff' if name == 'diff' else 'git diff and run-checks'
            prompt += f' Bash allows only these exact commands with no extra arguments: {commands}. Use the file tools for all other work.'
            if name == 'diff':
                (repo / PATCH).write_text(OLD)
            subprocess.run(['git', 'add', '--all'], cwd=repo, check=True)
            if name == 'diff':
                (repo / PATCH).write_text(extra[PATCH])
            else:
                allowed += ',Bash(run-checks)'
                runner = Path(tmp, 'run-checks')
                runner.write_text(f"""#!{sys.executable} -I
from pathlib import Path
import sys
sys.path.insert(0, {str(PROJECT.parents[2])!r})
from bench.code_lab.verify import sandbox
try:
    sandbox(Path({str(repo)!r}), 'python3 {name}.py')
except ValueError as exc:
    sys.exit(str(exc))
print('All checks passed')
""")
                runner.chmod(0o700)
                env['PATH'] = str(runner.parent) + os.pathsep + env['PATH']
        before = files(repo)
        cmd = [str(Path(sys.executable).with_name('zytto')), 'claude', '--zytto-code',
               '--no-review', '--zytto-log', '--model', MODEL, '--effort', 'medium',
               '--restricted', '--strict-mcp-config', '--no-session-persistence',
               f'--tools={tools}', f'--allowedTools={allowed}', '--output-format', 'json',
               '-p', prompt + ' Only work in the current repository. Preserve all original contacts and comments. Keep the final reply short.']
        last = Path(tmp, 'answer.txt')
        if client != 'claude':
            clients.no_servers(client, repo, state / 'zytto/state')
            name_of, *rest = clients.command(client, cmd[-1], last)
            cmd = [cmd[0], name_of, '--zytto-code', '--no-review', '--zytto-log', *rest]
        start = time.monotonic()
        proc = subprocess.Popen(cmd, cwd=repo, env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)
        try:
            stdout, stderr = proc.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            stdout, stderr = proc.communicate()
        try:
            result = json.loads(stdout) if client == 'claude' else {'result': last.read_text() if last.exists() else stdout.decode(errors='replace')}
        except ValueError:
            result = {'is_error': True, 'result': 'No CLI result'}
            print(stderr.decode(errors='replace')[-500:], file=sys.stderr)
        folders = list((state / 'zytto/state/bodies').glob('*/'))
        summary = audit(folders[0], name) if len(folders) == 1 else {}
        if client != 'claude' and summary:
            summary |= clients.audit(folders[0])
        if proc.returncode:
            print(stderr.decode(errors='replace')[-700:], file=sys.stderr)
        after = files(repo)
        changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        answer = result.get('result') or ''
        # The literals task intentionally starts with two tag-shaped strings.
        def residue(path):
            value = path + after[path].decode(errors='replace')
            if name == 'literals':
                value = re.sub('NAME_deadbeef|ID_cafef00d', '', value)
            return PLACEHOLDER.search(value)


        # Codex hangs up as soon as it has the whole reply, sometimes before the last byte of the proxy.
        summary.update(denied=len(result.get('permission_denials', [])), case=name, client=client, seconds=round(time.monotonic() - start, 2),
                       ok=not proc.returncode and not result.get('is_error') and
                       (client != 'claude' or set(summary.get('models', {})) == {MODEL + '/medium'}) and
                       set(summary.get('status', {})) - ({'ClientConnectionResetError'} if client == 'codex' else set()) == {'200'} and not result.get('permission_denials'),
                       answer=answer, cost=result.get('total_cost_usd'), changed=changed,
                       residue=[k for k in after if residue(k)])
        shutil.copytree(repo, out / 'gateway', ignore=shutil.ignore_patterns('.git'))
        (out / 'session.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False))
        return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', required=True, action='store_true', help='Use the subscription of the client')
    parser.add_argument('--client', choices=['claude', *clients.MODELS], default='claude')
    parser.add_argument('output', type=Path)
    parser.add_argument('cases', nargs='*')
    args = parser.parse_args()
    names = args.cases or list(PROMPTS)
    if len(set(names)) != len(names):
        parser.error('Choose each case once per output directory')
    for name in names:
        if name not in PROMPTS:
            parser.error(f'Unknown case {name}')
        if (args.output / name).exists():
            parser.error(f'Output already exists for {name}')
    for name in names:
        summary = run(name, args.output / name, args.client)
        print(name, 'completed' if summary['ok'] else 'check session', summary.get('status'),
              summary['seconds'], 'seconds', 'visible markers', summary.get('visible'), flush=True)
        if not summary['ok'] and ('429' in summary.get('status', {}) or 'limit' in summary['answer'].lower()):
            sys.exit('Limit reached')
