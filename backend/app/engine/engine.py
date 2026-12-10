"""Evidence engine: why is this shipment held, delayed or charged?

Input : a job number. Reads ONLY ai_view.db (masked data).
Output: most likely cause, secondary causes, responsible party, timeline, evidence with sources,
        D&D days/amount split by cause and party, conflicts found, and the draft/manual decision.
Plain code, no model: the same evidence always gives the same answer and every claim has a source.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.ids import find_all_ids
from app.engine import dd as ddcalc
from app.engine.mismatch import compare as compare_documents
from app.engine.signals import (DATE_RE, REVISED_ETA_RE, SAILING_RE, SHORT_DATE_RE, UP_TO_DAYS_RE,
                                match_email, match_support, match_tracker)

ENGINE_VERSION = "evidence-engine 0.2"

# cause -> (responsible party, procedure reference) from docs/cause_taxonomy.md
PARTY = {
    "CUSTOMS_HS_QUERY": ("CONSIGNEE", "SOP-IMP-01 v3 §5.1"),
    "CUSTOMS_VALUATION_QUERY": ("CONSIGNEE", "SOP-IMP-02 v3 §5.1"),
    "CUSTOMS_EXAM": ("CONSIGNEE (waiver may be requested from the carrier)", "SOP-IMP-03 v3 §5.2"),
    "PERMIT_PENDING": ("CONSIGNEE", "SOP-IMP-04 v3 §5.1"),
    "DUTY_UNPAID": ("CONSIGNEE", "SOP-IMP-05 v3 §5.1"),
    "DO_NOT_RELEASED": ("CONSIGNEE (recoverable from shipper if freight unpaid)", "SOP-IMP-06 v3 §5.1; POL-01 v2 §3"),
    "DOC_MISMATCH": ("SHIPPER (billed to consignee, recoverable)", "SOP-IMP-07 v3 §5.1; POL-01 v2 §3"),
    "VESSEL_DELAY": ("CARRIER (no D&D: free time starts at discharge)", "SOP-IMP-08 v3 §3.3, §6.1"),
    "PORT_CONGESTION": ("CARRIER/TERMINAL (claimable)", "SOP-IMP-08 v3 §6.2; POL-01 v2 §3"),
    "CONSIGNEE_NOT_READY": ("CONSIGNEE", "SOP-IMP-09 v3 §6.1"),
    "HAULIER_SHORTAGE": ("COMPANY (company-booked haulier; supervisor approval)", "SOP-IMP-09 v3 §6.2; POL-01 v2 §3"),
    "MISSED_CUTOFF_DOCS": ("EXPORTER", "SOP-EXP-01 v3 §6.1"),
    "VGM_MISSING": ("EXPORTER", "SOP-EXP-01 v3 §6.1"),
    "K2_QUERY": ("EXPORTER", "SOP-EXP-02 v3 §6.1"),
    "EXPORT_PERMIT_PENDING": ("EXPORTER", "SOP-EXP-02 v3 §6.1"),
    "ROLLED_BY_CARRIER": ("CARRIER (claimable)", "SOP-EXP-03 v3 §6.1; POL-01 v2 §3"),
    "EMPTY_SHORTAGE": ("CARRIER (claimable)", "SOP-EXP-03 v3 §6.1; POL-01 v2 §3"),
}
HINTS = {"D/O status": "DO_NOT_RELEASED", "Customs request": "a customs query (type unknown)",
         "permit status": "PERMIT_PENDING"}
CUSTOMS_TYPE = {"CUSTOMS_HS_QUERY", "CUSTOMS_VALUATION_QUERY", "CUSTOMS_EXAM", "PERMIT_PENDING",
                "DUTY_UNPAID", "DOC_MISMATCH"}
AFTER_RELEASE = {"PORT_CONGESTION", "HAULIER_SHORTAGE"}        # bite between release and gate-out
EXPORT_GATEIN = {"VGM_MISSING", "MISSED_CUTOFF_DOCS"}
CARRIER_SIDE_EXPORT = {"ROLLED_BY_CARRIER", "EMPTY_SHORTAGE"}
D = lambda x: dt.date.fromisoformat(x) if x else None  # noqa: E731


@dataclass
class Evidence:
    kind: str           # email | field | tracker | document
    ref: str            # email_id, table.field, tracker sheet/row, doc_id
    date: str | None
    summary: str        # masked text
    supports: list[str] = field(default_factory=list)
    strength: str = "strong"


@dataclass
class Result:
    job_no: str
    direction: str
    status_code: str
    primary_cause: str
    secondary_causes: list[str]
    responsible_party: str
    procedure_refs: list[str]
    evidence: list[Evidence]
    timeline: list[dict]
    dd: dict
    conflicts: list[str]
    decision: str               # draft | manual
    decision_reasons: list[str]
    document_check: dict = field(default_factory=dict)
    engine_version: str = ENGINE_VERSION

    def to_dict(self) -> dict:
        return json.loads(json.dumps(asdict(self), default=str))


class Engine:
    def __init__(self, ai_view_path: str | Path, today: dt.date = dt.date(2026, 11, 20)):
        self._path, self._tl = str(ai_view_path), threading.local()
        self.today = today
        self.tariffs = ddcalc.load_tariffs([dict(r) for r in self.con.execute("select * from ref_tariff")])
        self.cntr_job = {r["container"]: r["job_no"] for r in self.con.execute("select container, job_no from containers")}
        self.bl_job = {r["bl_no"]: r["job_no"] for r in self.con.execute("select bl_no, job_no from jobs")}

    @property
    def con(self):
        """One read-only connection per thread: several agent workers share this Engine, and SQLite
        connections may not be used from another thread (found by the load test, see eval/error_log.md)."""
        c = getattr(self._tl, "con", None)
        if c is None:
            c = sqlite3.connect(f"file:{self._path}?mode=ro", uri=True)    # read-only, masked only
            c.row_factory = sqlite3.Row
            self._tl.con = c
        return c

    def q(self, sql: str, *p) -> list[dict]:
        return [dict(r) for r in self.con.execute(sql, p)]

    # ------------------------------------------------------------------ evidence
    def _owner_jobs(self, text: str) -> set[str]:
        ids = find_all_ids(text)
        owners = {self.cntr_job[c["container"]] for c in ids["containers"] if c["container"] in self.cntr_job}
        owners |= {self.bl_job[b] for b in ids["bls"] if b in self.bl_job}
        return owners

    def _emails(self, job: str, vessel: str, conflicts: list[str]) -> list[dict]:
        rows = self.q("""select distinct e.* from email_links l join emails e using(email_id)
                         where l.job_no = ? order by e.sent_at""", job)
        vessels = {r["vessel"] for r in self.q("select distinct vessel from jobs")}
        kept = []
        for e in rows:
            owners = self._owner_jobs(e["body"])          # containers/B-L in the body
            if owners and job not in owners:              # A15: body identifiers beat the subject
                conflicts.append(f"Email {e['email_id']} ({e['sent_date']}, '{e['subject']}') is titled for "
                                 f"this job but its containers/B/L belong to {', '.join(sorted(owners))}: ignored.")
                continue
            named = {v for v in vessels if v in e["body"].upper()}
            if not owners and named and vessel not in named:   # names only another vessel
                conflicts.append(f"Email {e['email_id']} ({e['sent_date']}, '{e['subject']}') mentions vessel "
                                 f"{', '.join(sorted(named))}, not this job's vessel {vessel}: ignored.")
                continue
            kept.append(e)
        return kept

    # ------------------------------------------------------------------ analysis
    def analyse(self, job: str) -> Result | None:
        jr = self.q("select * from jobs where job_no = ?", job)
        if not jr:
            return None
        j = jr[0]
        direction = j["direction"]
        conflicts: list[str] = []
        evidence: list[Evidence] = []
        timeline: list[dict] = []
        containers = self.q("select * from containers where job_no = ?", job)
        customs = (self.q("select * from customs where JOBNO = ?", job) or [{}])[0]
        permits = self.q("select * from permits where JOBNO = ?", job)
        tracker = self.q("select * from tracker where job_no = ?", job)
        charges = self.q("select * from charges where job_no = ?", job)
        emails = self._emails(job, j["vessel"], conflicts)

        c0 = containers[0] if containers else {}
        clock_start = D(c0.get("discharged")) if direction == "IMPORT" else D(c0.get("gate_out"))
        gate_out, gate_in = D(c0.get("gate_out")), D(c0.get("gate_in"))
        customs_ok = D(customs.get("APPRDT"))
        signals: dict[str, list[dict]] = {}

        def add_signal(cause: str, date: dt.date | None, ev: Evidence):
            signals.setdefault(cause, []).append({"date": date, "ev": ev})

        release_date = None
        sailing = None
        hints: list[str] = []
        warned_docs = missed_vessel = None
        for e in emails:
            d = D(e["sent_date"])
            causes = match_email(e["subject"], e["body"], direction)
            support = match_support(e["subject"], e["body"])
            short = " ".join(e["body"].split())[:220]
            # Customer emails are context (they ask "why?"), EXCEPT when the customer states its own
            # delay ("our warehouse is full"): that is first-hand evidence of CONSIGNEE_NOT_READY.
            from_customer = e["sender_type"] == "customer_or_party"
            if from_customer:
                causes = [c for c in causes if c == "CONSIGNEE_NOT_READY"]
            strength = "strong" if (not from_customer or causes) else "context"
            ev = Evidence("email", e["email_id"], e["sent_date"], f"{e['subject']}: {short}",
                          causes + support, strength)
            hint = HINTS.get(next((k for k in HINTS if k in e["subject"]), ""), None)
            if hint and not causes and re.fullmatch(r"(Pls see attached\.?|.*see attached.*)", short, re.I):
                ev.supports, ev.strength = [hint], "hint"
                ev.summary += " [content is in an attachment that is not available]"
                hints.append(f"Email {e['email_id']} ('{e['subject']}') suggests {hint}, but its content is an attachment we do not have.")
            if "RELEASED" in support and release_date is None:
                release_date = d
                timeline.append({"date": e["sent_date"], "event": "Customs release and D/O issued", "source": e["email_id"]})
            m = SAILING_RE.search(e["body"])
            if m:
                txt = m.group(1)
                sailing = D("-".join(reversed(txt.split("/")))) if len(txt) > 5 else dt.date(d.year, int(txt[3:5]), int(txt[:2]))
            if "MISSED_VESSEL" in support:
                timeline.append({"date": e["sent_date"], "event": "Carrier: container missed the vessel cut-off; next sailing "
                                 + (sailing.isoformat() if sailing else "not stated"), "source": e["email_id"]})
            if "MISSED_VESSEL" in support:
                missed_vessel = (d, ev)
            if "CUTOFF_WARNING_DOCS" in support:
                warned_docs = (d, ev)
                timeline.append({"date": e["sent_date"], "event": "Exporter warned: documents still missing before cut-off", "source": e["email_id"]})
            for c in causes:
                if c == "PORT_CONGESTION" and direction == "IMPORT":
                    m2 = UP_TO_DAYS_RE.search(e["body"])
                    ev.summary += f" [terminal advisory, up to {m2.group(1)} days]" if m2 else ""
                if c == "VESSEL_DELAY":
                    m3 = REVISED_ETA_RE.search(e["body"])
                    if m3:
                        timeline.append({"date": e["sent_date"], "event": f"Vessel delay: ETA {m3.group(2)} -> {m3.group(1)}", "source": e["email_id"]})
                add_signal(c, d, ev)
                timeline.append({"date": e["sent_date"], "event": f"{c.replace('_', ' ').title()} reported", "source": e["email_id"]})
            if causes or support:
                evidence.append(ev)

        # exporter warned that documents were missing, then the box missed the vessel: late documents
        if direction == "EXPORT" and warned_docs and missed_vessel and missed_vessel[0] >= warned_docs[0] \
                and "MISSED_CUTOFF_DOCS" not in signals:
            add_signal("MISSED_CUTOFF_DOCS", warned_docs[0], warned_docs[1])

        # ---- table fields (strong)
        for p in permits:
            appl, appr = D(p["APPLDT"]), D(p["APPRDT"])
            pending = p["STATUS"] == "PND" or (appr and clock_start and appr > clock_start)
            cause = "PERMIT_PENDING" if direction == "IMPORT" else "EXPORT_PERMIT_PENDING"
            ev = Evidence("field", "permits.STATUS/APPRDT", p["APPRDT"] or None,
                          f"{p['PRMTYPE']}: status {p['STATUS']}, applied {p['APPLDT'] or '-'}, approved {p['APPRDT'] or 'not yet'}",
                          [cause] if pending else [])
            evidence.append(ev)
            if appr:
                timeline.append({"date": p["APPRDT"], "event": f"Permit approved ({p['PRMTYPE']})", "source": "permits.APPRDT"})
            if pending:
                add_signal(cause, clock_start or appl, ev)
        if customs:
            evidence.append(Evidence("field", "customs.CUSSTATUS/APPRDT", customs.get("APPRDT") or None,
                                     f"{customs.get('FORMTYPE')} {customs.get('CUSSTATUS')}, submitted {customs.get('SUBMITDT') or '-'}, "
                                     f"approved {customs.get('APPRDT') or 'not yet'}", []))
            if customs_ok:
                timeline.append({"date": customs["APPRDT"], "event": f"{customs.get('FORMTYPE')} approved by Customs", "source": "customs.APPRDT"})
        for c in containers:
            for col, label in (("discharged", "Discharged at Port Klang"), ("gate_out", "Gate out" if direction == "IMPORT" else "Empty picked up"),
                               ("gate_in", "Full container gated in"), ("empty_return", "Empty returned")):
                if c.get(col):
                    timeline.append({"date": c[col], "event": f"{label} ({c['container']})", "source": f"containers.{col}"})

        # ---- tracker (weak claims)
        for t in tracker:
            remark = " ".join(x for x in (t.get("status"), t.get("remarks")) if x)
            claims = match_tracker(remark, direction)
            evidence.append(Evidence("tracker", f"tracker[{t['sheet']}] row {t['excel_row']}", None,
                                     f"remark: '{remark}'", claims, "weak"))
            for c in claims:
                signals.setdefault(c, [])          # remember the claim even without strong support
                if not [s for s in signals[c] if s["ev"].strength == "strong"]:
                    signals[c].append({"date": None, "ev": evidence[-1]})

        strong = {c: s for c, s in signals.items() if any(x["ev"].strength == "strong" for x in s)}
        conflicts += hints
        weak_only = sorted(set(signals) - set(strong))
        for c in weak_only:
            note = self._contradiction(c, customs_ok, gate_out, clock_start)
            conflicts.append(f"Tracker claims {c} but no email or table field supports it{note}: treated as unconfirmed (A16).")

        # ---- holds (A13)
        holds = []
        for c, sigs in strong.items():
            start = min((s["date"] for s in sigs if s["date"]), default=clock_start)
            if c in CUSTOMS_TYPE:
                end = release_date or customs_ok if direction == "IMPORT" else customs_ok
                if c == "DOC_MISMATCH" and release_date:
                    end = release_date
            elif c == "DO_NOT_RELEASED":
                end = release_date
            elif c in AFTER_RELEASE:
                start = max(start, release_date) if release_date else None
                end = gate_out
            elif c == "CONSIGNEE_NOT_READY":
                end = gate_out
            elif c in ("K2_QUERY", "EXPORT_PERMIT_PENDING"):
                end = customs_ok
            elif c in EXPORT_GATEIN:
                end = gate_in
            else:                                   # vessel delay, rolled, empty shortage: no detention hold
                start = None
                end = None
            if start and (end is None or end >= start):
                holds.append({"cause": c, "party": PARTY[c][0], "start": start, "end": end})

        # ---- D&D
        tariff = self.tariffs.get(j["carrier_code"])
        dd = self._dd(direction, containers, charges, tariff, holds, sailing, strong, weak_only)

        # ---- primary cause
        days_by_cause: dict[str, int] = {}
        for c in dd["containers"]:
            for s in c["split"]:
                if s["cause"] in PARTY:
                    days_by_cause[s["cause"]] = days_by_cause.get(s["cause"], 0) + s["days"]
        for s in dd["storage"]:
            if s["cause"] in PARTY:
                days_by_cause[s["cause"]] = days_by_cause.get(s["cause"], 0) + s["days"]
        first_seen = {c: min((s["date"] for s in sigs if s["date"]), default=dt.date.max) for c, sigs in strong.items()}
        order = sorted(strong, key=lambda c: (-days_by_cause.get(c, 0), c == "VESSEL_DELAY", c == "PORT_CONGESTION" and len(strong) > 1,
                                              first_seen[c]))
        active = j["status_code"] in ("HLD", "OPN", "BKD")
        if active and not days_by_cause:          # current job: the hold that is still open matters most
            open_holds = [h for h in holds if h["end"] is None]
            if open_holds:
                lead = sorted(open_holds, key=lambda h: h["start"], reverse=True)[0]["cause"]
                order = [lead] + [c for c in order if c != lead]
        # a cause whose hold never started (e.g. congestion before the box is released) is context only
        held = {h["cause"] for h in holds}
        no_hold_causes = {"VESSEL_DELAY", "ROLLED_BY_CARRIER", "EMPTY_SHORTAGE"}
        order = [c for c in order if c in held or c in no_hold_causes or c in days_by_cause]
        if order:
            primary, secondary = order[0], order[1:]
        elif j["status_code"] in ("HLD",) or dd["total_myr"] > 0:
            primary, secondary = "INSUFFICIENT_EVIDENCE", []
        else:
            primary, secondary = "NO_ISSUE", []
        if primary == "INSUFFICIENT_EVIDENCE":    # nothing explains the hold: don't blame the customer either
            for c in dd["containers"]:
                for sp in c["split"]:
                    if sp["cause"].startswith("NO_HOLD"):
                        sp["cause"], sp["party"] = "NOT_ENOUGH_EVIDENCE", "UNKNOWN (manual review)"
        party = PARTY.get(primary, ("NONE" if primary == "NO_ISSUE" else "UNKNOWN", ""))[0]
        refs = sorted({PARTY[c][1] for c in [primary] + secondary if c in PARTY})

        # ---- document mismatch check (SOP-IMP-07): B/L vs invoice vs packing list vs declaration
        docs = self.q("""select d.doc_id, d.doc_type, d.text, d.low_confidence from document_links l
                         join documents d using(doc_id) where l.job_no = ? group by d.doc_id""", job)
        doc_check = compare_documents(docs, j["customer"] or "")
        for m in doc_check["mismatches"]:
            evidence.append(Evidence("document", f"{m['a']} vs {m['b']}", None,
                                     f"{m['field']}: {m['detail']} [{m['level']}]",
                                     ["DOC_MISMATCH"] if primary == "DOC_MISMATCH" else [], "strong"))
        if doc_check["mismatches"] and "DOC_MISMATCH" not in [primary] + secondary:
            conflicts.append("Document check found differences between documents that nobody reported as a "
                             "cause; shown for staff review, not given as the reason for the delay.")

        # ---- hand-over decision (docs/handover_rules.md, engine part: H4-H9)
        reasons, decision = [], "draft"
        if primary == "INSUFFICIENT_EVIDENCE":
            decision, reasons = "manual", ["H4: no email or table field supports any cause"]
        if any(s["cause"] == "NOT_ENOUGH_EVIDENCE" for c in dd["containers"] for s in c["split"]):
            reasons.append("H8: some D&D days have no supported cause")
        if conflicts:
            reasons.append("H7: conflicts resolved by rules; reviewer should check the conflict notes")
        if any(c in ("HAULIER_SHORTAGE", "PORT_CONGESTION", "CUSTOMS_EXAM") for c in [primary] + secondary) and dd["total_myr"] > 0:
            reasons.append("H9: waiver / company cost involved: supervisor must approve; never promise a waiver")

        timeline.sort(key=lambda t: t["date"])
        return Result(job, direction, j["status_code"], primary, secondary, party, refs, evidence,
                      timeline, dd, conflicts, decision, reasons, doc_check)

    def _contradiction(self, cause: str, customs_ok, gate_out, clock_start) -> str:
        if cause in ("K2_QUERY",) and customs_ok and gate_out and customs_ok <= gate_out:
            return f" (K2 was approved on {customs_ok}, before the empty pick-up)"
        if cause == "ROLLED_BY_CARRIER":
            return " (no roll-over notice from the carrier)"
        return ""

    def _dd(self, direction, containers, charges, tariff, holds, sailing, strong, weak_only=()) -> dict:
        res = {"tariff": tariff.source if tariff else None, "containers": [], "storage": [],
               "total_myr": 0.0, "billed_myr": 0.0, "credit_myr": 0.0, "check": None}
        if not tariff:
            return res
        left_label = "NO_HOLD_LATE_RETURN" if direction == "IMPORT" else "NO_HOLD_LATE_GATE_IN"
        left_party = "CONSIGNEE" if direction == "IMPORT" else "EXPORTER"
        # A16: if an unsupported tracker claim could explain the leftover days, don't blame anyone
        explaining = [c for c in weak_only if c in AFTER_RELEASE | {"CONSIGNEE_NOT_READY"} | EXPORT_GATEIN]
        if explaining:
            left_label, left_party = "NOT_ENOUGH_EVIDENCE", f"UNCONFIRMED (tracker claims {', '.join(explaining)})"
        for c in containers:
            cdd = ddcalc.container_dd(tariff, direction, c, self.today)
            ddcalc.allocate(cdd, holds, left_label, left_party)
            res["containers"].append(json.loads(json.dumps(asdict(cdd), default=str)))
            res["total_myr"] += cdd.amount
        # export port storage: the cause is whatever made the box miss its vessel
        if direction == "EXPORT":
            billed_sto = [x for x in charges if x["code"] == "STO"]
            carrier = [c for c in strong if c in CARRIER_SIDE_EXPORT]
            exporter = [c for c in strong if c in PARTY and c not in CARRIER_SIDE_EXPORT]
            cause = carrier[0] if carrier else (exporter[0] if exporter else "NOT_ENOUGH_EVIDENCE")
            party = PARTY[cause][0] if cause in PARTY else "UNKNOWN"
            for c in containers:
                days, amount = ddcalc.storage(c["size"], D(c.get("gate_in")), sailing)
                if not sailing and billed_sto:
                    mine = [x for x in billed_sto if (x["amount_myr"] or 0) > 0]
                    if mine:
                        b = mine.pop(0)
                        billed_sto.remove(b)
                        m = re.search(r"(\d+)D", b["description"])
                        days, amount = int(m.group(1)) if m else 0, b["amount_myr"]
                        cause_note = " (as billed; next sailing date not in evidence)"
                    else:
                        cause_note = ""
                else:
                    cause_note = ""
                if days > 0:
                    res["storage"].append({"container": c["container"], "days": days, "amount": amount,
                                           "cause": cause, "party": party, "rule": "TAR-01 v3 §4.1" + cause_note,
                                           "sailing": sailing.isoformat() if sailing else None})
                    res["total_myr"] += amount
        res["total_myr"] = round(res["total_myr"], 2)
        res["billed_myr"] = round(sum(x["amount_myr"] or 0 for x in charges if x["code"] in ("DEM", "DET", "STO")), 2)
        res["credit_myr"] = round(sum(x["amount_myr"] or 0 for x in charges if x["code"] == "CRD"), 2)
        running = any(c["running"] for c in res["containers"])
        if running:
            res["check"] = "running: box not yet returned, amount counted to today and not final"
        elif abs(res["billed_myr"] - res["total_myr"]) < 0.01:
            res["check"] = "matches billed charges"
        else:
            res["check"] = f"differs from billed charges (billed RM{res['billed_myr']:.2f}, calculated RM{res['total_myr']:.2f})"
        return res
