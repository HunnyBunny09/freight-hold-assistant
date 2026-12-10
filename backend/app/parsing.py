"""Helpers for the legacy exports' messy formats: dates, amounts, encodings."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def read_legacy_text(path: Path) -> str:
    """Legacy exports are cp1252 (Windows-1252), not UTF-8."""
    return path.read_bytes().decode("cp1252", errors="replace")


def parse_date(value, default_year: int = 2026) -> dt.date | None:
    """Parse every date style seen in the exports and tracker. Day comes first (Malaysian usage).

    20.11.2026 | 20.11.26 | 20/11/2026 | 2026-11-20 | 16-Aug | 23/06 | datetime objects
    """
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    s = str(value).strip()
    if not s:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[ T]\d{2}:\d{2}(?::\d{2})?)?", s)
    if m:
        return dt.date(int(m[1]), int(m[2]), int(m[3]))
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})", s)
    if m:
        y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        return dt.date(y, int(m[2]), int(m[1]))
    m = re.fullmatch(r"(\d{1,2})[./](\d{1,2})", s)          # 23/06 -> default year
    if m:
        return dt.date(default_year, int(m[2]), int(m[1]))
    m = re.fullmatch(r"(\d{1,2})[- ]([A-Za-z]{3})[A-Za-z]*(?:[- ](\d{2,4}))?", s)   # 16-Aug
    if m and m[2].upper() in MONTHS:
        y = int(m[3]) + (2000 if m[3] and len(m[3]) == 2 else 0) if m[3] else default_year
        return dt.date(y, MONTHS[m[2].upper()], int(m[1]))
    return None


def parse_amount(value) -> float | None:
    """'1.320,00' -> 1320.0 ; '830,00-' -> -830.0 (trailing minus) ; '4,1625' -> 4.1625"""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    negative = s.endswith("-") or s.startswith("-")
    s = s.strip("-").strip()
    if "," in s:                       # European style: dot = thousands, comma = decimal
        s = s.replace(".", "").replace(",", ".")
    try:
        number = float(s)
    except ValueError:
        return None
    return -number if negative else number


def iso(d: dt.date | None) -> str | None:
    return d.isoformat() if d else None
