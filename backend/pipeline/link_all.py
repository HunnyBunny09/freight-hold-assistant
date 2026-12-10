"""Step 3b: load emails and extracted documents, and link both to jobs.

Linking keys, strongest first:
  job number > B/L number > container number (check digit, OCR repair) > customs form no >
  permit no > invoice number (via party + goods + date) > vessel/voyage + customer name.
Some emails are events, not about one job: a vessel delay notice links to every job on that
voyage; a terminal congestion advisory links to jobs at that terminal around that date.

Every link records HOW it was made ('via') so evidence can be judged and explained.
Usage: python -m pipeline.link_all [--data-dir ...] [--work-dir ./data] [--db path]
"""
from __future__ import annotations

import argparse
import datetime as dt
import email
import email.utils
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ids import check_digit, find_all_ids  # noqa: E402
from app.parsing import iso, parse_date  # noqa: E402

INVOICE_RE = re.compile(r"\b([ES])[I1l|]-(\d{2})-(\d{4})\b")
FORM_RE = re.compile(r"\bK([12])/(\d{2})/P[KR]L/(\d{7})\b")
PERMIT_RE = re.compile(r"\bPRM(\d{6})\b")
VOYAGE_RE = re.compile(r"\b([A-Z]+ [A-Z]+) V\.\s?(\d{2}[NSEW])\b")
TERMINALS = {"NORTHPORT": "NPT", "WESTPORT": "WPT"}
STOP = set("the and of for with type a b c d in to or sdn bhd".split())


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", (text or "").lower()) if w not in STOP}


# ---------------- emails ----------------
def sender_type(domain: str, party_domains: set[str]) -> str:
    d = domain.lower()
    if "selatbestari" in d:
        return "internal"
    if any(c in d for c in ("pelican", "tanjung", "orchid", "meridian")):
        return "carrier"
    if "terminalops" in d:
        return "terminal"
    if "depot" in d:
        return "depot"
    if "srirakyat" in d or "haul" in d or "transport" in d:
        return "haulier"
    if d in party_domains:
        return "customer_or_party"
    return "other"


def load_emails(folder: Path, party_domains: set[str]) -> pd.DataFrame:
    rows = []
    for f in sorted(folder.glob("*.eml")):
        msg = email.message_from_bytes(f.read_bytes())
        body = msg.get_payload(decode=True).decode(msg.get_content_charset() or "utf-8", "replace")
        frm_name, frm = email.utils.parseaddr(msg.get("From", ""))
        to_name, to = email.utils.parseaddr(msg.get("To", ""))
        when = email.utils.parsedate_to_datetime(msg["Date"])
        main = re.split(r"\n\s*(Best regards|Regards|Thanks|Terima kasih)\b", body, 1)[0]
        rows.append({"email_id": f.stem, "file": f.name, "message_id": msg.get("Message-ID"),
                     "sent_at": when.isoformat(), "sent_date": when.date().isoformat(),
                     "from_name": frm_name, "from_email": frm, "to_name": to_name, "to_email": to,
                     "sender_type": sender_type(frm.split("@")[-1], party_domains),
                     "subject": msg.get("Subject", ""), "body": body, "body_main": main.strip()})
    return pd.DataFrame(rows)


# ---------------- documents ----------------
def load_documents(extracted: Path) -> pd.DataFrame:
    rows = []
    for jf in sorted((extracted / "documents").glob("*.json")):
        r = json.loads(jf.read_text(encoding="utf-8"))
        pages = {p["page"]: p for p in r["pages"]}
        for d in r["documents"]:
            ps = [pages[n] for n in d["pages"]]
            text = "\n".join(p["text"] for p in ps)
            confs = [p["ocr_confidence"] for p in ps if p["ocr_confidence"] is not None]
            inv = sorted({f"{a}I-{b}-{c}" for a, b, c in INVOICE_RE.findall(text.upper())})
            rows.append({
                "doc_id": f"{r['file']}#{d['doc_index']}", "file": r["file"],
                "doc_type": d["doc_type"], "pages": json.dumps(d["pages"]),
                "first_page": d["pages"][0], "is_scan": r["file"].startswith("scan_"),
                "min_ocr_conf": min(confs) if confs else None,
                "low_confidence": bool(confs and min(confs) < 70),
                "never_send_to_model": d["never_send_to_model"],
                "ids": json.dumps(d["ids"]), "invoice_nos": json.dumps(inv),
                "form_nos": json.dumps(sorted({f"K{a}/{b}/PKL/{c}" for a, b, c in FORM_RE.findall(text)})),
                "permit_nos": json.dumps(sorted({"PRM" + x for x in PERMIT_RE.findall(text)})),
                "voyages": json.dumps(sorted({f"{v} V.{n}" for v, n in VOYAGE_RE.findall(text.upper())})),
                "text": text,
            })
    return pd.DataFrame(rows)


class Index:
    """Lookups from any identifier to job numbers."""

    def __init__(self, con: sqlite3.Connection):
        q = lambda s: pd.read_sql(s, con)  # noqa: E731
        self.jobs = q("select * from jobs").set_index("job_no")
        self.bl = dict(zip(self.jobs["bl_no"], self.jobs.index))
        self.cntr = dict(q("select container, job_no from containers").values)
        self.form = dict(q("select FORMNO, JOBNO from customs").values)
        self.permit = dict(q("select PRMNO, JOBNO from permits").values)
        self.parties = q("select * from parties")
        self.customs = q("select JOBNO, HSCODE from customs").set_index("JOBNO")["HSCODE"].to_dict()
        hs = q("select hs_code, description from ref_hs")
        self.hs_desc = dict(hs.values)

    def repair_container(self, number: str) -> str | None:
        """Container failing its check digit: accept a known container differing in one character."""
        cands = [c for c in self.cntr if len(c) == len(number)
                 and sum(a != b for a, b in zip(c, number)) == 1]
        return cands[0] if len(cands) == 1 else None

    def jobs_from_ids(self, ids: dict, forms=(), permits=()) -> list[tuple[str, str]]:
        hits = []
        hits += [(j, "job_no") for j in ids.get("jobs", []) if j in self.jobs.index]
        hits += [(self.bl[b], "bl_no") for b in ids.get("bls", []) if b in self.bl]
        for c in ids.get("containers", []):
            num = c["container"]
            if num in self.cntr:
                hits.append((self.cntr[num], "container"))
            elif not c["check_ok"] and (fixed := self.repair_container(num)):
                hits.append((self.cntr[fixed], "container_repaired"))
        hits += [(self.form[f], "customs_form") for f in forms if f in self.form]
        hits += [(self.permit[p], "permit_no") for p in permits if p in self.permit]
        return hits


def link_documents(docs: pd.DataFrame, ix: Index) -> pd.DataFrame:
    links = []
    for d in docs.itertuples():
        hits = ix.jobs_from_ids(json.loads(d.ids), json.loads(d.form_nos), json.loads(d.permit_nos))
        for job, via in {(j, v) for j, v in hits}:
            links.append({"doc_id": d.doc_id, "job_no": job, "via": via, "score": 1.0})
    links = pd.DataFrame(links, columns=["doc_id", "job_no", "via", "score"])

    # Invoices and packing lists only carry an invoice number. Link them through the
    # documents that share it (bundles), else by party + goods + date.
    linked = set(links["doc_id"])
    by_inv = defaultdict(list)
    for d in docs.itertuples():
        for inv in json.loads(d.invoice_nos):
            by_inv[inv].append(d)
    extra = []
    for inv, group in by_inv.items():
        if all(g.doc_id in linked for g in group):
            continue
        sibling_jobs = {r.job_no for r in links.itertuples() if r.doc_id in {g.doc_id for g in group}}
        if len(sibling_jobs) == 1:
            job, via, score = sibling_jobs.pop(), "invoice_no_shared", 0.95
        else:
            job, via, score = match_invoice(group, ix)
        if job:
            extra += [{"doc_id": g.doc_id, "job_no": job, "via": via, "score": score}
                      for g in group if g.doc_id not in linked]
    return pd.concat([links, pd.DataFrame(extra)], ignore_index=True)


def match_invoice(group, ix: Index):
    """Score each job of the party named on the invoice by goods similarity and date."""
    text = "\n".join(g.text for g in group)
    upper = text.upper()
    inv_date = None
    m = re.search(r"(\d{2}/\d{2}/\d{4})", text)
    if m:
        inv_date = parse_date(m.group(1))
    parties = [p for p in ix.parties.itertuples() if p.PTYPE == "LOCAL" and p.NAME.upper() in upper]
    if not parties:
        return None, None, 0
    goods = words(text)
    best = []
    for job, j in ix.jobs.iterrows():
        if j["party_id"] not in {p.PARTYID for p in parties}:
            continue
        desc = ix.hs_desc.get(ix.customs.get(job, ""), "")
        sim = len(goods & words(desc)) / max(1, len(words(desc)))
        eta = parse_date(j["eta_etd"])
        gap = (eta - inv_date).days if (eta and inv_date) else None
        date_ok = gap is not None and -5 <= gap <= 60
        score = sim + (0.5 if date_ok else 0) - (abs(gap) / 365 if gap is not None else 0.2)
        best.append((score, job, sim, date_ok))
    best.sort(reverse=True)
    if not best or best[0][2] == 0:
        return None, None, 0
    if len(best) > 1 and best[0][0] - best[1][0] < 0.15:
        return None, None, 0          # ambiguous: leave unlinked rather than guess
    return best[0][1], "invoice_party_goods_date", round(min(0.9, best[0][0]), 2)


def job_terminal_and_voyage(docs: pd.DataFrame, dlinks: pd.DataFrame) -> pd.DataFrame:
    """Terminal from customs/D-O text, voyage from B/L text, per job."""
    t = docs.set_index("doc_id")
    out = defaultdict(lambda: {"terminal": None, "voyage": None})
    for l in dlinks.itertuples():
        d = t.loc[l.doc_id]
        up = d["text"].upper()
        for name, code in TERMINALS.items():
            if name in up and d["doc_type"] in ("K1", "K2", "DO"):
                out[l.job_no]["terminal"] = code
        v = json.loads(d["voyages"])
        if v and d["doc_type"] == "BL":
            out[l.job_no]["voyage"] = v[0]
    return pd.DataFrame([{"job_no": k, **v} for k, v in out.items()])


def link_emails(emails: pd.DataFrame, ix: Index, facts: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    links, cats = [], []
    voyage_jobs = defaultdict(list)
    for r in facts.itertuples():
        if r.voyage:
            voyage_jobs[r.voyage].append(r.job_no)
    vessels = {v.upper() for v in ix.jobs["vessel"]}
    term_of = dict(zip(facts["job_no"], facts["terminal"]))
    for e in emails.itertuples():
        text = f"{e.subject}\n{e.body_main}"
        hits = ix.jobs_from_ids(find_all_ids(text))
        cat = "shipment" if hits else None
        subj = e.subject.upper()
        if not hits and "VESSEL DELAY" in subj:
            cat = "vessel_event"
            for v in VOYAGE_RE.findall(text.upper()):
                voy = f"{v[0]} V.{v[1]}"
                hits += [(j, "vessel_event") for j in voyage_jobs.get(voy, [])]
        elif not hits and "CONGESTION" in subj:
            cat = "terminal_event"
            term = next((c for n, c in TERMINALS.items() if n in e.body.upper()), None)
            sent = dt.date.fromisoformat(e.sent_date)
            for job, j in ix.jobs.iterrows():
                eta = parse_date(j["eta_etd"])
                if term and term_of.get(job) == term and eta and -3 <= (eta - sent).days <= 7:
                    hits.append((job, "terminal_event"))
        elif not hits:
            # "PELICAN BAY V.26S / Delta Rimba Sdn Bhd": vessel (+voyage) + customer name
            up = text.upper()
            vs = [v for v in vessels if v in up]
            ps = {p.PARTYID for p in ix.parties.itertuples() if p.NAME.upper() in up}
            if vs and ps:
                cand = [j for j, r in ix.jobs.iterrows() if r["vessel"].upper() in vs and r["party_id"] in ps]
                voy = [f"{v} V.{n}" for v, n in VOYAGE_RE.findall(up)]
                narrowed = [j for j in cand if any(j in voyage_jobs.get(x, []) for x in voy)] or cand
                if len(narrowed) == 1:
                    hits.append((narrowed[0], "vessel_customer"))
                    cat = "shipment"
        ids_seen = find_all_ids(text)
        if not cat and (ids_seen["jobs"] or ids_seen["bls"]):
            cat = "unknown_reference"   # mentions a job/B/L that is not in our job list
        if not cat and "MAINTENANCE" in subj:
            cat = "other"
        if not cat:
            cat = "shipment_unlinked" if re.search(
                r"CONTAINER|B/L|DEMURRAGE|D&D|SHIPMENT|CUSTOMS|PERMIT|VESSEL|K1|K2", subj) else "other"
        cats.append(cat)
        for job, via in {(j, v) for j, v in hits}:
            links.append({"email_id": e.email_id, "job_no": job, "via": via})
    emails = emails.assign(category=cats)
    return emails, pd.DataFrame(links, columns=["email_id", "job_no", "via"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.getenv("DATA_DIR", "../Capstone2_student"))
    ap.add_argument("--work-dir", default=os.getenv("WORK_DIR", "./data"))
    ap.add_argument("--db", default=None)
    a = ap.parse_args()
    db = Path(a.db) if a.db else Path(a.work_dir) / "shipments.db"
    con = sqlite3.connect(db)
    ix = Index(con)
    party_domains = {e.split("@")[-1].lower() for e in ix.parties["EMAIL"] if "@" in str(e)}

    docs = load_documents(Path(a.work_dir) / "extracted")
    dlinks = link_documents(docs, ix)
    facts = job_terminal_and_voyage(docs, dlinks)
    emails, elinks = link_emails(load_emails(Path(a.data_dir) / "exports" / "emails", party_domains), ix, facts)

    for name, df in {"documents": docs, "document_links": dlinks, "job_facts": facts,
                     "emails": emails, "email_links": elinks}.items():
        df.to_sql(name, con, if_exists="replace", index=False)
    con.commit()

    # ---- coverage report ----
    shipment_docs = docs[docs.doc_type != "ID_CARD"]
    linked_docs = set(dlinks.doc_id)
    report = {
        "documents": len(shipment_docs),
        "documents_linked": int(shipment_docs.doc_id.isin(linked_docs).sum()),
        "document_links_by_method": Counter(dlinks.drop_duplicates("doc_id").via),
        "documents_linked_to_several_jobs": int((dlinks.groupby("doc_id").job_no.nunique() > 1).sum()),
        "emails": len(emails),
        "emails_by_category": Counter(emails.category),
        "email_links_by_method": Counter(elinks.via),
        "jobs_with_terminal": int(facts.terminal.notna().sum()),
        "jobs_with_voyage": int(facts.voyage.notna().sum()),
        "jobs_with_no_email": sorted(set(ix.jobs.index) - set(elinks.job_no)),
        "jobs_with_no_document": sorted(set(ix.jobs.index) - set(dlinks.job_no)),
    }
    (Path(a.work_dir) / "link_report.json").write_text(json.dumps(report, indent=1, default=dict))
    print(json.dumps(report, indent=1, default=dict))


if __name__ == "__main__":
    main()
