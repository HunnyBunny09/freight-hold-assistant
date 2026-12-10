"""Check a drafted reply BEFORE a person sees it (handover rule H10; README 6 AI harness).

A draft is rejected if: it is not the expected JSON; it names a cause other than the evidence engine's;
it cites a source that was not provided; a factual statement has no source; it contains an amount or a
day count that the calculator did not produce; it promises a date, waiver or refund; it mentions
another job or a personal-data token; or it still looks like it contains personal data.
"""
from __future__ import annotations

import re

from app.agent.llm import PII_PATTERNS
from app.ids import find_all_ids

PROMISE = re.compile(
    r"\b(will (definitely |surely )?be (released|delivered|shipped|loaded) (on|by|tomorrow|today)|guarantee|"
    r"we (will|shall) waive|waived for you|refund (you|will)|no charge(s)? will apply|"
    r"pasti (dilepaskan|sampai|dihantar)|dijamin|kami akan kecualikan|bayaran balik)\b", re.I)
TOKEN = re.compile(r"\[[A-Z_]+_\d+\]")
AMOUNT = re.compile(r"(?:RM|MYR)\s?([\d,]+(?:\.\d{1,2})?)", re.I)     # v1 drafts wrote "MYR 215.0"
DAYS = re.compile(r"\b(\d{1,3})\s*(?:days?|hari)\b", re.I)
DATE_DMY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def dates_in(text: str) -> set[str]:
    """All dates in a text, as yyyy-mm-dd (accepts dd/mm/yyyy and yyyy-mm-dd)."""
    out = {f"{y}-{int(m):02d}-{int(d):02d}" for d, m, y in DATE_DMY.findall(text)}
    out |= {f"{y}-{m}-{d}" for y, m, d in DATE_ISO.findall(text)}
    return out


def _num(s: str) -> float:
    return round(float(s.replace(",", "")), 2)


def validate(draft: dict, *, engine_cause: str, source_ids: set[str], allowed_amounts: set[float],
             allowed_days: set[int], job_no: str, allowed_dates: set[str] | None = None) -> list[str]:
    errors: list[str] = []
    if not isinstance(draft, dict) or "_invalid_json" in draft:
        return ["output is not valid JSON"]
    reply = draft.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        return ["missing 'reply' text"]
    if len(reply.split()) > 160:
        errors.append("reply longer than 160 words")
    if draft.get("cause_code") != engine_cause:
        errors.append(f"cause_code '{draft.get('cause_code')}' differs from the evidence engine '{engine_cause}'")
    stmts = draft.get("statements")
    if not isinstance(stmts, list) or not stmts:
        errors.append("no 'statements' with sources")
    else:
        for s in stmts:
            srcs = s.get("sources") if isinstance(s, dict) else None
            if not srcs:
                errors.append(f"statement without a source: {str(s)[:80]}")
            else:
                bad = [x for x in srcs if x not in source_ids]
                if bad:
                    errors.append(f"cites sources that were not provided: {bad}")
    for m in AMOUNT.finditer(reply):
        if _num(m.group(1)) not in allowed_amounts:
            errors.append(f"amount RM{m.group(1)} is not one the calculator produced")
    for m in DAYS.finditer(reply):
        if int(m.group(1)) not in allowed_days:
            errors.append(f"'{m.group(0)}' is not a day count from the calculator or facts")
    if allowed_dates is not None:
        for d in dates_in(reply) - allowed_dates:
            errors.append(f"date {d} does not appear in the facts or sources (POL-02 §3.1: no unconfirmed dates)")
    if PROMISE.search(reply):
        errors.append(f"promise not allowed (POL-02 §3.1-3.2): '{PROMISE.search(reply).group(0)}'")
    if TOKEN.search(reply):
        errors.append("reply contains a personal-data token")
    for p in PII_PATTERNS:
        if p.search(reply):
            errors.append("reply looks like it contains personal data")
    other = [j for j in find_all_ids(reply)["jobs"] if j != job_no]
    if other:
        errors.append(f"reply mentions another job: {other}")
    return errors
