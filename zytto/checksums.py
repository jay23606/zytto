"""Numbers with a check digit: whoever invents one gets it wrong nine times in ten."""
from __future__ import annotations

import re

_ODD = dict(zip("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                [1, 0, 5, 7, 9, 13, 15, 17, 19, 21,
                 1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11, 3, 6, 8,
                 12, 14, 16, 10, 22, 25, 24, 23]))


def cf_check_char(first15: str) -> str:
    total = 0
    for i, c in enumerate(first15.upper()):
        if i % 2 == 0:
            total += _ODD[c]
        else:
            total += int(c) if c.isdigit() else ord(c) - 65
    return chr(65 + total % 26)


def valid_cf(s: str) -> bool:
    """Italian tax code."""
    s = s.upper()
    return len(s) == 16 and cf_check_char(s[:15]) == s[15]


def valid_dni(s: str) -> bool:
    """Spanish DNI and NIE: the last letter is the number modulo 23. In a NIE, X, Y and Z count as 0, 1 and 2."""
    number = s[:-1].translate(str.maketrans("XYZ", "012"))
    return "TRWAGMYFPDXBNJZSQVHLCKE"[int(number) % 23] == s[-1]


def valid_birth(s: str) -> bool:
    """Czech and Slovak birth number, 890101/1234: the ten digits together are divisible by 11."""
    digits = re.sub(r"\D", "", s)
    return len(digits) == 10 and int(digits) % 11 == 0


def luhn(s: str) -> bool:
    digits = [int(c) for c in s if c.isdigit()]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return bool(digits) and total % 10 == 0


def valid_iban(s: str) -> bool:
    s = re.sub(r"\s", "", s).upper()
    if not 15 <= len(s) <= 34:
        return False
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def first_iban(value: str) -> str | None:
    """A pattern may swallow the words that follow, so shorten it until mod-97 fits."""
    for end in range(len(value), 14, -1):
        if not value[end - 1].isspace() and valid_iban(value[:end]):
            if end == len(value) or not value[end].isalnum():
                return value[:end]
    return None


_DAY = re.compile(r"(?<!\d)(?:19|20)\d\d-[01]\d-[0-3]\d")


def first_card(value: str) -> str | None:
    """A pattern may swallow the next number, so shorten it until the check digit fits."""
    if day := _DAY.search(value):  # the end of one log line and the date at the start of the next
        value = value[:day.start()]
    for end in range(len(value), 12, -1):
        digits = re.sub(r"\D", "", value[:end])
        if value[end - 1].isdigit() and not value[end:end + 1].isdigit() and len(digits) >= 13 and luhn(digits):
            return value[:end]
    return None
