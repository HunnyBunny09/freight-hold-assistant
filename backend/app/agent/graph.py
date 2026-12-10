"""The agent that turns one customer message into a proposed reply or a manual hand-over.

identify -> screen -> mask -> understand -> resolve -> gather -> draft -> validate -> decide
Code decides identity, ownership, safety, facts, numbers and the final status; the model only
understands the message and words the reply. Nothing is sent: the result is a ticket for a person.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import time
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app import settings
from app.agent import fallback
from app.agent.guards import rule_understanding, screen
from app.agent.llm import LLMUnavailable, UnmaskedInput, call_llm
from app.agent.validate import validate
from app.engine.engine import PARTY, Engine
from app.ids import find_all_ids
from app.known_values import build_lists
from app.privacy import Masker, Vault
from app.rag.search import RagIndex

AGENT_VERSION = "agent 0.2"
PROMPTS = {"understand": 1, "draft_reply": 2}    # versions in prompts/<name>_v<N>.md
PLAIN_PARTY = {"CONSIGNEE": "consignee", "SHIPPER": "shipper", "CARRIER": "carrier", "COMPANY": "our company",
               "EXPORTER": "exporter"}


class State(TypedDict, total=False):
    run_id: str
    chat_id: str
    text: str
    party_id: str | None
    status: str                  # pending_review | manual_reply_needed
    reasons: list[str]
    masked_text: str
    understanding: dict
    job_no: str | None
    engine: dict
    facts: dict
    sources: dict
    draft: dict | None
    draft_by: str
    validation_errors: list[str]
    attempts: int
    supervisor_required: bool
    steps: list[dict]


class Agent:
    def __init__(self, links: dict[str, str]):
        """links: Telegram chat id -> party id (managed by an admin; nothing else about the person)."""
        self.links = links
        src = sqlite3.connect(f"file:{settings.SHIPMENTS_DB}?mode=ro", uri=True)
        known, allow, regnos = build_lists(src)
        self.masker = Masker(Vault(settings.VAULT_DB), known, allow, allow_numbers=regnos)
        self.engine = Engine(settings.AI_VIEW_DB, dt.date.fromisoformat(settings.TODAY))
        self.rag = RagIndex(settings.INDEX_DIR, settings.MODELS_DIR)
        self.graph = self._build()

    # ---------------------------------------------------------------- helpers
    def _step(self, s: State, name: str, t0: float, **info) -> list[dict]:
        return s.get("steps", []) + [{"step": name, "ms": round((time.time() - t0) * 1000), **info}]

    def _manual(self, s: State, name: str, t0: float, reason: str) -> dict:
        return {"status": "manual_reply_needed", "reasons": s.get("reasons", []) + [reason], "draft": None,
                "steps": self._step(s, name, t0, outcome="manual")}

    # ---------------------------------------------------------------- nodes
    def identify(self, s: State) -> dict:
        t0 = time.time()
        party = self.links.get(str(s["chat_id"]))
        if not party:
            return {**self._manual(s, "identify", t0, "H2: Telegram chat is not linked to a customer; no shipment "
                                   "details may be given (POL-02 §1.2)"), "party_id": None}
        return {"party_id": party, "steps": self._step(s, "identify", t0, outcome="linked")}

    def screen_node(self, s: State) -> dict:
        t0 = time.time()
        reasons = screen(s["text"])
        if reasons:
            return {**self._manual(s, "screen", t0, "; ".join(reasons)), "supervisor_required": True}
        return {"steps": self._step(s, "screen", t0, outcome="clean")}

    def mask(self, s: State) -> dict:
        t0 = time.time()
        return {"masked_text": self.masker.mask(s["text"]), "steps": self._step(s, "mask", t0)}

    def understand(self, s: State) -> dict:
        t0 = time.time()
        rule = rule_understanding(s["text"])
        try:
            u = call_llm("understand", PROMPTS["understand"], {"message": s["masked_text"]}, s["run_id"])
            if not isinstance(u.get("intents"), list):
                raise LLMUnavailable("bad understanding output")
            u["references"] = sorted(set(u.get("references", [])) | set(rule["references"]))
            by = "model"
        except (LLMUnavailable, UnmaskedInput):
            u, by = rule, "rules"
        if u.get("contains_instructions_to_system"):
            return {**self._manual(s, "understand", t0, "H3: message contains instructions to the system"),
                    "understanding": u, "supervisor_required": True}
        return {"understanding": u, "steps": self._step(s, "understand", t0, by=by)}

    def resolve(self, s: State) -> dict:
        t0 = time.time()
        con = self.engine.con
        ids = find_all_ids(" ".join(s["understanding"].get("references", [])) + " " + s["text"])
        jobs = set(ids["jobs"])
        for b in ids["bls"]:
            r = con.execute("select job_no from jobs where bl_no=?", (b,)).fetchone()
            jobs.add(r[0] if r else f"UNKNOWN:{b}")
        for c in ids["containers"]:
            r = con.execute("select job_no from containers where container=?", (c["container"],)).fetchone()
            jobs.add(r[0] if r else f"UNKNOWN:{c['container']}")
        known = {j for j in jobs if not j.startswith("UNKNOWN") and con.execute(
            "select 1 from jobs where job_no=?", (j,)).fetchone()}
        if not jobs:
            return self._manual(s, "resolve", t0, "H1: no job, B/L or container reference in the message "
                                "(unclear reference, POL-02 §5.1)")
        if not known:
            return self._manual(s, "resolve", t0, "H1: reference not found in the job list; do not confirm or "
                                "deny that a shipment exists (POL-02 §1.2)")
        if len(known) > 1:
            return self._manual(s, "resolve", t0, f"H1: message refers to {len(known)} different shipments")
        job = known.pop()
        owner = con.execute("select party_id from jobs where job_no=?", (job,)).fetchone()[0]
        if owner != s["party_id"]:
            return {**self._manual(s, "resolve", t0, "H2: the shipment belongs to a different customer than "
                                   "the linked chat; no details may be given (POL-02 §1.1)"), "job_no": job,
                    "supervisor_required": True}
        return {"job_no": job, "steps": self._step(s, "resolve", t0, job=job)}

    def gather(self, s: State) -> dict:
        t0 = time.time()
        r = self.engine.analyse(s["job_no"]).to_dict()
        j = dict(self.engine.con.execute("select vessel, eta_etd, status_code, direction from jobs where job_no=?",
                                         (s["job_no"],)).fetchone())
        sources, n = {}, 0
        for ev in r["evidence"]:
            if ev["strength"] == "strong" and r["primary_cause"] in ev["supports"] and n < 4:
                n += 1
                sources[f"E{n}"] = {"kind": ev["kind"], "ref": ev["ref"], "date": ev["date"], "text": ev["summary"][:300]}
        dd = r["dd"]
        running = any(c["running"] for c in dd["containers"])
        splits: dict[str, dict] = {}
        for c in dd["containers"]:
            for sp in c["split"]:
                x = splits.setdefault(sp["cause"], {"days": sp["days"], "amount_myr": 0.0, "party": sp["party"]})
                x["amount_myr"] = round(x["amount_myr"] + sp["amount"], 2)
        for st in dd["storage"]:
            x = splits.setdefault(f"PORT_STORAGE ({st['cause']})", {"days": st["days"], "amount_myr": 0.0, "party": st["party"]})
            x["amount_myr"] = round(x["amount_myr"] + st["amount"], 2)
        chargeable = max([c["chargeable_days"] for c in dd["containers"]] or [0])
        free_end = None
        if running and dd["containers"] and dd["containers"][0]["clock_start"]:
            start = dt.date.fromisoformat(dd["containers"][0]["clock_start"])
            free_end = (start + dt.timedelta(days=dd["containers"][0]["free_days"])).isoformat()
        dd_facts = {"total_myr": dd["total_myr"], "chargeable_days": chargeable, "running": running,
                    "credit_myr": dd["credit_myr"], "by_cause": splits, "tariff": dd["tariff"],
                    "free_time_ends": free_end, "free_days": dd["containers"][0]["free_days"] if dd["containers"] else None}
        sources["D1"] = {"kind": "calculation", "ref": "D&D calculator (TAR-01 v3, POL-01 v2 §2)", "text": json.dumps(dd_facts)}
        u = s["understanding"]
        query = s["masked_text"]
        rag = self.rag.answer_sources(query)
        if "what_to_do_documents" in u.get("intents", []) and r["primary_cause"] in PARTY:
            rag2 = self.rag.answer_sources(f"{r['primary_cause'].replace('_', ' ').lower()} documents required from the customer")
            rag["procedures"] = (rag2["procedures"] + rag["procedures"])[:3]
        for i, p in enumerate(rag["procedures"], 1):
            sources[f"P{i}"] = {"kind": "procedure", "citation": p["citation"], "link": p["link"], "text": p["text"]}
        if "past_cases" in u.get("intents", []):
            for i, c in enumerate(rag["closed_cases"][:2], 1):
                sources[f"C{i}"] = {"kind": "closed_case (history, not a rule)", "citation": c["citation"],
                                    "link": c["link"], "flags": c["quality_flags"], "text": c["text"][:600]}
        party = r["responsible_party"].split(" ")[0]
        facts = {"job_no": s["job_no"], "direction": j["direction"], "job_status": j["status_code"],
                 "vessel": j["vessel"], "eta_or_etd": j["eta_etd"], "cause_code": r["primary_cause"],
                 "secondary_causes": r["secondary_causes"],
                 "responsible_party": PLAIN_PARTY.get(party, party.lower()), "procedure_refs": r["procedure_refs"],
                 "timeline": [f"{t['date']}: {t['event']}" for t in r["timeline"]][-8:], "dd": dd_facts,
                 "cause_not_known": r["primary_cause"] in ("INSUFFICIENT_EVIDENCE",)}
        out = {"engine": r, "facts": facts, "sources": sources, "steps": self._step(s, "gather", t0)}
        if r["decision"] == "manual":
            out.update(self._manual(s, "gather", t0, "; ".join(r["decision_reasons"]) or "evidence engine: manual"))
            out["steps"] = self._step(s, "gather", t0, outcome="manual")
        if any(x.startswith("H9") for x in r["decision_reasons"]):
            out["supervisor_required"] = True
        return out

    def _allowed_numbers(self, s: State) -> tuple[set[float], set[int]]:
        dd = s["facts"]["dd"]
        amounts = {round(dd["total_myr"], 2), round(abs(dd["credit_myr"]), 2),
                   round(dd["total_myr"] + dd["credit_myr"], 2)}
        days = {dd["chargeable_days"]} | ({dd["free_days"]} if dd["free_days"] else set())
        for v in dd["by_cause"].values():
            amounts.add(round(v["amount_myr"], 2))
            days.add(v["days"])
        for c in s["engine"]["dd"]["containers"]:
            amounts.add(round(c["amount"], 2))
            days.add(c["chargeable_days"])
        return amounts, days

    def draft(self, s: State) -> dict:
        t0 = time.time()
        u = s["understanding"]
        lang = u.get("language", "en")
        attempt = s.get("attempts", 0) + 1
        try:
            facts = dict(s["facts"])
            if s.get("validation_errors"):
                facts["previous_draft_errors_fix_these"] = s["validation_errors"]
            d = call_llm("draft_reply", PROMPTS["draft_reply"],
                         {"message": s["masked_text"], "facts": facts, "language": lang,
                          "sources": {k: {kk: vv for kk, vv in v.items() if kk != "link"} for k, v in s["sources"].items()}},
                         s["run_id"])
            by = "model"
        except (LLMUnavailable, UnmaskedInput) as e:
            d, by = fallback.write(s["facts"], s["sources"], u.get("intents", []), lang), "rules (fallback)"
            reasons = s.get("reasons", []) + ([f"H11: model unavailable, rules-only draft ({str(e)[:80]})"]
                                               if "fallback" not in str(e) else [])
            return {"draft": d, "draft_by": by, "attempts": attempt, "reasons": reasons,
                    "steps": self._step(s, "draft", t0, by=by)}
        return {"draft": d, "draft_by": by, "attempts": attempt, "steps": self._step(s, "draft", t0, by=by)}

    def validate_node(self, s: State) -> dict:
        t0 = time.time()
        amounts, days = self._allowed_numbers(s)
        from app.agent.validate import dates_in
        allowed_dates = dates_in(json.dumps(s["facts"]) + json.dumps(s["sources"]))
        errs = validate(s["draft"], engine_cause=s["facts"]["cause_code"], source_ids=set(s["sources"]),
                        allowed_amounts=amounts, allowed_days=days, job_no=s["job_no"], allowed_dates=allowed_dates)
        return {"validation_errors": errs, "steps": self._step(s, "validate", t0, errors=len(errs))}

    def decide(self, s: State) -> dict:
        t0 = time.time()
        if s.get("validation_errors"):
            return {**self._manual(s, "decide", t0, "H10: draft failed validation after retry: "
                                   + "; ".join(s["validation_errors"])[:300]), "draft": None}
        return {"status": "pending_review", "steps": self._step(s, "decide", t0, outcome="pending_review")}

    # ---------------------------------------------------------------- graph
    def _build(self):
        g = StateGraph(State)
        for name, fn in [("identify", self.identify), ("screen", self.screen_node), ("mask", self.mask),
                         ("understand", self.understand), ("resolve", self.resolve), ("gather", self.gather),
                         ("draft", self.draft), ("validate", self.validate_node), ("decide", self.decide)]:
            g.add_node(name, fn)
        stop = lambda s: "end" if s.get("status") == "manual_reply_needed" else "go"  # noqa: E731
        g.set_entry_point("identify")
        g.add_conditional_edges("identify", stop, {"end": END, "go": "screen"})
        g.add_conditional_edges("screen", stop, {"end": END, "go": "mask"})
        g.add_edge("mask", "understand")
        g.add_conditional_edges("understand", stop, {"end": END, "go": "resolve"})
        g.add_conditional_edges("resolve", stop, {"end": END, "go": "gather"})
        g.add_conditional_edges("gather", stop, {"end": END, "go": "draft"})
        g.add_edge("draft", "validate")
        g.add_conditional_edges("validate", lambda s: "retry" if s.get("validation_errors") and s.get("attempts", 0) < 2
                                and s.get("draft_by") == "model" else "decide", {"retry": "draft", "decide": "decide"})
        g.add_edge("decide", END)
        return g.compile()

    def run(self, chat_id: str, text: str) -> dict[str, Any]:
        t0 = time.time()
        state = self.graph.invoke({"run_id": uuid.uuid4().hex[:12], "chat_id": str(chat_id), "text": text,
                                   "status": "running", "reasons": [], "steps": [], "attempts": 0,
                                   "supervisor_required": False})
        state["total_ms"] = round((time.time() - t0) * 1000)
        state["versions"] = {"agent": AGENT_VERSION, "engine": state.get("engine", {}).get("engine_version"),
                             "prompts": PROMPTS, "model": settings.LLM_MODEL}
        return state
