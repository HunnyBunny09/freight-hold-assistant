"""Step 4: build ai_view.db, the ONLY database the AI tools may read.

shipments.db (full, local, staff only)  --privacy gateway-->  ai_view.db (masked)

* Free text (emails, tracker remarks, document text) is masked token by token.
* ID card documents are withheld completely: their text never enters ai_view.db.
* The party master, Telegram contacts and email addresses are not copied at all
  (data minimisation: the AI does not need them to explain a hold or a charge).
* Sole proprietorships named after a person are masked as [COMPANY_PERSON_xx];
  other company names stay readable (business data the answer needs).

Usage: python -m pipeline.build_ai_view [--db data/shipments.db] [--out data/ai_view.db]
                                        [--vault data/vault.db]
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.known_values import build_lists  # noqa: E402
from app.privacy import Masker, Vault  # noqa: E402

WITHHELD = "[DOCUMENT WITHHELD: identity card copy. Never shown to the AI.]"
COPY_AS_IS = ["containers", "charges", "customs", "permits", "job_facts", "document_links",
              "email_links", "ref_tariff", "ref_hs", "ref_terminals", "procedure_register", "case_index"]


def main() -> None:
    work = Path(os.getenv("WORK_DIR", "./data"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(work / "shipments.db"))
    ap.add_argument("--out", default=str(work / "ai_view.db"))
    ap.add_argument("--vault", default=str(work / "vault.db"))
    a = ap.parse_args()

    src = sqlite3.connect(a.db)
    q = lambda s: pd.read_sql(s, src)  # noqa: E731
    known, allow, regnos = build_lists(src)
    m = Masker(Vault(a.vault), known, allow, allow_numbers=regnos)
    t0 = time.time()
    out: dict[str, pd.DataFrame] = {}

    jobs = q("select j.*, p.NAME as customer from jobs j left join parties p on p.PARTYID = j.party_id")
    jobs["customer"] = jobs["customer"].map(m.mask)
    out["jobs"] = jobs.drop(columns=["customer_name_list"])

    tr = q("select * from tracker")
    for col in ("customer", "status", "remarks", "pic"):
        tr[col] = tr[col].map(lambda v: m.mask(v) if isinstance(v, str) else v)
    out["tracker"] = tr.drop(columns=["customer_contact"])          # contact name + phone: not needed

    em = q("select email_id, sent_at, sent_date, sender_type, from_name, subject, body_main, category from emails")
    em["sender"] = em["from_name"].map(m.mask)                        # becomes a token, e.g. [PERSON_12]
    em["subject"] = em["subject"].map(m.mask)
    em["body"] = em["body_main"].map(m.mask)                          # signature block already cut off
    out["emails"] = em.drop(columns=["from_name", "body_main"])
    print(f"emails masked: {time.time() - t0:.0f}s", flush=True)

    docs = q("select * from documents")
    docs["text"] = [WITHHELD if r.never_send_to_model else m.mask(r.text) for r in docs.itertuples()]
    out["documents"] = docs
    print(f"documents masked: {time.time() - t0:.0f}s", flush=True)

    for t in COPY_AS_IS:
        out[t] = q(f"select * from {t}")

    dst = sqlite3.connect(a.out)
    for name, df in out.items():
        df.to_sql(name, dst, if_exists="replace", index=False)
    dst.commit()
    print("ai_view tables:", {k: len(v) for k, v in out.items()})


if __name__ == "__main__":
    main()
