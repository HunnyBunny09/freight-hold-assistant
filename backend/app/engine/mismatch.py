"""Document mismatch check: B/L vs invoice vs packing list vs customs declaration (SOP-IMP-07 v3).

Compared fields: our customer's name (consignee for imports, shipper for exports), gross weight,
number of packages, quantity and description of goods.
Not a mismatch (SOP-IMP-07 §2.2): weight within 1 %, punctuation/case differences in a company
name (Sdn. Bhd. vs Sdn Bhd). Values read from low-confidence OCR are reported as "possible".
"""
from __future__ import annotations

import re

COMPANY_RE = re.compile(r"((?:[A-Z][A-Za-z&'.\-]+\s){1,5}(?:Sdn\.?\s?Bhd\.?|Berhad|Enterprise|Co\.,?\s?Ltd\.?|Pvt\.?\s?Ltd|Pte\.?\s?Ltd|GmbH|AB|PT))")
TOKEN_RE = re.compile(r"\[COMPANY_PERSON_\d+\]")
WEIGHT_TOL = 0.01


def norm_company(s: str) -> str:
    s = s.lower().replace("berhad", "bhd")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return " ".join(s.split())


def num(s: str | None) -> float | None:
    if not s:
        return None
    s = s.replace(",", "")
    if s.count(".") > 1:                       # OCR '4.216.09' -> 4216.09
        head, tail = s.rsplit(".", 1)
        s = head.replace(".", "") + "." + tail
    try:
        return float(s)
    except ValueError:
        return None


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", (s or "").lower()) if w not in {"type", "the", "and", "for"}}


def extract(doc_type: str, text: str, customer: str) -> dict:
    """Fields we can read from one document. Missing fields are simply absent."""
    f: dict = {}
    cust_key = " ".join(norm_company(customer).split()[:2])
    names = [m.group(1).strip() for m in COMPANY_RE.finditer(text)]
    names += TOKEN_RE.findall(text)
    ours = [n for n in names if norm_company(n).startswith(cust_key) or n == customer]
    if ours:
        f["customer_names"] = sorted(set(ours))
    if doc_type == "BL":
        m = re.search(r"([\d,]+\.\d)\s*KGS", text, re.I)
        f["gross_kg"] = num(m.group(1)) if m else None
        m = re.search(r"(\d[\d,]*)\s+(CARTONS|PALLETS|PACKAGES|DRUMS|BAGS|CRATES|ROLLS|CASES)", text, re.I)
        f["packages"] = int(m.group(1).replace(",", "")) if m else None
        m = re.search(r"Description of goods:\s*([^\n]+)", text, re.I)
        f["description"] = m.group(1).strip() if m else None
    elif doc_type == "PL":
        m = re.search(r"Gross\s+([\d,.]+)\s*kg", text, re.I)
        f["gross_kg"] = num(m.group(1)) if m else None
        m = re.search(r"TOTAL:?\s*(\d[\d,]*)\s*cartons", text, re.I)
        f["packages"] = int(m.group(1).replace(",", "")) if m else None
    elif doc_type == "INV":
        rows = re.findall(r"(?m)(?:^|\s)(\d{1,3}(?:,\d{3})*|\d+)\s+\d+\.\d{3}\s+([\d,.]+)\s*$", text)
        m = re.search(r"TOTAL \((?:CIF|FOB|CFR|CPT)\):\s*USD\s*([\d,.]+)", text)
        total = num(m.group(1)) if m else None
        amounts = [num(a) for _, a in rows]
        # self-check: the line amounts must add up to the printed total, else OCR lost a line
        if rows and total and None not in amounts and abs(sum(amounts) - total) <= 1.0:
            f["quantity"] = sum(num(q) for q, _ in rows)
        elif rows:
            f["quantity_unreliable"] = True
        desc = re.findall(r"(?m)^\s*([A-Z][A-Za-z ()/,'-]+?)\s+-\s+type\s+[A-Z]", text)
        if desc:
            f["description"] = desc[0].strip()
    elif doc_type in ("K1", "K2"):
        m = re.search(r"(?m)^\s*\d{8}\s+(.+?)\s{2,}([\d,]+)\s*$", text) or re.search(r"(?m)^\s*\d{8}\s+(.+?)\s+([\d,]+)\s*$", text)
        if m:
            f["description"], f["quantity"] = m.group(1).strip(), num(m.group(2))
    return {k: v for k, v in f.items() if v not in (None, [], "")}


def compare(docs: list[dict], customer: str) -> dict:
    """docs: [{doc_id, doc_type, text, low_confidence}] for one job."""
    fields = [{"doc_id": d["doc_id"], "doc_type": d["doc_type"], "low": bool(d["low_confidence"]),
               **extract(d["doc_type"], d["text"], customer)} for d in docs
              if d["doc_type"] in ("BL", "INV", "PL", "K1", "K2")]
    found, ignored = [], []

    def add(field, a, b, detail):
        level = "possible (low OCR confidence)" if a["low"] or b["low"] else "mismatch"
        found.append({"field": field, "level": level, "detail": detail,
                      "a": f"{a['doc_type']} {a['doc_id']}", "b": f"{b['doc_type']} {b['doc_id']}"})

    # customer name: compared after removing punctuation/case (cosmetic differences ignored)
    target = norm_company(customer)
    for f in fields:
        for n in f.get("customer_names", []):
            if n.startswith("[COMPANY_PERSON"):
                continue
            if norm_company(n) != target:
                found.append({"field": "customer name", "level": "possible (low OCR confidence)" if f["low"] else "mismatch",
                              "detail": f"'{n}' on the {f['doc_type']} vs '{customer}' in the job and declaration",
                              "a": f"{f['doc_type']} {f['doc_id']}", "b": "job / declaration"})
            elif n != customer:
                ignored.append(f"'{n}' vs '{customer}': punctuation/case only, not a mismatch (SOP-IMP-07 §2.2)")
    # numbers
    pairs = [("gross_kg", "gross weight", ("BL", "PL")), ("packages", "packages", ("BL", "PL")),
             ("quantity", "quantity", ("INV", "K1")), ("quantity", "quantity", ("INV", "K2"))]
    for key, label, (ta, tb) in pairs:
        for a in [f for f in fields if f["doc_type"] == ta and key in f]:
            for b in [f for f in fields if f["doc_type"] == tb and key in f]:
                va, vb = a[key], b[key]
                if key == "gross_kg":
                    diff = abs(va - vb) / max(va, vb)
                    if diff > WEIGHT_TOL:
                        add(label, a, b, f"{va:,.1f} kg vs {vb:,.1f} kg ({diff:.1%} apart, over the 1 % tolerance)")
                    elif va != vb:
                        ignored.append(f"gross weight {va} vs {vb}: within 1 %, not a mismatch (SOP-IMP-07 §2.2)")
                elif va != vb:
                    add(label, a, b, f"{va:,.0f} vs {vb:,.0f}")
    # description: declaration vs invoice
    for a in [f for f in fields if f["doc_type"] == "INV" and "description" in f]:
        for b in [f for f in fields if f["doc_type"] in ("K1", "K2") and "description" in f]:
            wa, wb = words(a["description"]), words(b["description"])
            if wa and wb and len(wa & wb) / len(wa | wb) < 0.5:
                add("description", a, b, f"'{a['description']}' vs '{b['description']}'")
    # what could NOT be checked, and why (missing or unreadable documents are not "no mismatch")
    not_checked = []
    have = {f["doc_type"] for f in fields}
    decl = "K1" if "K1" in have else ("K2" if "K2" in have else None)
    for t, name in (("BL", "bill of lading"), ("INV", "commercial invoice"), ("PL", "packing list")):
        if t not in have:
            not_checked.append(f"{name} not found for this job")
    if not decl:
        not_checked.append("customs declaration not found for this job")
    if any(f.get("quantity_unreliable") for f in fields):
        not_checked.append("invoice quantity not reliable: OCR line amounts do not add up to the printed total")
    bl = [f for f in fields if f["doc_type"] == "BL"]
    if bl and not any(f.get("customer_names") for f in bl):
        not_checked.append("customer name not readable on the bill of lading")

    # de-duplicate (scan + text copies of the same document)
    seen, uniq = set(), []
    for m in found:
        k = (m["field"], m["detail"])
        if k not in seen:
            seen.add(k)
            uniq.append(m)
    return {"mismatches": uniq, "ignored_cosmetic": sorted(set(ignored)), "not_checked": not_checked,
            "documents_compared": [f"{f['doc_type']} {f['doc_id']}" for f in fields]}
