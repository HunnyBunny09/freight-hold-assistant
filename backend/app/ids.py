"""Shipment identifiers: find and normalise job, B/L and container numbers.

These three keys link every source together (exports, tracker, emails, PDFs).
Container numbers follow ISO 6346: 4 letters (owner + 'U') + 6 digits + 1 check digit.
The check digit lets us repair common OCR misreads (S->5, O->0, I->1 ...) with confidence.
"""
from __future__ import annotations

import re

# ISO 6346 letter values (multiples of 11 are skipped)
_LETTER_VALUES = {}
_v = 10
for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    if _v % 11 == 0:
        _v += 1
    _LETTER_VALUES[_ch] = _v
    _v += 1

# Characters OCR often confuses with digits
_OCR_DIGIT_FIX = str.maketrans({"O": "0", "Q": "0", "D": "0", "S": "5", "I": "1",
                                "L": "1", "|": "1", "B": "8", "Z": "2", "G": "6"})

JOB_RE = re.compile(r"\b(IM|EX)\s?-?(\d{6})\b", re.IGNORECASE)
BL_RE = re.compile(r"\b(MRDN|ORCH|PLCN|TJMR)\s?-?(\d{8})\b", re.IGNORECASE)
# owner code (3 letters + U), 6 serial chars, 1 check char; separators: space, dash, none
CNTR_RE = re.compile(r"\b([A-Z]{3}U)[\s\-]?([0-9OQDSILBZG|]{6})[\s\-]?([0-9OQDSILBZG|])\b",
                     re.IGNORECASE)


def check_digit(first10: str) -> int:
    """ISO 6346 check digit for the first 10 characters (e.g. 'TZWU567594')."""
    total = 0
    for i, ch in enumerate(first10.upper()):
        val = _LETTER_VALUES[ch] if ch.isalpha() else int(ch)
        total += val * (2 ** i)
    return total % 11 % 10


def normalise_container(raw: str) -> tuple[str | None, bool]:
    """Return (canonical container number, check_digit_ok).

    'HRDU 519352 2', 'TZWU-8129542', 'fqvu6135324' -> 'HRDU5193522' etc.
    Returns (None, False) if the text does not look like a container number.
    """
    m = CNTR_RE.search(raw.upper())
    if not m:
        return None, False
    owner = m.group(1).upper()
    serial = m.group(2).upper().translate(_OCR_DIGIT_FIX)
    check = m.group(3).upper().translate(_OCR_DIGIT_FIX)
    if not (serial.isdigit() and check.isdigit()):
        return None, False
    number = owner + serial + check
    return number, check_digit(number[:10]) == int(check)


def find_jobs(text: str) -> list[str]:
    return sorted({(a + b).upper() for a, b in JOB_RE.findall(text)})


def find_bls(text: str) -> list[str]:
    return sorted({(a + b).upper() for a, b in BL_RE.findall(text)})


def find_containers(text: str) -> list[dict]:
    """All container numbers in free text, with check-digit status."""
    found: dict[str, bool] = {}
    for m in CNTR_RE.finditer(text.upper()):
        number, ok = normalise_container(m.group(0))
        if number:
            found[number] = found.get(number, False) or ok
    return [{"container": c, "check_ok": ok} for c, ok in sorted(found.items())]


def find_all_ids(text: str) -> dict:
    return {"jobs": find_jobs(text), "bls": find_bls(text), "containers": find_containers(text)}
