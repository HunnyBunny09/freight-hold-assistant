"""Staff chatbot (read-only). Two kinds of questions:

* tickets ("what is overdue?", "status of ticket 12", "who is handling 12?", "my pending tickets"):
  answered by CODE from the workflow database, only within what the user's role may see;
* procedures and closed cases: retrieval with citations (document, rule, page, link); the model may
  only summarise the retrieved rules, and every citation it gives is checked against what was retrieved.
It never approves, sends or changes anything.
"""
from __future__ import annotations

import datetime as dt
import re

from sqlalchemy import select

from app import settings
from app.agent.llm import LLMUnavailable, UnmaskedInput, call_llm
from app.api.db import Session, Ticket, User

# ticket questions need ticket words; "pending" alone is not enough ("pending import permit" is a procedure question)
TICKET_Q = re.compile(r"\b(tickets?|tiket|overdue|my queue|assigned to (me|who)|who is handling|siapa uruskan)\b|#\d+", re.I)


def visible_tickets(s, user: User):
    q = select(Ticket)
    if user.role == "ops":
        q = q.where((Ticket.assigned_to == user.id) | (Ticket.assigned_to.is_(None)))
    elif user.role != "supervisor":
        return []
    return s.scalars(q.order_by(Ticket.id)).all()


def answer_ticket_question(user: User, question: str) -> dict:
    if user.role == "admin":
        return {"kind": "tickets", "answer": "Admins do not have access to ticket content.", "citations": []}
    with Session() as s:
        tickets = visible_tickets(s, user)
        names = {u.id: u.display_name or u.username for u in s.scalars(select(User))}
        m = re.search(r"#?(\d+)", question)
        limit = dt.datetime.now() - dt.timedelta(minutes=settings.REVIEW_REMINDER_MINUTES)
        if re.search(r"overdue|lewat", question, re.I):
            rows = [t for t in tickets if t.status in ("Pending review", "Manual reply needed") and t.drafted_at and t.drafted_at <= limit]
            lines = [f"#{t.id} {t.status}, waiting since {t.drafted_at:%d/%m %H:%M}, handled by {names.get(t.assigned_to, 'nobody')}" for t in rows]
            return {"kind": "tickets", "answer": ("Overdue tickets (waiting more than "
                    f"{settings.REVIEW_REMINDER_MINUTES:g} min):\n" + "\n".join(lines)) if lines else "No overdue tickets you can see.",
                    "citations": [f"ticket #{t.id}" for t in rows]}
        if m and re.search(r"ticket|tiket|#", question, re.I):
            t = next((x for x in tickets if x.id == int(m.group(1))), None)
            if not t:
                return {"kind": "tickets", "answer": f"Ticket #{m.group(1)} is not one you can see.", "citations": []}
            return {"kind": "tickets", "answer": f"Ticket #{t.id}: {t.status}; job {t.job_no or '-'}; handled by "
                    f"{names.get(t.assigned_to, 'nobody')}; approved by {t.approved_by or '-'}.", "citations": [f"ticket #{t.id}"]}
        rows = [t for t in tickets if t.status in ("Pending review", "Manual reply needed")]
        lines = [f"#{t.id} {t.status} (job {t.job_no or '-'}), handled by {names.get(t.assigned_to, 'nobody')}" for t in rows]
        return {"kind": "tickets", "answer": "Tickets waiting for a person:\n" + "\n".join(lines) if lines else "Nothing waiting.",
                "citations": [f"ticket #{t.id}" for t in rows]}


def answer_procedure_question(rag, masker, question: str, run_id: str) -> dict:
    masked = masker.mask(question)
    src = rag.answer_sources(masked)
    if src["no_match"]:
        return {"kind": "procedures", "answer": "No matching procedure or case.", "citations": []}
    sources = {}
    for i, p in enumerate(src["procedures"], 1):
        sources[f"P{i}"] = {"citation": p["citation"], "link": p["link"], "text": p["text"]}
    for i, c in enumerate(src["closed_cases"][:2], 1):
        sources[f"C{i}"] = {"citation": c["citation"], "link": c["link"], "text": c["text"][:700],
                            "flags": c["quality_flags"]}
    try:
        out = call_llm("staff_chat", 1, {"question": masked, "sources": {k: {kk: vv for kk, vv in v.items() if kk != "link"}
                                                                          for k, v in sources.items()}}, run_id)
        cited = [c for c in out.get("citations", []) if c in sources]
        if not isinstance(out.get("answer"), str) or not cited:
            raise LLMUnavailable("answer without valid citations")
        answer, by = out["answer"], "model"
    except (LLMUnavailable, UnmaskedInput):
        cited = list(sources)[:3]
        answer = "\n".join(f"- {sources[k]['text'].strip()} ({sources[k]['citation']})" for k in cited)
        by = "rules (quoted sources)"
    return {"kind": "procedures", "answer": answer, "answer_by": by,
            "citations": [{"id": k, "citation": sources[k]["citation"], "link": sources[k]["link"],
                           "history_only": k.startswith("C"), "flags": sources[k].get("flags")} for k in cited]}
