"""Is the new code slower or worse than what is published? GitHub runs it after every push, and makes no release if it is:

    uv run --group bench python -m bench.compare [--base origin/main]

Both versions get the same texts, in turns, with the tests of this folder. Exit code 1 if the new one is worse.
Speed is the time of the processor, so other programs disturb it little."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
SLOWER, LEAST = 1.15, .05  # 15% and 50 ms: less is chance
SEED = 301  # not one of the published ones
HARD = {"spaces": "project " + " " * 50_000, "dashes": "project a" + "-a" * 25_000, "digits": "1" * 50_000, "backticks": "/a" + "`" * 50_000 + "x", "escaped": "/a" + "\\`" * 25_000 + "x",
        "dots": "/a" + "." * 50_000 + "x", "words": "invalid is your code " * 2_500, "capitals": "Anna Maria " * 5_000, "folders": "a/" * 25_000}


def measure() -> dict:
    """In a process of its own, with the version that stands first in PYTHONPATH."""
    import zytto
    from zytto import paths, rules
    from zytto.detectors import Gliner, Rizzo
    from zytto.engine import Engine, SpanCache

    from bench import code, report, sessions

    def timed(run, times=3):
        best = []
        for _ in range(times):
            start = time.process_time()
            run()
            best.append(time.process_time() - start)
        return min(best)
    read = []  # what the models had to read. Their own time depends on what else the computer does

    class Counted:
        def __init__(self, model):
            self.model = model

        def detect(self, text):
            read.append(len(text))
            return self.model.detect(text)
    with tempfile.TemporaryDirectory() as folder:
        shared = Engine([Counted(Rizzo()), Counted(Gliner())], b"x" * 32, SpanCache(Path(folder, "spans.sqlite"), b"x" * 32))

        def whole():
            return sessions.run(shared, 2, SEED), sessions.run_clean(shared, report.CODE, SEED, 3, report.PACKAGES)[1]
        got, wrong = whole()
        characters = sum(read)
        if hasattr(os, "sched_setaffinity"):  # both versions on the same core: a processor can have fast and slow ones
            os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
        source = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "bench").glob("*.py")))[:100_000]
        speed = {f"rules, {name}": timed(lambda: (rules.detect(text), list(paths.path_stems(text)))) for name, text in {"source code": source, **HARD}.items()}
        speed["whole sessions, without the models"] = timed(whole, 5)
        shared.cache.db.close()
    n, alone, asked, through, _ = sessions.shares(got["values"])
    how = (code.built_in(),)
    return {"Code: hidden in project files": code.in_projects(4, *how), "Code: hidden names in source code": code.in_code(list(code.with_names(12)), *how)[code.UNKNOWN],
            "from": str(Path(zytto.__file__).parent), "speed": speed, "values": n, "hidden by itself": alone, "hidden or asked": asked, "got through": through,
            "read by the models": characters, "not sent": len(got["refused"]), "false alarms": sum("/" not in v for _, v in [*wrong, *got["extra"]])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--child", action="store_true")
    args = ap.parse_args()
    if args.child:
        print(json.dumps(measure()))
        return 0
    with tempfile.TemporaryDirectory(prefix="zytto-compare-") as folder:
        packed = subprocess.run(["git", "archive", "--format=tar", args.base, "zytto"], cwd=ROOT, capture_output=True, check=True).stdout
        subprocess.run([sys.executable, "-c", "import sys, tarfile; tarfile.open(fileobj=sys.stdin.buffer, mode='r|').extractall(sys.argv[1], filter='data')", folder], input=packed, check=True)
        runs = {"old": [], "new": []}
        for name in ("old", "new", "new", "old"):
            first = folder if name == "old" else str(ROOT)
            r = subprocess.run([sys.executable, "-P", "-m", "bench.compare", "--child"], cwd=folder, env=os.environ | {"PYTHONPATH": os.pathsep.join((first, str(ROOT)))}, stdout=subprocess.PIPE, check=True)
            runs[name].append(found := json.loads(r.stdout.splitlines()[-1]))
            if Path(found["from"]).resolve() != (Path(first) / "zytto").resolve():
                sys.exit(f"measured the wrong version: {found['from']}")
    old, new = runs["old"][0], runs["new"][0]
    worse = []
    print(f"{'':36}{'published':>12}{'new':>12}")
    for what in old["speed"]:
        a, b = (min(r["speed"][what] for r in runs[name]) for name in ("old", "new"))
        bad = b > a * SLOWER and b - a > LEAST
        worse += [what] * bad
        print(f"{what:36}{a:>10.2f} s{b:>10.2f} s{'   SLOWER' if bad else ''}")
    for what, sign in (("hidden by itself", 1), ("hidden or asked", 1), ("Code: hidden in project files", 1), ("Code: hidden names in source code", 1), ("got through", -1), ("not sent", -1), ("false alarms", -1), ("read by the models", -1)):
        bad = (new[what] - old[what]) * sign < (-old[what] * (SLOWER - 1) if what == "read by the models" else 0)
        worse += [what] * bad
        print(f"{what:36}{old[what]:>12,.6g}{new[what]:>12,.6g}{'   WORSE' if bad else ''}")
    print(f"WORSE: {', '.join(worse)}. No release" if worse else "Nothing is slower or worse")
    return bool(worse)


if __name__ == "__main__":
    sys.exit(main())
