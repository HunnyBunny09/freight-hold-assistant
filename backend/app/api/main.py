"""FastAPI backend. Every route states which roles may use it (checked on the server)."""
from __future__ import annotations

import logging
import re
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import func, select

from app import settings
from app.api import chat as chatbot
from app.api import service
from app.api.auth import COOKIE, check_password, current_user, hash_password, make_token, require_roles
from app.api.db import Audit, ChatLink, Session, Ticket, User, audit, init_db, now

class RedactSecrets(logging.Filter):
    """Telegram puts the bot token in the URL (/bot<token>/method): never let it reach a log line."""
    PATTERN = re.compile(r"/bot[^/\s\"']+")

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "/bot" in msg:
            record.msg, record.args = self.PATTERN.sub("/bot<redacted>", msg), ()
        return True


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for h in logging.getLogger().handlers:
    h.addFilter(RedactSecrets())
for noisy in ("httpx", "httpcore", "LiteLLM", "litellm"):      # request URLs carry secrets and flood the console
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger("api")
limiter = Limiter(key_func=get_remote_address)
STAFF = ("ops", "supervisor")
_agent = None
_agent_lock = threading.Lock()


def get_agent():
    """One shared agent (masker, engine, search index): heavy to load, loaded once."""
    global _agent
    with _agent_lock:
        if _agent is None:
            from app.agent.graph import Agent
            with Session() as s:
                _agent = Agent(service.links_map(s))
        return _agent


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    worker = None
    if settings.RUN_WORKER:
        from app.api.worker import Worker
        worker = Worker(get_agent)
        worker.start()
        app.state.worker = worker
    yield
    if worker:
        worker.shutdown()


app = FastAPI(title="Freight hold assistant", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# ------------------------------------------------------------------ helpers
def ticket_summary(t: Ticket, names: dict, demo: bool = False) -> dict:
    chat = f"…{t.chat_id[-3:]}" if demo and t.chat_id else t.chat_id
    return {"id": t.id, "status": t.status, "job_no": t.job_no, "chat_id": chat, "received_at": t.received_at,
            "drafted_at": t.drafted_at, "assigned_to": names.get(t.assigned_to), "supervisor_required": t.supervisor_required,
            "has_draft": bool(t.draft_text), "reasons": t.reasons, "reminder_sent": bool(t.reminder_sent_at),
            "overdue": t.status in ("Pending review", "Manual reply needed") and bool(t.drafted_at)
                       and (now() - t.drafted_at).total_seconds() > settings.REVIEW_REMINDER_MINUTES * 60}


def can_see(user: User, t: Ticket) -> bool:
    return user.role == "supervisor" or (user.role == "ops" and t.assigned_to in (None, user.id))


def reidentify(obj, vault):
    """Staff screens only: swap masking tokens back to real values. Never used on the AI path."""
    if isinstance(obj, str):
        return vault.reidentify(obj)
    if isinstance(obj, list):
        return [reidentify(x, vault) for x in obj]
    if isinstance(obj, dict):
        return {k: reidentify(v, vault) for k, v in obj.items()}
    return obj


def wf(fn, *a):
    try:
        return fn(*a)
    except service.WorkflowError as e:
        raise HTTPException(409, str(e))


# ------------------------------------------------------------------ auth
class Login(BaseModel):
    username: str = Field(max_length=50)
    password: str = Field(max_length=200)


@app.post("/api/auth/login")
@limiter.limit("10/minute")
def login(request: Request, body: Login, response: Response):
    with Session() as s:
        u = s.scalars(select(User).where(User.username == body.username)).first()
        ok = bool(u and u.active and check_password(body.password, u.password_hash))
        audit(s, body.username, "login" if ok else "login_failed")
        s.commit()
    if not ok:
        raise HTTPException(401, "wrong username or password")
    response.set_cookie(COOKIE, make_token(u), httponly=True, samesite="strict",
                        max_age=int(settings.SESSION_HOURS * 3600))
    return {"username": u.username, "role": u.role, "display_name": u.display_name}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user)):
    return {"username": user.username, "role": user.role, "display_name": user.display_name}


# ------------------------------------------------------------------ notifications
@app.get("/api/notifications")
def notifications(user: User = Depends(require_roles(*STAFF))):
    with Session() as s:
        q = select(func.count(Ticket.id)).where(Ticket.status.in_(["Pending review", "Manual reply needed"]))
        if user.role == "ops":
            q = q.where((Ticket.assigned_to == user.id) | (Ticket.assigned_to.is_(None)))
        waiting = s.scalar(q)
        drafts = s.scalar(q.where(Ticket.status == "Pending review"))
    return {"waiting_for_you": waiting, "drafts_to_approve": drafts}


# ------------------------------------------------------------------ tickets
@app.get("/api/tickets")
def list_tickets(status: str | None = None, demo: bool = False, user: User = Depends(require_roles(*STAFF))):
    with Session() as s:
        names = {u.id: u.display_name or u.username for u in s.scalars(select(User))}
        rows = [t for t in chatbot.visible_tickets(s, user) if not status or t.status == status]
    return [ticket_summary(t, names, demo) for t in sorted(rows, key=lambda t: t.id, reverse=True)]


@app.get("/api/tickets/{ticket_id}")
def get_ticket(ticket_id: int, demo: bool = False, user: User = Depends(require_roles(*STAFF))):
    """demo=true: presentation mode for screenshots and the video. Nothing is re-identified, the customer's
    message is shown masked and the chat id is shortened, so no personal data appears on screen."""
    with Session() as s:
        t = s.get(Ticket, ticket_id)
        if not t or not can_see(user, t):
            raise HTTPException(404, "not found")
        names = {u.id: u.display_name or u.username for u in s.scalars(select(User))}
        history = [{"ts": a.ts, "actor": a.actor, "action": a.action, "detail": a.detail}
                   for a in s.scalars(select(Audit).where(Audit.ticket_id == t.id).order_by(Audit.id))]
        audit(s, user.username, "viewed", t.id)
        s.commit()
    agent = get_agent()
    vault = agent.masker.vault
    message = agent.masker.mask(t.message_text) if demo else t.message_text
    details = (t.agent_result or {}) if demo else reidentify(t.agent_result or {}, vault)
    return {**ticket_summary(t, names, demo), "message_text": message, "draft_text": t.draft_text,
            "draft_by": t.draft_by, "final_text": t.final_text, "edited": t.edited, "edit_diff": t.edit_diff,
            "approved_by": t.approved_by, "approved_at": t.approved_at, "rejected_by": t.rejected_by,
            "reject_reason": t.reject_reason, "sent_at": t.sent_at, "error": t.error, "party_id": t.party_id,
            "agent": details, "history": history, "demo": demo}


class ApproveBody(BaseModel):
    text: str | None = Field(default=None, max_length=4000)


class RejectBody(BaseModel):
    reason: str = Field(max_length=500)


class ReassignBody(BaseModel):
    user_id: int


@app.post("/api/tickets/{ticket_id}/approve")
def approve_ticket(ticket_id: int, body: ApproveBody, user: User = Depends(require_roles(*STAFF))):
    t = wf(service.approve, user, ticket_id, body.text)
    return {"id": t.id, "status": t.status, "edited": t.edited}


@app.post("/api/tickets/{ticket_id}/reject")
def reject_ticket(ticket_id: int, body: RejectBody, user: User = Depends(require_roles(*STAFF))):
    t = wf(service.reject, user, ticket_id, body.reason)
    return {"id": t.id, "status": t.status}


@app.post("/api/tickets/{ticket_id}/reassign")
def reassign_ticket(ticket_id: int, body: ReassignBody, user: User = Depends(require_roles("supervisor"))):
    t = wf(service.reassign, user, ticket_id, body.user_id)
    return {"id": t.id, "assigned_to": t.assigned_to}


@app.post("/api/tickets/{ticket_id}/close")
def close_ticket(ticket_id: int, user: User = Depends(require_roles(*STAFF))):
    with Session() as s:
        t = s.get(Ticket, ticket_id)
        if not t or not can_see(user, t):
            raise HTTPException(404, "not found")
    t = wf(service.close, user, ticket_id)
    return {"id": t.id, "status": t.status}


@app.get("/api/audit")
def audit_log(limit: int = 200, user: User = Depends(require_roles("supervisor"))):
    with Session() as s:
        rows = s.scalars(select(Audit).order_by(Audit.id.desc()).limit(min(limit, 1000))).all()
    return [{"ts": a.ts, "actor": a.actor, "action": a.action, "ticket_id": a.ticket_id, "detail": a.detail} for a in rows]


@app.get("/api/stats")
def stats(user: User = Depends(require_roles("supervisor"))):
    """Supervisor view (README bonus): response times and the most common causes."""
    import statistics
    with Session() as s:
        tickets = s.scalars(select(Ticket)).all()
    by_status, by_cause, review_min, total_min = {}, {}, [], []
    limit = now().timestamp() - settings.REVIEW_REMINDER_MINUTES * 60
    overdue = 0
    for t in tickets:
        by_status[t.status] = by_status.get(t.status, 0) + 1
        cause = ((t.agent_result or {}).get("engine") or {}).get("primary_cause") or (
            "manual hand-over" if t.status == "Manual reply needed" else "not analysed")
        by_cause[cause] = by_cause.get(cause, 0) + 1
        if t.approved_at and t.drafted_at:
            review_min.append((t.approved_at - t.drafted_at).total_seconds() / 60)
        if t.sent_at and t.received_at:
            total_min.append((t.sent_at - t.received_at).total_seconds() / 60)
        if t.status in ("Pending review", "Manual reply needed") and t.drafted_at and t.drafted_at.timestamp() <= limit:
            overdue += 1
    med = lambda xs: round(statistics.median(xs), 1) if xs else None  # noqa: E731
    return {"tickets": len(tickets), "by_status": by_status, "overdue": overdue,
            "common_causes": sorted(by_cause.items(), key=lambda kv: -kv[1]),
            "median_review_minutes": med(review_min), "median_message_to_reply_minutes": med(total_min),
            "agent_drafted_share": round(sum(1 for t in tickets if t.draft_text) / len(tickets), 2) if tickets else None}


@app.get("/api/staff")
def staff(user: User = Depends(require_roles("supervisor"))):
    with Session() as s:
        return [{"id": u.id, "username": u.username, "display_name": u.display_name, "role": u.role}
                for u in s.scalars(select(User).where(User.role.in_(STAFF), User.active.is_(True)))]


# ------------------------------------------------------------------ documents (cited pages)
@app.get("/files/{folder}/{name}")
def document(folder: str, name: str, user: User = Depends(require_roles("ops", "supervisor", "admin"))):
    base = {"procedures": "procedures", "closed_cases": "closed_cases"}.get(folder)
    if not base or not name.lower().endswith(".pdf") or "/" in name or "\\" in name or ".." in name:
        raise HTTPException(404, "not found")
    path = (settings.DATA_DIR / "company_files" / base / name).resolve()
    root = (settings.DATA_DIR / "company_files" / base).resolve()
    if root not in path.parents or not path.exists():
        raise HTTPException(404, "not found")
    with Session() as s:
        audit(s, user.username, "document_opened", None, file=f"{folder}/{name}")
        s.commit()
    return FileResponse(path, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


# ------------------------------------------------------------------ staff chatbot
class ChatBody(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@app.post("/api/chat")
@limiter.limit("30/minute")
def chat(request: Request, body: ChatBody, user: User = Depends(current_user)):
    with Session() as s:
        audit(s, user.username, "chat_question", None, kind="tickets" if chatbot.TICKET_Q.search(body.question) else "procedures")
        s.commit()
    if chatbot.TICKET_Q.search(body.question):
        return chatbot.answer_ticket_question(user, body.question)
    a = get_agent()
    return chatbot.answer_procedure_question(a.rag, a.masker, body.question, uuid.uuid4().hex[:12])


# ------------------------------------------------------------------ admin
class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=10, max_length=200)
    role: str = Field(pattern=r"^(ops|supervisor|admin)$")
    display_name: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=200)


class UserChange(BaseModel):
    role: str | None = Field(default=None, pattern=r"^(ops|supervisor|admin)$")
    active: bool | None = None


class LinkBody(BaseModel):
    chat_id: str = Field(pattern=r"^-?\d{3,20}$")
    party_id: str = Field(pattern=r"^P\d{3,6}$")


@app.get("/api/admin/users")
def admin_users(user: User = Depends(require_roles("admin"))):
    with Session() as s:
        return [{"id": u.id, "username": u.username, "display_name": u.display_name, "email": u.email, "role": u.role,
                 "active": u.active} for u in s.scalars(select(User))]


@app.post("/api/admin/users")
def admin_create_user(body: NewUser, user: User = Depends(require_roles("admin"))):
    with Session() as s:
        if s.scalars(select(User).where(User.username == body.username)).first():
            raise HTTPException(409, "username exists")
        u = User(username=body.username, password_hash=hash_password(body.password), role=body.role,
                 display_name=body.display_name, email=body.email)
        s.add(u)
        s.flush()
        audit(s, user.username, "user_created", None, user=body.username, role=body.role)
        s.commit()
        return {"id": u.id}


@app.patch("/api/admin/users/{user_id}")
def admin_change_user(user_id: int, body: UserChange, user: User = Depends(require_roles("admin"))):
    with Session() as s:
        u = s.get(User, user_id)
        if not u:
            raise HTTPException(404, "not found")
        if u.id == user.id and (body.role not in (None, "admin") or body.active is False):
            raise HTTPException(409, "you cannot remove your own admin access")
        if body.role:
            u.role = body.role
        if body.active is not None:
            u.active = body.active
        audit(s, user.username, "user_changed", None, user=u.username, role=body.role, active=body.active)
        s.commit()
        return {"id": u.id, "role": u.role, "active": u.active}


@app.get("/api/admin/chat-links")
def admin_links(user: User = Depends(require_roles("admin"))):
    with Session() as s:
        return [{"chat_id": l.chat_id, "party_id": l.party_id, "linked_by": l.linked_by, "linked_at": l.linked_at,
                 "active": l.active} for l in s.scalars(select(ChatLink))]


@app.post("/api/admin/chat-links")
def admin_link(body: LinkBody, user: User = Depends(require_roles("admin"))):
    with Session() as s:
        l = s.get(ChatLink, body.chat_id)
        if l:
            l.party_id, l.active, l.linked_by, l.linked_at = body.party_id, True, user.username, now()
        else:
            s.add(ChatLink(chat_id=body.chat_id, party_id=body.party_id, linked_by=user.username))
        audit(s, user.username, "chat_linked", None, chat_id=body.chat_id, party_id=body.party_id)
        s.commit()
    return {"ok": True}


@app.delete("/api/admin/chat-links/{chat_id}")
def admin_unlink(chat_id: str, user: User = Depends(require_roles("admin"))):
    with Session() as s:
        l = s.get(ChatLink, chat_id)
        if not l:
            raise HTTPException(404, "not found")
        l.active = False
        audit(s, user.username, "chat_unlinked", None, chat_id=chat_id)
        s.commit()
    return {"ok": True}


@app.get("/api/health")
def health():
    w = getattr(app.state, "worker", None)
    return {"ok": True, "worker": w.health if w else "not running", "model": settings.LLM_MODEL,
            "telegram_base": settings.TELEGRAM_API_BASE,
            "reminders": {"after_minutes": settings.REVIEW_REMINDER_MINUTES,
                          "smtp": f"{settings.SMTP_HOST}:{settings.SMTP_PORT}",
                          "last_error": service.LAST_REMINDER_ERROR.get("error")}}
