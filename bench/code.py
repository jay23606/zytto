"""How well does --zytto-code do on the public documents of bench.report, next to the normal mode and --zytto-max?

    uv run --group bench python -m bench.code [--count 60] [--normal]        --normal also measures the other two, which is slow
    uv run --group bench python -m bench.code --normal --write                writes the table of README.md and the numbers of the menu

hidden: every letter and digit of a private value is hidden. readable: none is. In between, a part of it can be read.
lost: ordinary words that are hidden although they are nobody's data. Files of code hold no private data at all.
The files that the user added or left out do not count here: it always measures what Zytto brings."""
import argparse
import json
import random
import re
import time
from collections import Counter

from bench import public, report, sessions
from zytto.engine import Engine
from zytto.code import dictionary, files, menu, mode, rules
from zytto.policy import COMMON
from zytto.privacy import _pieces

_WORD = re.compile(r"[^\W_]+")
UNKNOWN, ORDINARY, CLEAN = "surname", "ordinary word", "Code (no private data)"
PROSE = {"chat_it", "chat_en", "whatsapp", "meeting_notes", "mail_thread", "newsletter", "medical", "invoice", "ticket"}  # in bench.sessions. The rest are files of a project


def built_in(hide=frozenset()) -> mode.Mode:
    """The mode with the files of the program only, whatever the user chose."""
    def ours(all_files):
        return [f for f in all_files if "/own/" not in f.key]
    return mode.Mode(rules.combine(ours(rules.files())), dictionary.Dictionary(ours(dictionary.files())), hide)


def engine_for(which: mode.Mode | None, shared: Engine | None = None, strict: bool = False) -> Engine:
    engine = sessions.fresh(shared) if shared else Engine([], b"x" * 32)
    engine.code, engine.strict = which, strict
    return engine


def private(doc):
    """(start, end, kind) of what must be hidden, as bench.public counts it."""
    text = doc["text"]
    for start, end, label in doc["spans"]:
        kind = public.KIND.get(label) or ("dates" if label in ("date", "date_time") else None)
        if kind == "addresses" and "," in text[start:end]:
            end = text.index(",", start)
        if kind == "names" and (title := public.TITLE.match(text, start, end)):
            start = title.end()
        if kind and "[" not in text[start:end] and text[start:end].lower() not in COMMON:
            yield start, end, kind


def measure(docs, *how) -> dict:
    out = {"values": [], "words": 0, "lost": Counter(), "seconds": 0.0, "characters": 0, "not sent": 0}
    for doc in docs:
        text, engine = doc["text"], engine_for(*how)
        began = time.perf_counter()
        try:
            mask = public.covered(len(text), public.sent_spans(text, engine))
        except (public.Blocked, public.ResidualData):
            out["not sent"] += 1
            continue
        finally:
            out["seconds"] += time.perf_counter() - began
            out["characters"] += len(text)
        for start, end, kind in private(doc):
            seen = [not mask[i] for i in range(start, end) if text[i].isalnum()]
            out["values"].append((kind, "readable" if all(seen) else "part" if any(seen) else "hidden", text[start:end]))
        theirs = public.covered(len(text), [(a, b) for a, b, _ in doc["spans"]])
        for m in _WORD.finditer(text):
            if m[0].isalpha() and not any(theirs[m.start():m.end()]):
                out["words"] += 1
                if any(mask[m.start():m.end()]):
                    out["lost"][m[0]] += 1
    return out


def plant(text: str, old: str, new: str) -> tuple[str, list[tuple[int, int]]]:
    """The text with another name instead of old, in the same spelling, and in three lines at the end. And where it is."""
    text = re.sub(re.escape(old), lambda m: new.upper() if m[0].isupper() else new.capitalize() if m[0][0].isupper() else new, text, flags=re.I)
    text += f"\n# TODO ask the team of {new.capitalize()} about this\nHOST = \"db.{new}.internal\"\nPATH = \"/srv/{new}/data\"\n"
    return text, [m.span() for m in re.finditer(new, text, re.I)]


def with_names(count: int, seed: int = 11):
    """(kind, text, places): real files in which a word of the project's own names becomes the name of a client. One time a surname, one time an
    ordinary word: some projects are called Ferretto, others Bluebird."""
    from faker import Faker  # not in the installation that the tests use
    r, fake = random.Random(seed), [Faker(x) for x in ("it_IT", "de_DE", "en_US", "fr_FR", "es_ES")]
    for i, f in enumerate(fake):
        f.seed_instance(i)
    known = built_in().dictionary
    ordinary = [w for w in sorted(known.common.all) if 5 <= len(w) <= 8 and w.isalpha()]
    surnames = (re.sub(r"\W", "", r.choice(fake).last_name()).lower() for _ in iter(int, 1))
    for _, text in sessions.clean(report.CODE, seed, count, report.PACKAGES):
        parts = Counter(m[0][a:b].lower() for m in re.finditer(r"[^\W\d]+", text) for a, b in _pieces(m[0]) if b - a > 4 and (a or b < len(m[0]) or text[m.end():m.end() + 1] == "_"))
        words = [w for w, n in parts.most_common(25) if n >= 2]
        if len(words) > 1:
            first, second = r.sample(words, 2)
            yield UNKNOWN, *plant(text, first, next(w for w in surnames if w.isascii() and 5 <= len(w) <= 11))
            yield ORDINARY, *plant(text, second, r.choice(ordinary))


def in_code(files, *how) -> dict[str, float]:
    """kind -> share of the places of the name where all of it is hidden"""
    places = {}
    for kind, text, spots in files:
        try:
            mask = public.covered(len(text), public.sent_spans(text, engine_for(*how)))
        except (public.Blocked, public.ResidualData):
            continue
        places.setdefault(kind, []).extend(all(mask[a:b]) for a, b in spots)
    return {kind: 100 * sum(found) / len(found) for kind, found in places.items()}


def in_projects(count: int, *how) -> float:
    """Share of the private values that are hidden in SQL, .env, JSON, CSV, YAML, logs, diffs and tests, in whole sessions."""
    values = sessions.run(engine_for(*how), count, 21, ("claude",))["values"]  # the code mode knows no other client
    found = [v["hidden"] for v in values if v["where"] not in PROSE]
    return 100 * sum(found) / len(found)


def summed(found: list[dict]) -> dict:
    """What measure() says about several sets, as shares of 100."""
    def hidden(dates):
        values = [v[1] == "hidden" for f in found for v in f["values"] if (v[0] == "dates") == dates]
        return 100 * sum(values) / len(values) if values else None
    return {"documents": hidden(False), "dates": hidden(True), "lost": 100 * sum(f["lost"].total() for f in found) / sum(f["words"] for f in found),
            "seconds": 1e4 * sum(f["seconds"] for f in found) / sum(f["characters"] for f in found)}


MODES = {"Documents (AI)": ("Documents mode", "Mails, contracts, customer data", "AI models on your computer find names, companies and addresses. Asks you when in doubt"),
         "Code": ("Code mode <sub>alpha</sub>", "Source code and logs", "No AI, almost no wait. Hides every word it doesn't know"),
         "Max": ("Max mode <sub>alpha</sub>", "When privacy matters more than speed", "Both together, with all dates and places. The AI understands a little less")}


def table(reached: dict[str, dict]) -> str:
    """For README.md. reached: mode -> what it reached. In HTML, because one heading spans the three modes."""
    light = lambda x: f"{'🟢' if x >= 95 else '🟡' if x >= 80 else '🔴'} {report.percent(x)}"  # noqa: E731
    wait = lambda x: f"{x:.{int(x < 1)}f} s"  # noqa: E731 - it differs a lot from one computer to the next
    hides = {"Documents and mails": "documents", "Project files: SQL, .env, JSON, logs": "projects", "Client names in source code": UNKNOWN,
             "Client names like normal words: Bluebird": ORDINARY, "Dates in documents": "dates"}
    row = lambda name, cells: f"<tr><td><b>{name}</b></td>" + "".join(f'<td align="center">{x}</td>' for x in cells) + "</tr>"  # noqa: E731
    band = lambda text: f'<tr><th colspan="4" align="left"><b>{text}</b></th></tr>'  # noqa: E731
    said, got = [MODES[name] for name in MODES], [reached[name] for name in MODES]
    return "\n".join(["<table>", '<tr><th></th><th colspan="3">Choose one mode</th></tr>', "<tr><th></th>" + "".join(f'<th width="24%">{x[0]}</th>' for x in said) + "</tr>",
                      row("Best for", (x[1] for x in said)), row("How it works", (x[2] for x in said)),
                      band("How much this mode hides"), *(row(name, (light(x[key]) for x in got)) for name, key in hides.items()),
                      band("What this mode costs"), row("Harmless code words hidden by mistake", (report.percent(x["lost"]) for x in got)),
                      row("Wait for 10,000 new characters", (wait(x["seconds"]) for x in got)), "</table>", "",
                      "🟢 95% or more · 🟡 80 to 95% · 🔴 less than 80%: choose another mode, or add the name with `zytto hide`", "",
                      "<sub>Code hides dates only if you tick them in `zytto config`.</sub>"])


def line(name, found) -> str:
    values = [v for v in found["values"] if v[0] != "dates"]
    share = lambda kind: f"{100 * sum(v[1] == kind for v in values) / len(values):5.1f}%" if values else "     -"
    return (f"{name:34}{len(values):>7}{share('hidden'):>9}{share('part'):>9}{share('readable'):>9}{100 * found['lost'].total() / max(found['words'], 1):>8.1f}%"
            f"{1e6 * found['seconds'] / found['characters']:>11.1f}" + (f"   {found['not sent']} not sent" if found["not sent"] else ""))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--files", type=int, default=40, help="files of source code that get the name of a client")
    parser.add_argument("--sessions", type=int, default=12, help="invented working sessions with the files of a project")
    parser.add_argument("--normal", action="store_true")
    parser.add_argument("--write", action="store_true", help="put the table into README.md")
    parser.add_argument("--version", help="default: the next release")
    parser.add_argument("--show", type=int, default=0, help="so many examples of what was readable and of what was lost")
    args = parser.parse_args()
    if args.write and not args.normal:
        parser.error("--write needs --normal: the table has all modes")
    sets = {name: public.with_private_data(report.download(name), args.count) for name in report.SETS}
    sets[CLEAN] = [{"text": text, "spans": []} for _, text in sessions.clean(report.CODE, 7, 30, report.PACKAGES)]
    with_dates = built_in(frozenset(["dates"]))
    modes = {"Code": (with_dates, None)}
    if args.normal:
        from zytto.detectors import Gliner, Rizzo
        shared = Engine([Rizzo(), Gliner()], b"x" * 32)
        modes |= {"Documents (AI)": (None, shared), "Max": (with_dates, shared, True)}
    files, reached = list(with_names(args.files)), {}
    print(f"{'':34}{'values':>7}{'hidden':>9}{'part':>9}{'readable':>9}{'lost':>9}{'s per M':>11}")
    for mode_name, how in modes.items():
        found = {name: measure(docs, *how) for name, docs in sets.items()}
        for name, one in found.items():
            print(line(f"{mode_name[:7]:7} {name}", one), flush=True)
            for seen in ("readable", "part") if args.show else ():
                print("   ", seen, [(v, kind) for kind, x, v in one["values"] if x == seen][:args.show])
            if args.show:
                print("    lost", one["lost"].most_common(args.show))
        documents, clean = summed([one for name, one in found.items() if name != CLEAN]), summed([found[CLEAN]])
        reached[mode_name] = in_code(files, *how) | {"projects": in_projects(args.sessions, *how), "documents": documents["documents"], "dates": documents["dates"], "lost": clean["lost"], "seconds": clean["seconds"]}
    out = table(reached)
    print(f"\n{len(files) // 2} files with names\n\n{out}")
    if args.write:
        now = {"version": report.version_of(args.version), **report.origin()}
        report.put(report.ROOT / "README.md", f"{out}<br>\n<sub>{report.measured(now)}. Times on {now['computer']}.</sub>", "code results")
        menu.NUMBERS.write_text(json.dumps({name: {"names": one[UNKNOWN], "documents": one["documents"]} for name, one in reached.items()}, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
