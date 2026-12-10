"""Step 3a: clean the legacy exports and the Excel tracker into SQLite (data/shipments.db).

Every table is keyed so job, B/L and container numbers link the sources together.
Personal data is loaded as-is into this LOCAL database; the privacy gateway masks it
before anything reaches a model or a search index.

Usage: python -m pipeline.load_exports [--data-dir ../Capstone2_student] [--work-dir ./data]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

import openpyxl
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ids import BL_RE, find_containers, normalise_container  # noqa: E402
from app.parsing import iso, parse_amount, parse_date, read_legacy_text  # noqa: E402

CARRIERS = {"MRDN": "Meridian Line", "ORCH": "Orchid Container Line",
            "PLCN": "Pelican Shipping", "TJMR": "Tanjung Marine"}


# ---------- legacy reports ----------
JOB_LINE = re.compile(r"^([IE][MX]\d{6})\s+([IE])\s+(.*?)\s*((?:MRDN|ORCH|PLCN|TJMR)\d{8})\s+(.*?)\s+"
                      r"(\d{2}\.\d{2}\.\d{4})\s+([A-Z]{3})\s*$")


def load_jobs(exp: Path) -> pd.DataFrame:
    rows = []
    for line in read_legacy_text(exp / "LEGACY_JOB_LIST.txt").splitlines():
        m = JOB_LINE.match(line)
        if m:  # page headers, rulers and subtotals simply don't match
            job, t, cust, bl, vessel, date, stat = m.groups()
            rows.append({"job_no": job, "direction": "IMPORT" if t == "I" else "EXPORT",
                         "customer_name_list": cust.strip(), "bl_no": bl, "carrier_code": bl[:4],
                         "carrier": CARRIERS.get(bl[:4]), "vessel": vessel.strip(),
                         "eta_etd": iso(parse_date(date)), "status_code": stat})
    return pd.DataFrame(rows)


def load_containers(exp: Path) -> pd.DataFrame:
    rows = []
    for line in read_legacy_text(exp / "LEGACY_CONTAINER_LIST.csv").splitlines():
        f = line.split(";")
        if len(f) < 9 or not re.match(r"[IE][MX]\d{6}$", f[0]):
            continue  # titles, header rows, page breaks
        number, ok = normalise_container(f[1])
        rows.append({"job_no": f[0], "container": number, "container_raw": f[1], "check_ok": ok,
                     "size": f[2], "type": f[3], "seal": f[4],
                     "discharged": iso(parse_date(f[5])), "gate_out": iso(parse_date(f[6])),
                     "gate_in": iso(parse_date(f[7])), "empty_return": iso(parse_date(f[8]))})
    return pd.DataFrame(rows)


def load_charges(exp: Path) -> pd.DataFrame:
    rows = []
    for line in read_legacy_text(exp / "LEGACY_CHARGES.csv").splitlines():
        f = line.split(";")
        if len(f) < 9 or not re.match(r"[IE][MX]\d{6}$", f[0]):
            continue  # header, TOTAL lines, blanks
        amount, rate = parse_amount(f[5]), parse_amount(f[6]) or 1.0
        rows.append({"job_no": f[0], "line": int(f[1]), "code": f[2], "description": f[3],
                     "currency": f[4], "amount": amount, "rate": rate,
                     "amount_myr": round(amount * rate, 2) if amount is not None else None,
                     "invoice": f[7], "posted": iso(parse_date(f[8]))})
    return pd.DataFrame(rows)


def load_se16(path: Path) -> pd.DataFrame:
    """SAP-style table download: title lines, then a tab-separated header and rows."""
    lines = read_legacy_text(path).splitlines()
    start = next(i for i, l in enumerate(lines) if "\t" in l)
    header = lines[start].split("\t")
    data = [l.split("\t") for l in lines[start + 1:] if l.strip()]
    return pd.DataFrame([dict(zip(header, r + [""] * (len(header) - len(r)))) for r in data])


# ---------- Excel tracker ----------
HEADER_MAP = {
    "job": "job_no", "job no.": "job_no", "job no": "job_no",
    "customer": "customer", "shipper": "customer", "consignee": "customer", "company": "customer",
    "bl": "bl_no", "booking/bl": "bl_no", "b/l no": "bl_no",
    "container": "containers", "cntr no": "containers", "cont #": "containers",
    "eta": "eta_etd", "etd": "eta_etd", "arrival": "eta_etd", "eta pkl": "eta_etd",
    "cut-off": "cutoff", "status": "status", "remarks": "remarks", "remark": "remarks",
    "notes": "remarks", "status / remarks": "status_remarks",
    "pic": "pic", "handler": "pic", "staff": "pic", "cust contact": "customer_contact",
}


def load_tracker(exp: Path) -> pd.DataFrame:
    wb = openpyxl.load_workbook(exp / "Ops_Tracker.xlsx", data_only=True)
    rows = []
    for ws in wb.worksheets:
        values = list(ws.iter_rows(values_only=True))
        hdr_i = next(i for i, r in enumerate(values)
                     if any(isinstance(c, str) and c.strip().lower().startswith("job") for c in r))
        cols = [HEADER_MAP.get(str(c).strip().lower()) if c else None for c in values[hdr_i]]
        for r_i, r in enumerate(values[hdr_i + 1:], start=hdr_i + 2):
            rec = {k: v for k, v in zip(cols, r) if k}
            job = str(rec.get("job_no") or "").strip().upper()
            if not re.match(r"[IE][MX]\d{6}$", job):
                continue
            eta = parse_date(rec.get("eta_etd"))
            status, remarks = rec.get("status"), rec.get("remarks")
            if "status_remarks" in rec:  # one sheet combines both in one column
                status = remarks = rec["status_remarks"]
            cutoff = parse_date(rec.get("cutoff"), default_year=eta.year if eta else 2026)
            rows.append({
                "sheet": ws.title, "excel_row": r_i, "job_no": job,
                "customer": (rec.get("customer") or "").strip() or None,
                "bl_no": (str(rec["bl_no"]).strip().upper() if rec.get("bl_no") else None),
                "containers": json.dumps([c["container"] for c in find_containers(str(rec.get("containers") or ""))]),
                "eta_etd": iso(eta), "cutoff": iso(cutoff),
                "status": (str(status).strip() if status else None),
                "remarks": (str(remarks).strip() if remarks else None),
                "pic": rec.get("pic"), "customer_contact": rec.get("customer_contact"),
            })
    return pd.DataFrame(rows)


# ---------- reference files ----------
def load_ref_tariff(exp: Path) -> pd.DataFrame:
    df = pd.read_csv(exp / "REF_carrier_free_time_and_tariff.csv", dtype=str).dropna(subset=["carrier"])
    return df


def link_parties(jobs: pd.DataFrame, parties: pd.DataFrame) -> pd.DataFrame:
    """The job list truncates customer names ('Cahaya Bestari Sdn Bh'): match by prefix."""
    names = {r.PARTYID: r.NAME for r in parties.itertuples()}

    def match(short: str):
        hits = [pid for pid, n in names.items() if n.lower().startswith(short.lower().strip())]
        return hits[0] if len(hits) == 1 else None
    jobs["party_id"] = jobs["customer_name_list"].map(match)
    return jobs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.getenv("DATA_DIR", "../Capstone2_student"))
    ap.add_argument("--work-dir", default=os.getenv("WORK_DIR", "./data"))
    ap.add_argument("--db", default=None, help="database path (default: <work-dir>/shipments.db)")
    a = ap.parse_args()
    exp = Path(a.data_dir) / "exports"
    comp = Path(a.data_dir) / "company_files"

    parties = load_se16(exp / "SE16_PTYMST.txt")
    tables = {
        "jobs": link_parties(load_jobs(exp), parties),
        "containers": load_containers(exp),
        "charges": load_charges(exp),
        "parties": parties,
        "customs": load_se16(exp / "SE16_CUSREF.txt"),
        "permits": load_se16(exp / "SE16_PRMMST.txt"),
        "tracker": load_tracker(exp),
        "ref_tariff": load_ref_tariff(exp),
        "ref_hs": pd.read_csv(exp / "REF_hs_codes_and_permits.csv", dtype=str),
        "ref_terminals": pd.read_csv(exp / "REF_terminals.csv", dtype=str),
        "procedure_register": pd.read_csv(comp / "procedures" / "PROCEDURE_REGISTER.csv", dtype=str),
        "case_index": pd.read_csv(comp / "closed_cases" / "CASE_INDEX.csv", dtype=str),
        "telegram_contacts": pd.read_csv(comp / "telegram_contacts.csv", dtype=str),
    }
    db = Path(a.db) if a.db else Path(a.work_dir) / "shipments.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as con:
        for name, df in tables.items():
            df.to_sql(name, con, if_exists="replace", index=False)
            print(f"{name:20} {len(df):5} rows")


if __name__ == "__main__":
    main()
