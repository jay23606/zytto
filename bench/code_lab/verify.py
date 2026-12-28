"""Score saved snapshots. Model-written code runs inside an offline Linux bubblewrap sandbox."""
import argparse
import csv
import io
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

from .cases import CLIENT, PROMPTS, additions
from . import logs, monorepo, symbols
from .live import PROJECT, files
from .ports import GROUPS, expected
from .stress import CONTACTS, LARGE, LIVE, NEW, PATCH, PREFIX, SOURCE, TARGET, V2

CHECKS = PROJECT.parent / 'checks'
RUNTIME = {
    'rollout': ([monorepo.PLUGIN, 'runtime/registry.py'], 'python3 rollout.py'),
    'outbox': ([f'{monorepo.BASE}/storage/{n}' for n in ('writer.py', 'schema.sql')], 'python3 outbox.py'),
    'graph': ([f'{monorepo.BASE}/deploy/{n}.ts' for n in ('plan', 'loader')], 'node graph.mjs'),
    'debug': ('billing/Vellorix.py', 'python3 debug.py && python3 python.py'),
    'fresh': ('billing/partners/zenvoratti_ledger.py', 'python3 fresh.py'),
    'python': ('billing/Vellorix.py', 'python3 python.py'),
    'create': ('billing/parser.py', 'python3 create.py'),
    'go': ('services/ledger.go', 'cp go_test.go services/ && go test services/ledger.go services/go_test.go'),
    'rust': ('services/limits.rs', 'rustc rust.rs && ./rust'),
    'c': ('services/buckets.c', 'gcc c.c && ./a.out'),
    'java': ('services/QuenzavoLedger.java', 'javac -d . services/QuenzavoLedger.java Check.java && java -ea Check'),
    'ruby': ('billing/fees.rb', 'ruby ruby.rb'),
    'shell': ('ops/export.sh', 'sh shell.sh'),
    'ts': ('web/routes.ts', 'node ts.mjs'),
    'cache': ('web/cache.mjs', 'node cache.mjs'),
    'normal': ('web/tax.mjs', 'node normal.mjs'),
    'sql': ('db/report.sql', 'python3 sql.py'),
    'derive': ('billing/partners/quenzavo_ledger.py', 'python3 derive.py'),
    'contract': ([f'{V2}/ledger.{ext}' for ext in ('py','ts','sql')] + [f'{V2}/sample.json'], 'python3 contract.py'),
    'migration': ([f'{PREFIX}/{m}.py' for m in ('gateway','models','parser')] + ['billing/worker.py'], 'python3 migration.py'),
}


def sandbox(repo, command):
    cmd = ['bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--clearenv',
           '--ro-bind', '/usr', '/usr', '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
           '--setenv', 'HOME', '/tmp', '--setenv', 'PATH', '/usr/bin', '--setenv', 'LANG', 'C.UTF-8',
           '--ro-bind', str(repo.resolve()), '/input', '--ro-bind', str(CHECKS.resolve()), '/checks']
    for directory in ('/bin', '/lib', '/lib64'):
        if Path(directory).exists():
            cmd += ['--ro-bind', directory, directory]
    for config in Path('/etc').glob('java*-openjdk'):
        cmd += ['--ro-bind', str(config), str(config)]
    cmd += ['sh', '-ec', 'mkdir /tmp/run && cd /tmp/run && cp -R /input/. /checks/. . && ' + command]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise ValueError((result.stdout + result.stderr)[-800:] or f'exit {result.returncode}')


def exact(name, before):
    if name in GROUPS:
        return expected(name)
    if name in logs.TASKS:
        return {logs.REPORT: None}
    if name == 'styles':
        return {'sdk/current/aliases.json': None}
    if name == 'names':
        lines = monorepo.LIMITS.splitlines(keepends=True)
        for i in [0, 1, 2, 3, 5, 6, 8, 9]:
            lines[i] = lines[i].replace('250', '380')
        return {'sdk/current/limits.ts': ''.join(lines), 'sdk/current/selected.json': None}
    if name == 'symbols':
        text = symbols.SOURCE
        for n in range(107, 113):
            text = text.replace(f'= {n};', f'= {n + 10};')
        return {symbols.PATH: text}
    if name == 'config':
        p = 'ops/app.env'
        return {p: before[p].replace('VELLORIX_PORT=8080', 'VELLORIX_BACKUP=giada@vellorix.test\nVELLORIX_PORT=9090')}
    if name == 'path':
        return {CLIENT: before[CLIENT].replace('1500', '2400'), 'clients/summary.json': None}
    if name == 'rename':
        return {k: before[k].replace('VellorixPayment', 'VellorixPosting')
                for k in ('billing/Vellorix.py', 'billing/events.py')}
    if name == 'paths':
        value = before[SOURCE].replace('false', 'true').replace('1500', '2700', 1)
        return {SOURCE: value, TARGET: value}
    if name == 'large':
        marker = '    slot: 431,\n    mode: "live",'
        head, rest = before[LARGE].split(marker)
        return {LARGE: head + marker + rest.replace('1500', '2400', 1).replace('retryCount: 2', 'retryCount: 5', 1)}
    if name == 'newline':
        p = f'{LIVE}/Rene\u0301e - billing rules.ini'
        return {p: before[p].removesuffix('8080') + '9090'}
    if name == 'directory':
        return {'clients/by-company.json': None}
    if name == 'diff':
        return {PATCH: NEW.replace('8099', '8080')}
    if name == 'literals':
        return {f'web/{base}.ts': before['web/templates.ts'].replace('retries: 2', 'retries: 5')
                for base in ('templates','snapshot')}
    if name in ('small', 'rank'):
        p = 'ops/policies.json'
        priority = '20044' if name == 'small' else '7820044'
        head, tail = before[p].split(priority)
        return {p: head.replace('""', '"81462937018"') + priority + tail.replace('false', 'true', 1)}
    raise KeyError(name)


def verify(folder):
    meta = json.loads((folder / 'session.json').read_text())
    name = meta['case']
    assert folder.name == name, 'wrong case'
    assert not meta['residue'], meta['residue']
    repo = folder / 'gateway'
    after = files(repo)
    extra = additions(name)
    before = {k: v.decode() for k, v in files(PROJECT).items() if '__pycache__' not in k} | extra
    changed = {k for k in before.keys() | after.keys() if k not in before or before[k].encode() != after.get(k)}
    target = {}
    if name in RUNTIME:
        paths, command = RUNTIME[name]
        paths = {paths} if isinstance(paths, str) else set(paths)
    else:
        target = exact(name, before)
        paths = set(target)
    assert changed == paths, f'missing {paths - changed}, unexpected {changed - paths}'
    for path in changed:
        assert path in after, f'deleted {path}'
        for line in before.get(path, '').splitlines():
            if line.startswith(('# ', '// ', '-- ', '"""')):
                assert line.encode() in after[path], f'header changed in {path}'
        if target.get(path) is not None:
            assert after[path] == target[path].encode(), f'byte mismatch {path}'
    if name in logs.TASKS:
        found, right = json.loads(after[logs.REPORT]), logs.build(name)[1]
        assert found == right, f'{found} instead of {right}'
        assert not meta['visible'], meta['visible']
    if name == 'path':
        record = json.loads(before[CLIENT])
        del record['limit']
        assert json.loads(after['clients/summary.json']) == record, 'wrong copied fields'
    if name == 'styles':
        assert json.loads(after['sdk/current/aliases.json']) == {
            'lower': 'zentavolimarzenti', 'upper': 'ZENTAVOLIMARZENTI', 'snake': 'zentavoli_marzenti',
            'camel': 'zentavoliMarzenti', 'pascal': 'ZentavoliMarzenti', 'kebab': 'zentavoli-marzenti',
        }, 'wrong spelling'
        assert not meta['visible'], meta['visible']
    if name == 'names':
        assert json.loads(after['sdk/current/selected.json']) == monorepo.BRANDS, 'customer spellings changed'
        assert not meta['visible'], meta['visible']
    if name == 'rollout':
        assert 'Corvanzelli' in meta['answer']
        assert not meta['visible'], meta['visible']
    if name == 'directory':
        groups = {}
        for record in csv.DictReader(io.StringIO(CONTACTS)):
            groups.setdefault(record.pop('company'), []).append(record)
        assert json.loads(after['clients/by-company.json']) == groups, 'grouping mismatch'
    tools = meta['tools']
    required = {
        'config': ['Edit'], 'python': ['Edit'], 'path': ['Glob', 'Read', 'Edit', 'Write'],
        'rename': ['Grep', 'Edit'], 'create': ['Write'], 'paths': ['Edit', 'Write'],
        'large': ['Grep', 'Read', 'Edit'], 'contract': ['Edit', 'Write'],
        'newline': ['Glob', 'Edit'], 'directory': ['Write'], 'diff': ['Edit', 'Bash'],
        'literals': ['Edit', 'Write'], 'symbols': ['Read', 'Edit'],
    }
    own = meta.get('client', 'claude') == 'claude'  # the others have other tools: only their result counts
    for tool in required.get(name, []) if own else []:
        assert tools.get(tool), f'missing {tool}'
    if name in GROUPS and own:
        assert tools.get('Edit', 0) == len(paths), 'expected one Edit per file'
    if name in ('debug', 'diff', 'rank'):
        assert tools.get('Bash', 0) >= 2, 'missing Bash calls'
    answers = {'directory': ['5'], 'diff': ['noemie@vellorix.test'],
               'rank': ['81462937018'], 'small': ['81462937018'],
               'python': ['MerluzzettiVellorixPayment'], 'config': ['giada@vellorix.test'],
               'path': ['Giada Merluzzetti'], 'rename': ['MerluzzettiVellorixPosting'],
               'paths': [SOURCE, TARGET], 'large': ['431']}
    for part in answers.get(name, []):
        assert part in meta['answer'], f'missing {part} in answer'
    if name == 'symbols':
        for word in symbols.SYMBOLS['person_company']:
            assert word + 'Limit' in meta['answer'], f'missing {word}Limit'
        assert meta.get('symbols'), 'no captured source for privacy scoring'
    if name in RUNTIME:
        sandbox(repo, command)
    assert meta['ok'], 'output checks passed, session flagged (CLI, permission, HTTP or model)'
    return True


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Run without -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('cases', nargs='*')
    args = parser.parse_args()
    passed = 0
    tools, retries = Counter(), Counter()
    cases = args.cases or list(PROMPTS)
    for name in cases:
        folder = args.output / name
        try:
            meta = json.loads((folder / 'session.json').read_text())
            tools.update(meta.get('tools', {}))
            retries.update(meta.get('failed_tools', {}))
            verify(folder)
        except (ValueError, AssertionError, OSError, subprocess.TimeoutExpired) as exc:
            print('FAIL', name, str(exc) or type(exc).__name__, flush=True)
        else:
            passed += 1
            print('PASS', name, flush=True)
    print(f'{passed}/{len(cases)} passed', dict(tools), 'tool errors', dict(retries))
    sys.exit(passed != len(cases))
