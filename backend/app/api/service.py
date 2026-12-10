"""Ticket workflow. Used by the background worker and by the API.

Guarantees:
* a Telegram message becomes exactly one ticket (unique update id), saved BEFORE any processing,
  and the Telegram offset only moves forward after the ticket is committed (no loss, no duplicates);
* nothing is sent without a person's approval; sending is claimed with a status change, so the same
  reply is not sent twice by two workers;
* at send time the chat must still be linked to the customer that owns the shipment;
* a draft waiting longer than REVIEW_REMINDER_MINUTES triggers ONE reminder email (stored, so a restart
  does not send it again), and the email contains no customer data, only a link.
"""
from __future__ import annotations

import datetime as dt
import difflib
import json
import logging
import re
import smtplib
from email.message import EmailMessage

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app import settings
from app.api.db import ChatLink, Session, Ticket, User, audit, get_setting, now, set_setting
from app.api.telegram_client import TelegramUncertain
from app.ids import find_all_ids

log = logging.getLogger("worker")
LAST_REMINDER_ERROR: dict[str, str] = {}
TOKEN_RE = re.compile(r"\[[A-Z_]+_\d+\]")


class WorkflowError(Exception):
    pass


def links_map(s) -> dict[str, str]:
    return {l.chat_id: l.party_id for l in s.scalars(select(ChatLink).where(ChatLink.active.is_(True)))}


# ------------------------------------------------------------------ intake
def intake(tg) -> int:
    """Read new Telegram messages and store each as a ticket. Returns how many tickets were created."""
    with Session() as s:
        offset = get_setting(s, "telegram_offset")
    updates = tg.get_updates(int(offset) if offset else None)
    created = 0
    for u in updates:
        msg = u.get("message") or {}
        with Session() as s:
            if msg.get("text"):
                try:
                    s.add(Ticket(update_id=u["update_id"], chat_id=str(msg["chat"]["id"]), message_text=msg["text"][:4000],
                                 status="New"))
                    s.flush()
                    audit(s, "system", "ticket_created", None, update_id=u["update_id"])
                    created += 1
                except IntegrityError:          # already stored (e.g. restart before the offset was saved)
                    s.rollback()
            set_setting(s, "telegram_offset", str(u["update_id"] + 1))
            s.commit()
    return created


# ------------------------------------------------------------------ agent
def _least_loaded_ops(s) -> int | None:
    rows = s.execute(select(User.id, func.count(Ticket.id)).outerjoin(
        Ticket, (Ticket.assigned_to == User.id) & Ticket.status.in_(["Pending review", "Manual reply needed"]))
        .where(User.role == "ops", User.active.is_(True)).group_by(User.id).order_by(func.count(Ticket.id), User.id)).all()
    return rows[0][0] if rows else None


def claim_new(s) -> Ticket | None:
    t = s.scalars(select(Ticket).where(Ticket.status == "New").order_by(Ticket.id).limit(1)).first()
    if not t:
        return None
    ok = s.execute(update(Ticket).where(Ticket.id == t.id, Ticket.status == "New")
                   .values(status="Processing", processing_started_at=now())).rowcount
    s.commit()
    return s.get(Ticket, t.id) if ok else None


def process_ticket(agent, ticket_id: int) -> None:
    with Session() as s:
        t = s.get(Ticket, ticket_id)
        agent.links = links_map(s)
        chat_id, text = t.chat_id, t.message_text
    try:
        r = agent.run(chat_id, text)
    except Exception as e:                                   # the agent must never lose a ticket
        log.exception("agent failed on ticket %s", ticket_id)
        r = {"status": "manual_reply_needed", "reasons": [f"H11: agent error {type(e).__name__}"], "draft": None}
    keep = {k: r.get(k) for k in ("masked_text", "understanding", "job_no", "facts", "sources", "draft", "draft_by",
                                  "validation_errors", "steps", "total_ms", "versions", "run_id")}
    eng = r.get("engine") or {}
    keep["engine"] = {k: eng.get(k) for k in ("primary_cause", "secondary_causes", "responsible_party", "procedure_refs",
                                               "timeline", "evidence", "conflicts", "dd", "document_check",
                                               "decision", "decision_reasons", "engine_version")}
    with Session() as s:
        t = s.get(Ticket, ticket_id)
        t.status = "Pending review" if r.get("status") == "pending_review" else "Manual reply needed"
        t.party_id = r.get("party_id")
        t.job_no = r.get("job_no")
        t.reasons = r.get("reasons", [])
        t.supervisor_required = bool(r.get("supervisor_required"))
        t.agent_result = json.loads(json.dumps(keep, default=str))
        if r.get("draft"):
            t.draft_text, t.draft_by, t.drafted_at = r["draft"]["reply"], r.get("draft_by"), now()
        else:
            t.drafted_at = now()                             # manual tickets also wait for a person
        t.assigned_to = t.assigned_to or _least_loaded_ops(s)
        audit(s, "system", "agent_processed", t.id, status=t.status, job=t.job_no, draft_by=t.draft_by,
              reasons=t.reasons, run_id=r.get("run_id"), versions=r.get("versions"))
        s.commit()


# ------------------------------------------------------------------ staff actions
def _check_can_act(user: User, t: Ticket) -> None:
    if user.role not in ("ops", "supervisor"):
        raise WorkflowError("only operations staff and supervisors may approve or reply")
    if t.status not in ("Pending review", "Manual reply needed"):
        raise WorkflowError(f"ticket is '{t.status}', not waiting for review")
    if t.supervisor_required and user.role != "supervisor":
        raise WorkflowError("this ticket needs a supervisor")
    if user.role == "ops" and t.assigned_to not in (None, user.id):
        raise WorkflowError("ticket is assigned to another person")


def check_reply_text(s, t: Ticket, text: str) -> None:
    if not text or not text.strip():
        raise WorkflowError("reply is empty")
    if len(text) > 4000:
        raise WorkflowError("reply is too long for Telegram")
    if TOKEN_RE.search(text):
        raise WorkflowError("reply still contains a masking token such as [PERSON_01]")
    linked_party = links_map(s).get(t.chat_id)
    owners = shipment_owners(text)
    if owners and (not linked_party or owners != {linked_party}):
        raise WorkflowError("this chat is not linked to the customer that owns the shipment(s) named in the reply: "
                            "the reply may not contain shipment details (POL-02 §1, §3.4)")


def shipment_owners(text: str) -> set[str]:
    """Owner party of every job / B/L / container named in a text (unknown references count as 'UNKNOWN')."""
    import sqlite3
    ids = find_all_ids(text)
    con = sqlite3.connect(f"file:{settings.AI_VIEW_DB}?mode=ro", uri=True)
    owners = set()
    for j in ids["jobs"]:
        r = con.execute("select party_id from jobs where job_no=?", (j,)).fetchone()
        owners.add(r[0] if r else "UNKNOWN")
    for b in ids["bls"]:
        r = con.execute("select party_id from jobs where bl_no=?", (b,)).fetchone()
        owners.add(r[0] if r else "UNKNOWN")
    for c in ids["containers"]:
        r = con.execute("select j.party_id from containers c join jobs j using(job_no) where c.container=?",
                        (c["container"],)).fetchone()
        owners.add(r[0] if r else "UNKNOWN")
    con.close()
    return owners


def approve(user: User, ticket_id: int, text: str | None) -> Ticket:
    with Session() as s:
        t = s.get(Ticket, ticket_id)
        if not t:
            raise WorkflowError("no such ticket")
        _check_can_act(user, t)
        final = (text if text is not None else t.draft_text) or ""
        check_reply_text(s, t, final)
        edited = bool(t.draft_text) and final.strip() != (t.draft_text or "").strip()
        diff = "\n".join(difflib.unified_diff((t.draft_text or "").splitlines(), final.splitlines(),
                                              "draft", "approved", lineterm="")) if edited or not t.draft_text else None
        # atomic: only one person's approval can win if two click at the same moment
        won = s.execute(update(Ticket).where(Ticket.id == ticket_id, Ticket.status == t.status).values(
            status="Approved", final_text=final, edited=edited, edit_diff=diff, approved_by=user.username,
            approved_at=now(), assigned_to=t.assigned_to or user.id)).rowcount
        if not won:
            s.rollback()
            raise WorkflowError("someone else has just handled this ticket")
        audit(s, user.username, "approved" if t.draft_text else "manual_reply_written", t.id, edited=edited,
              draft_by=t.draft_by)
        s.commit()
        return s.get(Ticket, ticket_id)


def reject(user: User, ticket_id: int, reason: str) -> Ticket:
    with Session() as s:
        t = s.get(Ticket, ticket_id)
        if not t:
            raise WorkflowError("no such ticket")
        _check_can_act(user, t)
        won = s.execute(update(Ticket).where(Ticket.id == ticket_id, Ticket.status == t.status).values(
            status="Rejected", rejected_by=user.username, rejected_at=now(), reject_reason=(reason or "")[:500])).rowcount
        if not won:
            s.rollback()
            raise WorkflowError("someone else has just handled this ticket")
        audit(s, user.username, "rejected", t.id, reason=(reason or "")[:500])
        s.commit()
        return s.get(Ticket, ticket_id)


def reassign(user: User, ticket_id: int, to_user_id: int) -> Ticket:
    with Session() as s:
        t, target = s.get(Ticket, ticket_id), s.get(User, to_user_id)
        if not t or not target or target.role not in ("ops", "supervisor") or not target.active:
            raise WorkflowError("ticket or user not found / not allowed")
        before = t.assigned_to
        t.assigned_to = target.id
        audit(s, user.username, "reassigned", t.id, from_user=before, to_user=target.id)
        s.commit()
        return t


def close(user: User, ticket_id: int) -> Ticket:
    with Session() as s:
        t = s.get(Ticket, ticket_id)
        if not t or t.status not in ("Sent", "Rejected", "Manual reply needed", "Pending review"):
            raise WorkflowError("ticket cannot be closed now")
        t.status, t.closed_at = "Closed", now()
        audit(s, user.username, "closed", t.id)
        s.commit()
        return t


# ------------------------------------------------------------------ sending
def send_approved(tg) -> int:
    sent = 0
    with Session() as s:
        ids = [t.id for t in s.scalars(select(Ticket).where(Ticket.status == "Approved", Ticket.send_attempts < 5))]
    for tid in ids:
        with Session() as s:
            if not s.execute(update(Ticket).where(Ticket.id == tid, Ticket.status == "Approved")
                             .values(status="Sending")).rowcount:
                continue                                   # another worker took it
            s.commit()
            t = s.get(Ticket, tid)
            try:
                check_reply_text(s, t, t.final_text)       # the link may have changed since approval
                res = tg.send_message(t.chat_id, t.final_text)
                t.status, t.sent_at, t.sent_message_id = "Sent", now(), str(res.get("message_id"))
                audit(s, "system", "sent", t.id, approved_by=t.approved_by, telegram_message_id=t.sent_message_id)
                sent += 1
            except WorkflowError as e:
                t.status, t.error = "Manual reply needed", f"not sent: {e}"
                audit(s, "system", "send_blocked", t.id, reason=str(e))
            except TelegramUncertain as e:                  # may already be delivered: never resend automatically
                t.status, t.error = "Manual reply needed", "send result unknown: check Telegram before resending"
                audit(s, "system", "send_uncertain", t.id, reason=str(e))
            except Exception as e:
                t.status, t.send_attempts, t.error = "Approved", (t.send_attempts or 0) + 1, f"send failed: {e}"
                audit(s, "system", "send_failed", t.id, attempt=t.send_attempts)
            s.commit()
    return sent


# ------------------------------------------------------------------ reminders
def send_reminders(smtp_send=None) -> int:
    smtp_send = smtp_send or _smtp_send
    log.debug("reminder check: limit %s minutes", settings.REVIEW_REMINDER_MINUTES)
    limit = now() - dt.timedelta(minutes=settings.REVIEW_REMINDER_MINUTES)
    count = 0
    with Session() as s:
        due = s.scalars(select(Ticket).where(Ticket.status.in_(["Pending review", "Manual reply needed"]),
                                             Ticket.drafted_at <= limit, Ticket.reminder_sent_at.is_(None))).all()
        supervisors = [u.email for u in s.scalars(select(User).where(User.role == "supervisor", User.active.is_(True))) if u.email]
        for t in due:
            reviewer = s.get(User, t.assigned_to) if t.assigned_to else None
            to = sorted({*(supervisors), *([reviewer.email] if reviewer and reviewer.email else [])})
            if not to:
                continue
            waited = int((now() - t.drafted_at).total_seconds() // 60)
            body = (f"Ticket #{t.id} has been waiting for review for {waited} minutes "
                    f"(status: {t.status}).\n\nOpen it here: {settings.APP_BASE_URL}/tickets/{t.id}\n\n"
                    "This email intentionally contains no customer details (PDPA).")
            try:
                smtp_send(to, f"Reply waiting for review: ticket #{t.id}", body)
            except Exception as e:
                # visible in three places: console, audit log, /api/health (a silent failure is a bug)
                log.warning("reminder for ticket %s not sent: %s %s", t.id, type(e).__name__, str(e)[:150])
                audit(s, "system", "reminder_failed", t.id, error=type(e).__name__, detail=str(e)[:200],
                      smtp=f"{settings.SMTP_HOST}:{settings.SMTP_PORT}")
                s.commit()
                LAST_REMINDER_ERROR["error"] = f"{type(e).__name__}: {str(e)[:150]} ({settings.SMTP_HOST}:{settings.SMTP_PORT})"
                continue
            LAST_REMINDER_ERROR.clear()
            t.reminder_sent_at = now()                    # stored: a restart will not send it again
            audit(s, "system", "reminder_sent", t.id, to_roles=["reviewer", "supervisor"], waited_minutes=waited)
            s.commit()
            count += 1
    return count


def _smtp_send(to: list[str], subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.SMTP_FROM, ", ".join(to), subject
    msg.set_content(body)
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
        smtp.send_message(msg)


# ------------------------------------------------------------------ recovery
def recover_after_restart() -> None:
    """A crash can leave tickets half-way. Agent work is safe to repeat; a send is not, so a ticket stuck
    in 'Sending' is NOT re-sent automatically: it is flagged for a person to check (no double answers)."""
    limit = now() - dt.timedelta(minutes=settings.PROCESSING_STALE_MINUTES)
    with Session() as s:
        n1 = s.execute(update(Ticket).where(Ticket.status == "Processing", Ticket.processing_started_at <= limit)
                       .values(status="New")).rowcount
        stuck = s.scalars(select(Ticket).where(Ticket.status == "Sending")).all()
        for t in stuck:
            t.status, t.error = "Manual reply needed", "worker stopped while sending: check Telegram before resending"
            audit(s, "system", "send_uncertain", t.id)
        s.commit()
    if n1 or stuck:
        log.info("recovered %s processing and %s sending tickets", n1, len(stuck))
