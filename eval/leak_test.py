"""Leak test: prove that no known personal data appears in anything the AI can see.

Ground truth = every personal value in the source data (party master, Telegram contacts,
tracker contacts and PICs, email senders/recipients) plus every value the privacy gateway
detected by pattern (IC, phone, email, bank account, vehicle).

Targets = every text column of ai_view.db, and (optionally) folders of prompt/LLM logs.

Phones and IC numbers are matched digit by digit with any separators, so '+60 12-555 7531'
is also found as '01N-NNNNNNN'. Names, emails and addresses are matched case-insensitively.
The report never prints a leaked value: only its kind and where it was found.

Usage: python eval/leak_test.py --source data/shipments.db --vault data/vault.db
                                --target data/ai_view.db [--logs logs/llm]
Exit code 1 if anything leaks.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

NUMERIC = {"PHONE", "NRIC", "BANK_ACCOUNT", "CHAT_ID"}


def ground_truth(source: str, vault: str) -> list[tuple[str, str]]:
    con = sqlite3.connect(source)
    q = lambda s: pd.read_sql(s, con)  # noqa: E731
    vals: list[tuple[str, str]] = []
    for p in q("select * from parties").itertuples():
        vals += [("PERSON", p.CONTACT), ("NRIC", p.NRIC), ("PHONE", p.PHONE), ("EMAIL", p.EMAIL),
                 ("ADDRESS", p.ADDR)]
        if isinstance(p.NRIC, str) and p.NRIC.strip():
            vals.append(("COMPANY_PERSON", p.NAME))
    for c in q("select * from telegram_contacts").itertuples():
        vals += [("PERSON", c.contact_name), ("PHONE", c.phone), ("CHAT_ID", c.chat_id)]
    for t in q("select pic, customer_contact from tracker").itertuples():
        vals.append(("PERSON", t.pic))
        if isinstance(t.customer_contact, str) and t.customer_contact.strip():
            vals.append(("PERSON", re.split(r"\s*\+", t.customer_contact)[0]))
    for e in q("select from_name, to_name, from_email, to_email from emails").itertuples():
        vals += [("PERSON", e.from_name), ("PERSON", e.to_name),
                 ("EMAIL", e.from_email), ("EMAIL", e.to_email)]
    v = sqlite3.connect(vault)
    vals += list(v.execute("select kind, value from vault where kind in "
                           "('NRIC','PHONE','EMAIL','BANK_ACCOUNT','VEHICLE','ADDRESS')"))
    clean = {(k, str(x).strip()) for k, x in vals if x is not None and len(str(x).strip()) >= 4
             and str(x).strip().lower() != "nan"}
    return sorted(clean)


def compile_value(kind: str, value: str) -> re.Pattern | None:
    if kind in NUMERIC:
        digits = re.sub(r"\D", "", value)
        if kind == "PHONE":
            digits = digits[-8:]            # catches +60 / 0 / no prefix variants
        if len(digits) < 6:
            return None
        return re.compile(r"(?<!\d)" + r"[\s-]?".join(digits) + r"(?!\d)")
    words = [re.escape(w) for w in value.split()]
    return re.compile(r"(?<!\w)" + r"\s+".join(words) + r"(?!\w)", re.IGNORECASE)


def text_cells(target: str):
    con = sqlite3.connect(target)
    for (table,) in con.execute("select name from sqlite_master where type='table'"):
        cols = [r[1] for r in con.execute(f"pragma table_info('{table}')") if r[2] in ("TEXT", "")]
        for col in cols:
            for rowid, val in con.execute(f"select rowid, \"{col}\" from \"{table}\""):
                if isinstance(val, str):
                    yield f"{table}.{col}#{rowid}", val


def log_cells(folder: str):
    for f in Path(folder).rglob("*"):
        if f.is_file() and f.suffix in {".json", ".jsonl", ".log", ".txt", ".md"}:
            yield str(f), f.read_text(encoding="utf-8", errors="replace")


RESIDUAL = {  # anything that still LOOKS like personal data, known or not
    "NRIC_like": re.compile(r"\b\d{6}-\d{2}-\d{4}\b"),
    "PHONE_like": re.compile(r"\+60[\s-]?\d{1,2}[\s-]?\d{3,4}[\s-]?\d{3,4}\b|\b01\d-?\s?\d{3,4}\s?\d{4}\b"),
    "PHONE_ocr_like": re.compile(r"\b[0O][0-9O]{1,2}\s?\d?-\d{3,4}\s?\d{4}\b"),
    "EMAIL_like": re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--vault", required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--logs", nargs="*", default=[])
    ap.add_argument("--report", default=None)
    a = ap.parse_args()

    truth = ground_truth(a.source, a.vault)
    patterns = [(k, p) for k, v in truth if (p := compile_value(k, v))]
    cells = list(text_cells(a.target))
    for folder in a.logs:
        cells += list(log_cells(folder))

    leaks, residual = Counter(), Counter()
    examples: list[dict] = []
    for where, text in cells:
        for kind, pat in patterns:
            if pat.search(text):
                leaks[kind] += 1
                if len(examples) < 25:
                    examples.append({"kind": kind, "where": where})
        for name, pat in RESIDUAL.items():
            if pat.search(text):
                residual[name] += 1
                if len(examples) < 25:
                    examples.append({"kind": name, "where": where})

    report = {"ground_truth_values": len(truth), "cells_scanned": len(cells),
              "known_value_leaks": dict(leaks), "residual_pattern_hits": dict(residual),
              "examples (no values shown)": examples,
              "result": "PASS" if not leaks and not residual else "FAIL"}
    print(json.dumps(report, indent=1))
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=1))
    sys.exit(0 if report["result"] == "PASS" else 1)


if __name__ == "__main__":
    main()
