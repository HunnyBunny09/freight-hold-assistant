"""Build the deny-list (personal values we already know) and the allow-list (business names
the AI may see) from the local shipments database."""
from __future__ import annotations

import re
import sqlite3

import pandas as pd

from app.privacy import KnownValue


def build_lists(con: sqlite3.Connection) -> tuple[list[KnownValue], list[str], set[str]]:
    q = lambda s: pd.read_sql(s, con)  # noqa: E731
    known: list[KnownValue] = []
    allow: list[str] = []

    parties = q("select * from parties")
    for p in parties.itertuples():
        if isinstance(p.NRIC, str) and p.NRIC.strip():  # sole proprietor: the company name IS a person
            known.append(KnownValue("COMPANY_PERSON", p.NAME))
        else:
            allow.append(p.NAME)
        known += [KnownValue("PERSON", p.CONTACT), KnownValue("ADDRESS", p.ADDR),
                  KnownValue("PHONE", p.PHONE), KnownValue("EMAIL", p.EMAIL), KnownValue("NRIC", p.NRIC)]

    for t in q("select pic, customer_contact from tracker").itertuples():
        # empty cells may come back as None or NaN depending on the pandas version: only use real text
        if isinstance(t.pic, str) and t.pic.strip():
            known.append(KnownValue("PERSON", t.pic))
        if isinstance(t.customer_contact, str) and t.customer_contact.strip():
            name = re.split(r"\s*\+", t.customer_contact)[0]
            known.append(KnownValue("PERSON", name))

    for c in q("select contact_name, phone from telegram_contacts").itertuples():
        known += [KnownValue("PERSON", c.contact_name), KnownValue("PHONE", c.phone)]

    for e in q("select from_name, to_name, from_email, to_email from emails").itertuples():
        known += [KnownValue("PERSON", e.from_name), KnownValue("PERSON", e.to_name),
                  KnownValue("EMAIL", e.from_email), KnownValue("EMAIL", e.to_email)]

    # business names the AI may keep: companies (not sole proprietors), vessels, carriers, terminals
    allow += list(q("select distinct vessel from jobs").vessel)
    allow += list(q("select distinct carrier from ref_tariff").carrier)
    allow += list(q("select terminal from ref_terminals").terminal)
    allow += list(q("select description from ref_hs").description)
    # towns, cities and ports: place names, not people
    for addr in parties.ADDR:
        m = re.search(r"\d{5}\s([A-Z][A-Za-z ]+?)(?:,|$)", str(addr)) or re.search(r",\s([A-Z][a-z]+)$", str(addr))
        if m:
            allow.append(m.group(1).strip())
    allow += [re.sub(r"^OCEAN FREIGHT \d+' ", "", d).title() for d in
              q("select distinct description from charges where code='OFR'").description]
    allow += ["Ho Chi Minh", "Jebel Ali", "Pasir Gudang", "Shah Alam", "Pulau Indah", "Johor Bahru",
              "Bukit Mertajam", "Kuala Lumpur", "Laem Chabang", "Tanjung Pelepas", "Penang", "Puchong"]
    allow += ["Selat Bestari Logistics Sdn Bhd", "Selat Bestari", "Port Klang", "Westports",
              "Northport", "Customs", "SMK", "MITI", "MPOB", "MTIB", "SIRIM", "MCMC", "DVS"]
    known = [KnownValue(k.kind, str(k.value)) for k in known
             if isinstance(k.value, str) and k.value.strip() and k.value.strip().lower() != "nan"]
    # numbers that are business data and must never be masked: company registration numbers, HS codes
    regnos = {str(r) for r in parties.REGNO if str(r).strip()}
    regnos |= set(q("select hs_code from ref_hs").hs_code) | set(q("select HSCODE from customs").HSCODE)
    return known, allow, regnos
