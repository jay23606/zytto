"""Stage 1: patterns, confirmed by a check digit wherever the format has one. The patterns are in patterns/*.toml. Here is what no pattern can say."""
from __future__ import annotations

import ipaddress
import re
import unicodedata

from . import fields, mrz
from .checksums import first_card, first_iban, luhn, valid_cf, valid_dni
from .patternfiles import PATTERNS
from .spans import Span
from .text import normal_view

DUMMY, _TYPES, PUBLIC_EMAILS = map(PATTERNS.set, ("dummy", "types", "public_email"))
SHORT_CODE_KEY, SECRET_KEY = PATTERNS.regex("{short_code_key}"), PATTERNS.regex("(?i){secret_key}")
_FILE = PATTERNS.regex(r"(?i)\.{file_type}$")
_LABEL, _NO_SECRET = PATTERNS.regex("(?i){is_label}"), PATTERNS.regex("{no_secret_name}$")
_FULL_LINE = PATTERNS.regex("{line_start}[A-Z0-9_]{1,80}=")
_VAT, _NO_PHONE = PATTERNS.regex("(?i){vat_name}"), PATTERNS.regex("(?i){not_a_phone}")


def _public_ip(s: str) -> bool:
    try:
        ip = ipaddress.ip_address(s)
    except ValueError:
        return False
    return not (ip.is_loopback or ip.is_unspecified)


_REFERENCE = PATTERNS.regex([
    r"\$\w+|\$\{\w+\}|\$\{\{.*\}\}|\$\(.*\)|<[\w .|-]+>|\([A-Za-z_.]+|[A-Za-z_]\w*(?:\.\w+)+\[\w*\]|\{\{.*\}\}|%\w+%|\[[\w .-]+\]|"
    r"(?i:{reads_a_setting}.*|{types})|"
    r"[A-Za-z_][\w.]*\(.*\)[;,)]*|(?:~|\.{1,2})?/[\w./@+-]*"])


# Words, and brackets or dots between them: Token[]): and rows.map((item) and dict[str, are code. Also /[a-z]+/, and *const. Not abc)def9: no letter
# comes right after a bracket
_CODE = re.compile(r"(?!\S*[)\]}]\w)(?=[^()\[\]<>{}]*[()\[\]<>{}]|[*&])(?:[()\[\]<>{}|&*?!.:/]|\[\d{1,3}\]|(?<![A-Za-z_\d])[A-Za-z_]+\d{0,2}(?![A-Za-z_\d]))+|/\S*[\[\\(]\S*")
_WORDS = re.compile(r"[A-Za-z_][A-Za-z_.]*")


def is_code(value: str) -> bool:
    """What stands beside the word password in code: string, Mapped[str], config.password. Not a word alone, such as sunflower."""
    value = value if "(" in value else value.rstrip(")")
    return bool("." in value.strip(".") and _WORDS.fullmatch(value) or _REFERENCE.fullmatch(value) or _CODE.fullmatch(value))


def secret_value(s: str, shortest: int = 6) -> bool:
    """Skip references to a secret, such as ${VAR}, os.environ[...], <token> or the path of a key file."""
    return len(s) >= shortest and not _REFERENCE.fullmatch(s)


_VARIABLE = re.compile(r"\$\w+|\$?\{.*\}|\$\(.*\)|<[\w .-]+>|%\w+%|\*+|\.+")


def _env_secret(m: re.Match) -> bool:
    name, value = m[0][:m.start(1) - m.start()].lower(), m[1]
    if value.lower() in DUMMY or _NO_SECRET.search(name) and re.fullmatch(r"[A-Za-z_-]+", value):
        return False
    if "pass" in name and re.search(r"\d", value) and re.fullmatch(r"\w+\(\d*\)|\S{4,5}", value):
        return not _VARIABLE.fullmatch(value) and not value.isdigit()
    return secret_value(value) and not value.isdigit()


def _assigned_secret(m: re.Match) -> bool:
    """`password: string` and `token = getToken` are code; `PASSWORD=word` in an env file is not."""
    value = m[1]
    if value[0] in "\"'":
        value = value[1:-1]
        if value.lower() in DUMMY:
            return False
        if "pass" in m[0][:m.start(1) - m.start()].lower():
            return len(value) >= 4 and not _VARIABLE.fullmatch(value) and (bool(re.search(r"\d", value)) or not _LABEL.search(value))
        return secret_value(value) and not re.fullmatch(r"[A-Za-z]+(?:[ _.:-][A-Za-z]+)*", value)
    if value.lower() in DUMMY:
        return False
    if value.isdigit():
        return bool(re.search(r"(?i)pass|pwd", m[0])) and len(value) >= 6 or len(value) >= 4 and bool(re.search(r"(?i)(?:passw(?:or)?d|pwd)\\?[\"']?\s*[:=]", m[0]))  # not password_length=1024
    if _WORDS.fullmatch(value) or _CODE.fullmatch(value):
        line = m.string.rfind("\n", 0, m.start()) + 1
        return bool(_FULL_LINE.fullmatch(m.string[line:m.start(1)][:320])) and _env_secret(m)
    return secret_value(value)


def _dni(m: re.Match, value: str) -> str | None:
    # "long n = 12345683L;" is a Java number, not a DNI. A labelled one is still found by its name.
    java = (re.fullmatch(r"\d{8}L", value) and m.string[max(0, m.start() - 20):m.start()].rstrip(" \t").endswith("=")
            and m.string.startswith((";", ",", ")"), m.end()))
    return value if not java and valid_dni(value) else None


def _link_code(s: str) -> bool:
    """A code nobody can guess, not words joined by hyphens or a name such as AuthenticationController2024."""
    kinds = [c.isdigit() and "0" or c.isupper() and "A" or "a" for c in s]
    return (sum(c.isdigit() for c in re.sub(r"(?:19|20)\d\d$", "", s)) >= 2 and any(c.isalpha() for c in s) and max(map(len, re.split(r"[_-]", s))) >= 16
            and sum(a != b for a, b in zip(kinds, kinds[1:])) >= len(s) / 8)


def _typed_password(m: re.Match, whole: str) -> str | None:
    """"the db password is A%kSw#uQ, put it in" and "user mills79 pass A%kSw#uQ". Not "pass user_id" or "the password is required!"."""
    value = whole.rstrip(".,;:!?)")
    mixed = re.search(r"[a-z]", value) and re.search(r"[A-Z]", value)
    odd = re.search(r"\w[#%^&*!$@~+=?]+\w", value)
    if not secret_value(value) or _FILE.search(value) or re.search(r"://|^[-$<{(\[]|\w\(|[/\\]|@\w+\.\w|^\w+=", value):
        return None
    if odd and (mixed or m[1]) or re.search(r"\d", value) and (m[1] and re.search(r"[A-Za-z]", value) or mixed and odd):
        return value if whole[-1] in ".,;:)" else whole  # an ! or ? at the end can be part of it
    return None


def number_label(n: int, key="") -> str | None:
    """A JSON number that is a card, a mobile phone or a VAT number by its digits alone."""
    s = str(n)
    if re.fullmatch(r"[2-6]\d{15}|3[47]\d{13}", s) and luhn(s):
        return "CARD"
    if re.fullmatch(r"3[2-9]\d{8}", s) and not _NO_PHONE.search(str(key)):
        return "PHONE"
    # One in ten numbers of this length fits the check digit, so the name must say it too.
    return "PIVA" if re.fullmatch(r"\d{10,11}", s) and luhn(s) and _VAT.search(str(key)) else None


def _odd(value: str) -> bool:
    return any(not c.isalpha() for c in value) or not (value.islower() or value.isupper() or value.istitle())


def _if(good):
    return lambda m, value: value if good(value) else None


# The names that the rules in patterns/*.toml can use: each gets what the pattern found and returns the value to hide, or None.
CHECKS = {
    "secret": _if(secret_value), "short_secret": _if(lambda s: secret_value(s, 4)), "random_code": _if(_link_code), "no_word": _if(_odd),
    "assigned_secret": lambda m, value: value if _assigned_secret(m) else None,
    "env_secret": lambda m, value: value if _env_secret(m) else None,
    "typed_password": _typed_password, "dni": _dni,
    "iban": lambda m, value: first_iban(value), "card": lambda m, value: first_card(value), "cf": _if(valid_cf), "luhn": _if(luhn),
    "public_ip": _if(_public_ip),
    "no_alphabet": _if(lambda s: s.replace(" ", "") not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
}
RULES = PATTERNS.rules(CHECKS)
STRUCTURED = {"EMAIL", "PHONE", "IBAN", "CF", "CARD", "PIVA"}
_ACCENT = re.compile("[\u0300-\u036f]")  # written as a character of its own, as on macOS and in PDFs


def _flat(text: str) -> str:
    """NFKC one character at a time, where positions stay the same: thin spaces, full-width digits."""
    if text.isascii():
        return text
    return "".join(n if len(n := unicodedata.normalize("NFKC", c)) == 1 else c for c in text)


def detect(text: str, *, structured_only=False) -> list[Span]:
    if not _ACCENT.search(text):
        return _detect(text, structured_only)
    view, starts, ends = normal_view(text, range(len(text)), range(1, len(text) + 1))
    return [Span(starts[s.start], ends[s.end - 1], s.label, s.source, s.score) for s in _detect(view, structured_only)]


def _detect(text: str, structured_only: bool) -> list[Span]:
    text = _flat(text)
    rules = [rule for rule in RULES if not structured_only or rule.label in STRUCTURED]
    out = [span for rule in rules if not rule.fallback for span in rule.find(text)]
    if structured_only:
        # Keep the original overlap handling for addresses inside connection strings.
        if any(s.label == "EMAIL" for s in out):
            return [s for s in _detect(text, False) if s.label in STRUCTURED]
    else:
        out += [Span(a, b, "PASSPORT", "rules") for a, b in mrz.find(text)]
        # "DNI 12345678Z" is found by its name and by its letter: keep one span.
        named = {(s.start, s.end) for s in out if s.label == "PASSPORT"}
        out = [s for s in out if s.label != "ID" or (s.start, s.end) not in named or not text[s.start:s.end][-8:-1].isdigit()]
        out += fields.detect(text)
    for rule in rules:
        if rule.fallback:
            known = [s for s in out if s.label == rule.label]
            out += [s for s in rule.find(text) if not any(k.start < s.end and s.start < k.end for k in known)]
    # In scheme://user:password@host the tail also looks like an email address.
    secrets = [s for s in out if s.label == "SECRET"]
    return [s for s in out if s.label != "EMAIL" or not any(x.start <= s.start < x.end for x in secrets)]
