"""What the detectors miss in documents: names in file names, surnames after a title, dates, and values that OCR read slightly wrong."""
import bisect
import re
import unicodedata
from datetime import date

from .patternfiles import PATTERNS
from .policy import _BIRTH, _DOCUMENT, CANON, COMMON, IGNORED, PLACEHOLDER, TITLE
from .rules import _FILE
from .spans import Span, cut, grow_to_word
from .text import trie_regex

_WORD = r"[A-ZÀ-Þ][^\W\d_]{2,}(?:['’-][^\W\d_]+)*"
_TITLE = PATTERNS.regex(r"\b(?i:{title})\.?(?i:{title_end}\.?)?[ \t]+(" + _WORD + r")(?:[ ](" + _WORD + r"))?")
TITLES = PATTERNS.set("title") | {PATTERNS.words["title_end"]}
_LETTERS = re.compile(r"(?:[^\W\d_][\u0300-\u036f]*)+")  # with the accents that a Mac writes on their own


def _pieces(run):
    """(start, end) of each word in MarioRossi, PDFRossi or ROSSI, in any alphabet."""
    start = 0
    for i in range(1, len(run)):
        if run[i].isupper() and (not run[i - 1].isupper() or run[i + 1:i + 2].islower()):
            yield start, i
            start = i
    yield start, len(run)


_PAPER = PATTERNS.regex(r"(?i)\.{paper}\b")


def filename_words(text, small=False, paper=False):
    """Include standalone stems and words before page numbers, even without model hits. small: also those without a capital.
    paper: only in the names of documents, not of pictures and plain text."""
    for match in _DOCUMENT.finditer(text):
        if paper and not _PAPER.match(text, match.end()):
            continue
        stem = match[0]
        if PLACEHOLDER.search(stem):
            stem = PLACEHOLDER.sub(lambda m: '_' * len(m[0]), stem)
        for run in _LETTERS.finditer(stem):
            for a, b in _pieces(run[0]):
                word = run[0][a:b]
                if len(word) >= 3 and (small or word[0].isupper()) and word.lower() not in COMMON:
                    yield word, match.start() + run.start() + a


def in_file_names(text, shown=()):
    """Every word there that can be a name, hidden only where it stands: Visentin in Referto_Visentin.pdf.
    shown: words that may stay, in small letters."""
    return [Span(at, at + len(word), "REF", "file") for word, at in filename_words(text, True) if word.casefold() not in shown]


def surnames(text, spans):
    names = set()
    for match in _TITLE.finditer(PLACEHOLDER.sub(' ', text)):
        names.add(match[2] or match[1])
    filenames = {word.casefold() for word, _ in filename_words(text)}
    for span in spans:
        if span.label != "PERSON" or span.source in ("here", "file"):  # a doubtful James May must not hide every "may"
            continue
        words = text[span.start:span.end].strip().split()
        if words and re.fullmatch(_WORD, words[-1]) and (
            len(words) > 1 or words[-1].casefold() in filenames or span.source == "rules"
        ):
            names.add(words[-1])
    return {n for n in names if n.casefold() not in COMMON and n not in ("PERSON", "SECRET", "ADDRESS")}


_FULL = re.compile(rf"{_WORD}(?:[ ]{_WORD}){{1,3}}")
_LIST = PATTERNS.regex(rf"{_WORD}(?:[ -]{_WORD}){{0,2}}(?:, {_WORD}(?:[ -]{_WORD}){{0,2}}){{1,4}},? {{and}} {_WORD}")


def also(text, spans):
    """What belongs to a finding and stands beside it or later in the same text: "Gail" after "Gail Hughes", and all partners of
    "Tosi, Lovato e Brenna" when a model saw one of them. Only in this text: Virginia is a state in the next one."""
    named = sorted((s.start, s.end) for s in spans if s.label in ("PERSON", "ORG") and s.source != "doubt")
    if not named:
        return
    firsts = {w for s in spans if s.label == "PERSON" and s.source != "doubt" and _FULL.fullmatch(full := text[s.start:s.end].strip())
              for w in full.split() if w.lower() not in COMMON}
    taken = iter(named)
    reach = next(taken)
    for m in _LIST.finditer(text):
        while reach and reach[1] <= m.start():
            reach = next(taken, None)
        if not reach:
            break
        if reach[0] < m.end():
            firsts_here = [w for w in re.finditer(_WORD, m[0]) if w[0].lower() not in COMMON]
            yield from (Span(m.start() + w.start(), m.start() + w.end(), "PERSON", "column") for w in firsts_here)
    if firsts:
        for m in re.finditer(rf"(?<![\w@.-])(?:{'|'.join(map(re.escape, sorted(firsts, key=len, reverse=True)))})(?![\w@-]|\.\w)", text):
            yield Span(m.start(), m.end(), "PERSON", "column")


# The host and what follows it. Quotes, brackets, a pipe and the full stop of a sentence end a link.
_LINK = re.compile(r"""(?i)(?:(?:\b[a-z]{1,12})?://(?:www\.)?|(?<![\w@./-])www\.)((?:[\w-]+\.)+[a-z]{2,}(?![\w-]))(?::\d+)?(?:[/?#]([^\s<>"'`()\[\]{}\\|]*[\w/=]))?""")


def whole(text, spans, tags):
    """The final findings, with what would give them away beside them: the rest of a link to a private host, and of a word (m3 of m3valtrini).
    The domain of a private mail address is such a host. Secrets and placeholders (tags) in there stay on their own."""
    secrets, spans = [s for s in spans if s.label == "SECRET"], sorted((s for s in spans if s.label != "SECRET"), key=lambda s: s.start)
    ends, wider, places = [s.end for s in spans], [], []
    homes = {text[s.start:s.end].rpartition("@")[2].casefold() for s in spans if s.label == "EMAIL"}
    homes = {h for h in homes if not COMMON & {*h.split(".")[:-1]}}  # github.com is nobody's
    for m in _LINK.finditer(text) if spans else ():
        i = bisect.bisect_right(ends, m.start(1))
        starts = [m.start(1) + n for n in range(len(m[1])) if not n or m[1][n - 1] == "."]
        hit = spans[i].start if i < len(spans) and spans[i].start < m.end(1) else next((a for a in starts if text[a:m.end(1)].casefold() in homes), None)
        if hit is not None:
            first = max(a for a in starts if a <= max(hit, m.start(1)))  # news. of news.valtrini.test says nothing
            wider += [Span(a, b, "ID", "word") for a, b in ((first, m.end(1)), m.span(2)) if a < b]
            places.append(m.span())
    words, b = {}, 0
    for s in [p for s in spans for p in cut(s, places)]:
        if s.end <= b:
            continue  # the same word again
        a, b = grow_to_word(text, s.start, s.end)
        if re.search(r"[^\W\d_]", text[a:s.start] + text[s.end:b]) and (text[a:b].islower() or text[a:b].isupper()):
            words[a, b] = Span(a, b, s.label, "word")
    places = sorted([*places, *words])
    holes = sorted([(s.start, s.end) for s in secrets] + tags)
    out = secrets
    for s, taken in [*((s, holes) for s in [*wider, *words.values()]), *((s, places) for s in spans)]:
        parts = cut(s, taken)
        out += parts if parts == [s] else [Span(p.start + m.start(), p.start + m.end(), p.label, "word") for p in parts if (m := re.search(r"\w(?:.*\w)?", text[p.start:p.end], re.S))]
    return out


_WHEN = PATTERNS.regex(r"(?i)\s+{when}\s*$")
_BESIDE = re.compile(r"[\s,;()/|-]{0,4}")  # between the parts of an address, also in a table
_MONEY = PATTERNS.regex(r"[$€£]|(?i:\b{currency}\b)|^\s*\d{1,3}(?:[.,' ]?\d{3})*[.,]\d\d\s*$")
_NAMED = re.compile(r"[A-ZÀ-Þ][^\n()\[\]{}<>=;$]{2,60}")
_PRIVATE = {"PERSON", "EMAIL", "PHONE", "ADDRESS", "CF", "IBAN", "ID", "CARD", "ACCOUNT", "PLATE", "BIRTHDATE"}


def _long_ago(day):
    """At least ten years: not the date of today or of a contract."""
    now = date.today().year
    if year := re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)", day):
        return int(year[0]) <= now - 10
    short = re.search(r"\d{1,2}[-/.]\d{1,2}[-/.](\d\d)(?!\d)", day)
    return bool(short) and not now % 100 - 10 < int(short[1]) <= now % 100 + 1


_LOGIN = re.compile(r"(?<![\w@./\\$#%&~<\[{-])(?:(?<!=)|(?=[^\W\d_]{2,20}\d{2,6}(?!\w)))(?=[^\W\d_])(?=[\w.-]*[\d._-])[^\W_]+(?:[._-][^\W_]+){0,3}(?![\w@/\\(\[={-]|\.\w|:\w)")
SURE = .5
_DOUBLE = re.compile(r"(?<![^\W_])[A-ZÀ-Þ][^\W\d_]+(?:-[A-ZÀ-Þ][^\W\d_]+)+")  # Anna-Maria
_CALL = re.compile(r"\w[(\[]$")


def logins(text, models, spans):
    """User names in ordinary text, which the models take for a person: sandra.young, Isabela2001. And what is made of a name in the same
    text: l.almansoori after Leena Almansoori. In code, name.word is something else."""
    people = [s for s in models if CANON.get(s.label, s.label) == "PERSON" and s.source != "doubt" and s.score >= SURE]
    named = {w.casefold() for s in [*spans, *people] if CANON.get(s.label, s.label) == "PERSON" and s.source != "doubt"
             for w in re.findall(r"[^\W\d_]{3,}", text[s.start:s.end]) if w.lower() not in COMMON}
    if not named and not people:
        return
    people = sorted((s.start, s.end) for s in people)
    found, at = set(), 0
    # A model may see only the first half of Oderwald-Nerger.
    ends = {b for _, b in people}
    yield from (Span(m.start(), m.end(), "PERSON", "here") for m in _DOUBLE.finditer(text) if any(b in ends for b in range(m.start() + 1, m.end())))
    tokens = [m for m in _LOGIN.finditer(text) if not TITLE.match(text, m.start()) and not _DOUBLE.fullmatch(m[0]) and not _FILE.search(m[0]) and not _DOCUMENT.match(m[0]) and m[0].lower() not in COMMON and not PLACEHOLDER.search(m[0]) and not _CALL.search(text, max(0, m.start() - 2), m.start())]
    for m in tokens:
        while at < len(people) and people[at][1] <= m.start():
            at += 1
        parts = [w.casefold() for w in re.findall(r"[^\W\d_]+", m[0])]
        whole = "".join(parts)
        seen = at < len(people) and people[at][0] < m.end() and (len(whole) >= 4 and (len(parts) > 1 or re.search(r"\d\d$", m[0])) or re.fullmatch(r"[^\W\d_]\.[^\W\d_]{2,}|[^\W\d_]{2,}\d{4}", m[0]))
        made = any(p in named for p in parts) and len(parts) > 1 and all(p in named or len(p) == 1 for p in parts) or \
            len(whole) <= 60 and any(whole[i:] in named and (i == 1 or whole[:i] in named) for i in range(1, len(whole) - 3))
        if seen or made:
            found.add(m[0])
    yield from (Span(m.start(), m.end(), "USERNAME", "here") for m in tokens if m[0] in found)


def unsure(text, models, spans, shown, known=()):
    """What is hidden to be safe, only where it stands: doubtful findings, dates that a model takes for a birth date, and places
    beside a street or in a text with other private data. shown(value): it must stay visible, as the user said.
    known: values that have a placeholder. The AI must find a place under the same name again."""
    def here(s, label):
        a, b = grow_to_word(text, s.start, s.end)
        value = text[a:b]
        if b - a >= 2 and value.lower() not in COMMON and not PLACEHOLDER.search(value) and not shown(value, label):
            return Span(a, b, label, "here", s.score)

    found, places, dates = [], [], []
    for s in models:
        label = CANON.get(s.label, s.label)
        if s.label in IGNORED:
            late = _WHEN.search(text, s.start, s.end)
            places.append(Span(s.start, late.start(), s.label, s.source, s.score) if late else s)
        elif label == "BIRTHDATE":
            dates.append(s)
        elif s.source == "doubt" and not _MONEY.search(value := text[s.start:s.end]) and (label in ("PERSON", "ORG", "ADDRESS") or sum(c.isdigit() for c in value) >= 6):
            found.append(here(s, label))
    found = [s for s in found if s]
    private = any(s.label in _PRIVATE for s in [*spans, *found])
    for s in dates:
        if _BIRTH.search(text[max(0, s.start - 60):s.end + 30]) or (private or s.score >= .5) and _long_ago(text[s.start:s.end]):
            found += [x for x in [here(s, "BIRTHDATE")] if x]
    near = [s for s in [*spans, *found] if s.label == "ADDRESS"]
    if places:
        found += [x for s in places if (private and s.label != "ZIPCODE" or text[s.start:s.end].strip() in known) and s.score >= .5 and re.search(r"[^\W\d_]{3}", text[s.start:s.end]) and (x := here(s, "ADDRESS"))]
    left = [x for s in places if (x := here(s, "ADDRESS"))]
    while left:  # street, postcode, town, province: each one brings the next
        starts, ends = {s.start for s in near}, {s.end for s in near}
        reached = [s for s in left if any(s.start - n in ends and _BESIDE.fullmatch(text, s.start - n, s.start) or s.end + n in starts and _BESIDE.fullmatch(text, s.end, s.end + n) for n in range(5))]
        if not reached:
            break
        found += reached
        near, gone = reached, {*reached}
        left = [s for s in left if s not in gone]
    found += [s for s in logins(text, models, spans) if not shown(text[s.start:s.end], s.label)]
    # A name that a model saw at one place stands for the same at the others.
    names = {v: s.label for s in [*spans, *found] if s.label in ("PERSON", "ORG") and _NAMED.fullmatch(v := text[slice(*grow_to_word(text, s.start, s.end))])
             and v.lower() not in COMMON and not shown(v, s.label)}
    names = {v.upper(): label for v, label in names.items()} | names
    if names:
        found += [Span(m.start(), m.end(), names[m[0]], "here") for m in re.finditer(rf"(?<![\w@.-]){trie_regex(list(names))}(?![\w@-]|\.\w)", text)]
    return found


_LOOKALIKE = str.maketrans("oilsbzg|!", "011582611")


def _skeleton(text):
    """(letters and digits with lookalikes made equal, position of each in text)"""
    out, at = [], []
    for i, c in enumerate(text):
        for x in unicodedata.normalize("NFKD", c).casefold().translate(_LOOKALIKE):
            if x.isalnum():
                out.append(x)
                at.append(i)
    return "".join(out), at


def _positions(text, piece):
    at = text.find(piece)
    while at >= 0:
        yield at
        at = text.find(piece, at + 1)


def _closest(window, value):
    """(errors, start, end) of the part of window most like value."""
    row = [(0, j) for j in range(len(window) + 1)]
    for i, c in enumerate(value, 1):
        new = [(i, 0)]
        for j, w in enumerate(window, 1):
            new.append(min((row[j - 1][0] + (c != w), row[j - 1][1]), (row[j][0] + 1, row[j][1]), (new[-1][0] + 1, new[-1][1])))
        row = new
    end = min(range(len(row)), key=lambda j: row[j][0])
    return row[end][0], row[end][1], end


def _near_misses(text, value):
    """Where text holds value with a few wrong characters, or a long piece of a number."""
    found, at = _skeleton(text)
    want, _ = _skeleton(value)
    size, spans = len(want), []
    if size < 5:  # a short number, also inside a longer one
        return [(p, p + len(value)) for p in _positions(text, value)] if size == 4 and value.isdigit() else []
    allowed = max(1, size // 5)
    cuts = [size * i // (allowed + 1) for i in range(allowed + 2)]
    tried = set()
    for a, b in zip(cuts, cuts[1:]) if size <= 60 else ():  # with so few errors, at least one of these pieces is intact
        for pos in _positions(found, want[a:b]):
            if pos - a in tried or spans and spans[-1][0] <= pos and pos + b - a <= spans[-1][1]:
                continue
            tried.add(pos - a)
            low = max(0, pos - a - allowed)
            errors, start, end = _closest(found[low:pos - a + size + allowed], want)
            if errors <= allowed and end > start:
                spans.append((low + start, low + end))
    if size > 60 or size >= 10 and sum(c.isdigit() for c in value) >= 6:  # a narrow field shows only a part
        long = 10 if size > 60 else 6
        pieces = {want[i:i + long] for i in range(size - long + 1)}
        spans += [(p, p + long) for p in range(len(found) - long + 1) if found[p:p + long] in pieces]
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1] + 2:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a, b])
    return [(at[a], at[b - 1] + 1) for a, b in merged]


def mask_typed(text, engine):
    """OCR may read a value slightly wrong, which no exact match finds: looks for those computer use typed and,
    in images, for every bank or tax number known so far."""
    with engine.lock:
        typed = dict(engine.typed)
        if text.startswith("[Text of the image"):
            typed |= {v: k for t, v in engine.by_tag.items() if (k := t.rsplit("_", 1)[0]) in ("IBAN", "CARD", "CF") and len(v) >= 13 or t.startswith("PERSON_") and " " in v and len(v) >= 10}
        if (old := engine.near.get(text)) and old[0] == typed.keys():
            return old[1]
    new = text
    for value, label in typed.items():
        tags, parts = PLACEHOLDER.findall(new), PLACEHOLDER.split(new)
        for i, part in enumerate(parts):
            for a, b in reversed(_near_misses(part, value)):
                with engine.lock:  # a placeholder of its own: what is on screen may really be wrong
                    part = part[:a] + engine._tag(label, part[a:b]) + part[b:]
            parts[i] = part
        new = "".join(x for pair in zip(parts, [*tags, ""]) for x in pair)
    with engine.lock:
        if len(engine.near) >= 128:
            engine.near.pop(next(iter(engine.near)))
        engine.near[text] = frozenset(typed), new
    return new


_DATE = PATTERNS.regex(r"(?i)(?<!\d)(?:{year}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.](?:\d{4}|\d{2})|(?:\d{1,2}\s+)?{month_name}\s+(?:\d{1,2},?\s+)?\d{4})(?!\d)")


def strict_spans(text, models, date='ID'):
    for m in _DATE.finditer(text):
        yield Span(m.start(), m.end(), date, 'rules')
    for s in models:
        if s.label in ('CITY', 'PROVINCE', 'ZIPCODE', 'ORG', 'FULLNAME', 'PERSON'):
            label = {'ORG':'ORG', 'PERSON':'PERSON', 'FULLNAME':'PERSON'}.get(s.label, 'ADDRESS')
            value = text[s.start:s.end].strip()
            if len(value) >= 2 and value.casefold() not in COMMON:
                yield Span(s.start, s.end, label, 'strict')
