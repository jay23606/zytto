"""The published results: runs everything with fixed seeds and writes them into README.md, GUIDE.md and bench/published/.

    uv run --group bench python -m bench.report [--version 0.3.0b8] [--print] [--quick]

1. Sessions: whole conversations of invented people (bench/sessions.py).
2. Public documents: test sets made by others (bench/public.py), downloaded once, 160 MB, from a fixed revision.
3. Code: source files of the installed packages, where whatever is hidden is a false alarm.
4. Speed: new text, and the same conversation again.

The same version gives the same numbers, except for speed. The seeds here are only for publishing: look at bench.sessions
with another --seed when you change the detection, or the numbers would only say how well it learned these examples.
--print writes the results on the screen and changes no file. --quick is a short try, only for the screen.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

from zytto.engine import Engine

from bench import public, sessions
from bench.through import anonymize_request

ROOT = Path(__file__).parent.parent
RESULTS = ROOT / "bench/published"
SEEDS = [201, 202, 203]
PUBLIC_SEED = 2027
CODE = Path(importlib.util.find_spec("aiohttp").origin).parents[1]
PACKAGES = "aiohttp", "torch", "transformers"  # uv.lock holds their versions, so the files are always the same
_HUB = "https://huggingface.co/datasets/{}/resolve/{}/data/{}-00000-of-00001.parquet"
_GRETEL = "gretelai/synthetic_pii_finance_multilingual", "7b844d16738527a04264f50214cb426a4cea0897"
_NEMOTRON = "nvidia/Nemotron-PII", "b70ffaf5ff39e079776134c5bf4381f00a9fd1ed"
SETS = {"Italian, finance": (*_GRETEL, "Italian_test", "generated_text", "pii_spans"),
        "English, finance": (*_GRETEL, "English_test", "generated_text", "pii_spans"),
        "English, mixed": (*_NEMOTRON, "test", "text", "spans"),
        "English, with user names": (*_NEMOTRON, "test", "text", "spans", "user_name")}  # the first three hold only 18 of them
KINDS = {"PERSON": "Names", "ORG": "Companies", "ADDRESS": "Addresses", "PHONE": "Phones", "EMAIL": "Emails", "USERNAME": "User names", "BIRTHDATE": "Birth dates",
         "SECRET": "Passwords and keys", "IBAN": "IBANs", "CARD": "Cards", "PIVA": "VAT numbers", "CF": "Italian tax codes", "ID": "Other ID numbers", "IP": "IP addresses", "LINK": "Links to private sites"}


def download(name):
    import pyarrow.parquet
    repo, revision, file, text, spans, *must = SETS[name]
    folder = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "zytto-bench"
    path = folder / f"{hashlib.sha256((repo + revision + file).encode()).hexdigest()[:16]}.parquet"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        print("downloading", repo, file, file=sys.stderr)
        part = path.with_suffix(".part")
        urllib.request.urlretrieve(_HUB.format(repo, revision, file), part)
        part.rename(path)
    table = pyarrow.parquet.read_table(path, columns=[text, spans])
    order = random.Random(PUBLIC_SEED).sample(range(table.num_rows), min(1000, table.num_rows))
    if must:  # others than the ones above
        rest = sorted({n for n in range(table.num_rows) if n % 10 == 7} - {*order})
        order = random.Random(PUBLIC_SEED).sample(rest, 1000)
    for row in table.take(order).to_pylist():
        found = [[s["start"], s["end"], s["label"]] for s in ast.literal_eval(row[spans])]
        if not must or any(label in must for *_, label in found):
            yield {"text": row[text], "spans": found}


def speed(shared):
    """Milliseconds that Zytto adds before a request leaves, without any remembered result."""
    out = {}
    text = "\n".join(t for _, t in sessions.clean(CODE, 7, 40, PACKAGES))
    for size, times in ((1000, 9), (10_000, 5), (50_000, 1)):
        ms = []
        for n in range(times):
            body = {"messages": [{"role": "user", "content": text[n * size:][:size]}]}
            start = time.perf_counter()
            anonymize_request(body, sessions.fresh(shared))
            ms.append((time.perf_counter() - start) * 1000)
        out[str(size)] = round(statistics.median(ms))
    return out


def run(shared, quick):
    seeds, count = (SEEDS[:1], 6) if quick else (SEEDS, 100)
    out = {**origin(), "speed": speed(shared)}
    values, extra, times, again, refused, clean_size, false = [], [], [], [], [], 0, []
    for seed in seeds:
        print("sessions, seed", seed, file=sys.stderr)
        got = sessions.run(shared, 2 if quick else 8, seed)
        values += got["values"]
        extra += got["extra"]
        times += got["times"]
        again += got["again"]
        refused += got["refused"]
        size, wrong = sessions.run_clean(shared, CODE, seed, 3 if quick else 20, PACKAGES)
        clean_size += size
        false += wrong
    out["speed"] |= {"turn": round(statistics.median(t for _, t in times)), "slow turn": round(sorted(t for _, t in times)[int(len(times) * .95)]), "again": round(statistics.median(again), 1)}
    out["sessions"] = {"requests": len(times), "refused": len(refused), "all": sessions.shares(values), "kinds": {k: sessions.shares(v) for k, v in sessions.by(values, "kind")},
                       "places": {k: sessions.shares(v) for k, v in sessions.by(values, "where")}}
    out["false"] = {"code characters": clean_size, "in code": sum("/" not in v for _, v in false), "in sessions": sum("/" not in v for _, v in extra)}
    out["public"], parts = {}, []
    for name in SETS:
        print("public documents:", name, file=sys.stderr)
        got = public.measure(shared, public.with_private_data(download(name), count))
        out["public"][name] = {"documents": got["documents"], "not sent": len(got["not sent"]), "questions": round(got["questions"] / got["documents"], 1), "table": public.table(got["values"])}
        parts += got["values"]
    out["public"]["All"] = {"documents": sum(x["documents"] for x in out["public"].values()), "table": public.table(parts)}
    return out, [v for v in values if not v["hidden"]]


# -- how it is shown ---------------------------------------------------------------------------------------------------
def percent(x):
    """Never rounded up to 100."""
    return "100%" if x == 100 else f"{int(x * 10) / 10:.1f}%"


def origin():
    """When and where: on GitHub also the log, so that anybody can see how the numbers came about."""
    on_github = {"log": "{GITHUB_SERVER_URL}/{GITHUB_REPOSITORY}/actions/runs/{GITHUB_RUN_ID}".format(**os.environ)} if "GITHUB_RUN_ID" in os.environ else {}
    return {"date": date.today().isoformat(), "computer": f"{platform.system()} {platform.machine()}, {os.cpu_count()} threads, no GPU"} | on_github


def measured(now):
    return f"Version {now['version']}, {now['date']}" + (f", [measured by GitHub]({now['log']})" if "log" in now else "")


def bar(x):
    return "█" * int(x / 5) + "░" * (20 - int(x / 5))


def readme(now):
    s, p, f, v = now["sessions"], now["public"]["All"], now["false"], now["speed"]
    _, n, share = p["table"][-1]
    lines = [f"{measured(now)}, on invented people only.", "",
             "| Tested on | Private values | Hidden by itself | Hidden, or it asks you |", "|---|---|---|---|",
             f"| {p['documents']} public documents written by others | {n:,} | **{percent(share['all'])}** | {percent(share['+asked'])} |",
             f"| {s['requests']} requests of our own test sessions | {s['all'][0]:,} | **{percent(s['all'][1])}** | {percent(s['all'][2])} |", "",
             "**By kind of data**, in the public documents:", "", "| Kind | Values | Hidden by itself | |", "|---|---|---|---|"]
    lines += [f"| {name.capitalize()} | {n} | `{bar(share['all'])}` | {percent(share['all'])} |" for name, n, share in p["table"][:-1]]
    lines += ["", f"**Speed**, {now['computer']}:", "", "| What | Extra time |", "|---|---|",
              f"| A usual turn | {v['turn'] / 1000:.1f} s |", f"| A slow turn (1 in 20 takes longer) | {v['slow turn'] / 1000:.1f} s |",
              f"| A new file of 10,000 characters | {v['10000'] / 1000:.1f} s |", f"| Something it has seen before | {v['again'] / 1000:.3f} s |", "",
              f"**False alarms**: {f['in code']} in {f['code characters'] // 1000} KB of source code.", "",
              "[All results, and how to repeat them](https://github.com/webinadvance/zytto/blob/main/GUIDE.md#how-much-it-catches)"]
    return "\n".join(lines)


def guide(all_results):
    now = all_results[-1]
    s, p, f, v = now["sessions"], now["public"], now["false"], now["speed"]
    lines = [f"{measured(now)}, on invented people only.", "",
             f"**Working sessions**: {s['requests']} requests of Claude Code and agy with prompts, CSV, logs, SQL, `.env`, diffs and mails. {s['all'][0]:,} private values{f", and {s['refused']} requests that were not sent" if s['refused'] else ""}:", "",
             "| Kind | Values | By itself | Asked | Got through |", "|---|---|---|---|---|"]
    lines += [f"| {KINDS[k]} | {n} | {percent(a)} | {percent(b)} | {through} |" for k, (n, a, b, through, _) in s["kinds"].items()]
    n, a, b, through, _ = s["all"]
    lines += [f"| **All** | **{n:,}** | **{percent(a)}** | **{percent(b)}** | **{through}** |", "",
              f"**Documents written by others**: {p['All']['documents']} from public test sets. This is the better guide to what your own documents would give.", "",
              "| Documents | Values | By itself | Asked |", "|---|---|---|---|"]
    for name, x in p.items():
        _, n, share = x["table"][-1]
        b = "**" if name == "All" else ""
        lines.append(f"| {b}{name}{b} | {n:,} | {b}{percent(share['all'])}{b} | {b}{percent(share['+asked'])}{b} |")
    lines += ["", f"**Speed** ({now['computer']}): a turn waits {v['turn']} ms more, 95% of them less than {v['slow turn']} ms. A new file of 10,000 characters takes {v['10000'] / 1000:.1f} s, a request already seen {v['again']} ms.", "",
              f"**False alarms**: {f['in code']} in {f['code characters'] // 1000} KB of ordinary source code. File paths are hidden on purpose and not counted.", "",
              "| Version | Sessions, by itself | Sessions, got through | Public documents, by itself | False alarms in code |", "|---|---|---|---|---|"]
    for r in reversed(all_results[-6:]):
        _, n, share = r["public"]["All"]["table"][-1]
        lines.append(f"| {r['version']} | {percent(r['sessions']['all'][1])} | {r['sessions']['all'][3]} of {r['sessions']['all'][0]:,} | {percent(share['all'])} | {r['false']['in code']} |")
    lines += ["", "From 0.3.0b24 on, the public documents include 100 more with user names, which are harder to find. Earlier results had only 18 user names."]
    lines += ["", "Public documents, by kind and by part:", "", "| Kind | Values | Rizzo | GLiNER2 | Rules | All | Asked |", "|---|---|---|---|---|---|---|"]
    for name, n, share in p["All"]["table"]:
        b = "**" if name == "TOTAL" else ""
        lines.append(f"| {b}{name.capitalize()}{b} | {n} | " + " | ".join(percent(share[x]) for x in public.PARTS) + " |")
    lines += ["", "Working sessions, by what was sent, the worst first:", "", "| Sent | Values | By itself | Asked | Got through |", "|---|---|---|---|---|"]
    lines += [f"| `{k}` | {n} | {percent(a)} | {percent(b)} | {through} |" for k, (n, a, b, through, _) in s["places"].items()]
    return "\n".join(lines)


def leaks(version, values):
    lines = [f"# What got through in the sessions, version {version}", "", "All people, companies and numbers are invented (Faker). Written by `bench/report.py`.",
             "\"Asked\" means that the review window offers to hide it.", "", "| Kind | Value | Sent in | How much | Around it |", "|---|---|---|---|---|"]
    code = lambda s: "`" + re.sub(r"\s+", " ", s).replace("`", "'").replace("|", "¦").strip() + "`"  # noqa: E731
    for v in sorted(values, key=lambda v: (v["asked"], v["kind"], v["where"])):
        lines.append(f"| {KINDS[v['kind']]} | {code(v['value'])} | {v['where']} | {'asked' if v['asked'] else 'whole' if v['whole'] else 'a part'} | {code(v['around'])} |")
    return "\n".join(lines) + "\n"


def put(path, block, mark="results"):
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(rf"(?s)(<!-- {mark} -->\n).*?(\n<!-- /{mark} -->)", lambda m: m[1] + block + m[2], text)
    if n != 1:
        raise SystemExit(f"{path.name}: the marks <!-- {mark} --> are missing")
    path.write_text(new, encoding="utf-8")


def next_version():
    tags = subprocess.run(["git", "tag"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    project = re.search(r'(?m)^version = "(.+)"', (ROOT / "pyproject.toml").read_text())[1]
    return subprocess.run([sys.executable, str(ROOT / ".github/next_version.py"), project], input=tags, capture_output=True, text=True, check=True).stdout.split()[0]


def version_of(tag):
    return tag.removeprefix("v").replace("-beta.", "b") if tag else next_version()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", help="default: the next release")
    ap.add_argument("--print", action="store_true")
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    version = version_of(args.version)
    from zytto.detectors import Gliner, Rizzo
    now, visible = run(Engine([Rizzo(), Gliner()], b"x" * 32), args.quick)
    now = {"version": version, **now}
    if args.print or args.quick:
        print(readme(now), guide([now]), leaks(version, visible), sep="\n\n")
        return
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{version}.json").write_text(json.dumps(now, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    number = lambda p: [int(x) for x in re.findall(r"\d+", p.stem)]  # noqa: E731
    every = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RESULTS.glob("*.json"), key=number)]
    put(ROOT / "README.md", readme(every[-1]))
    if every[-1]["version"] == version:
        put(ROOT / "GUIDE.md", guide(every))
        (RESULTS / "leaks.md").write_text(leaks(version, visible), encoding="utf-8")


if __name__ == "__main__":
    main()
