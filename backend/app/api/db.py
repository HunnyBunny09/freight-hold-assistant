"""Workflow database (data/app.db): users, chat links, tickets, audit log, settings.

Kept apart from the shipment data. Holds only what the workflow needs: the customer's message (staff
need to read it), the masked agent result, the draft and what was sent. Telegram chats are linked to a
party id only; names and phone numbers stay in the source data.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import (JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, create_engine,
                        event)
from sqlalchemy.orm import declarative_base, sessionmaker

from app import settings

Base = declarative_base()
STATUSES = ["New", "Processing", "Pending review", "Manual reply needed", "Approved", "Sending", "Sent",
            "Rejected", "Closed"]
ROLES = ["ops", "supervisor", "admin"]


def now() -> dt.datetime:
    return dt.datetime.now()


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    display_name = Column(String(100))
    email = Column(String(200))
    password_hash = Column(String(200), nullable=False)
    role = Column(String(20), nullable=False)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=now)


class ChatLink(Base):
    __tablename__ = "chat_links"
    chat_id = Column(String(30), primary_key=True)
    party_id = Column(String(20), nullable=False)
    linked_by = Column(String(50))
    linked_at = Column(DateTime, default=now)
    active = Column(Boolean, default=True)


class Ticket(Base):
    __tablename__ = "tickets"
    id = Column(Integer, primary_key=True)
    update_id = Column(Integer, unique=True)          # Telegram update id: a message can never become 2 tickets
    chat_id = Column(String(30), index=True)
    message_text = Column(Text)                       # staff only, never sent to the model unmasked
    received_at = Column(DateTime, default=now)
    status = Column(String(30), default="New", index=True)
    party_id = Column(String(20))
    job_no = Column(String(20))
    assigned_to = Column(Integer, ForeignKey("users.id"))
    supervisor_required = Column(Boolean, default=False)
    reasons = Column(JSON, default=list)
    agent_result = Column(JSON)                       # masked: facts, sources, timeline, timings
    draft_text = Column(Text)
    draft_by = Column(String(40))
    drafted_at = Column(DateTime)
    final_text = Column(Text)
    edited = Column(Boolean, default=False)
    edit_diff = Column(Text)
    approved_by = Column(String(50))
    approved_at = Column(DateTime)
    rejected_by = Column(String(50))
    rejected_at = Column(DateTime)
    reject_reason = Column(Text)
    sent_at = Column(DateTime)
    sent_message_id = Column(String(30))
    send_attempts = Column(Integer, default=0)
    reminder_sent_at = Column(DateTime)
    processing_started_at = Column(DateTime)
    closed_at = Column(DateTime)
    error = Column(Text)


class Audit(Base):
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, default=now, index=True)
    actor = Column(String(50))                        # username, or "system"
    action = Column(String(50))
    ticket_id = Column(Integer, index=True)
    detail = Column(JSON)


class Setting(Base):
    __tablename__ = "settings"
    key = Column(String(50), primary_key=True)
    value = Column(String(200))


engine = create_engine(f"sqlite:///{settings.APP_DB}", connect_args={"check_same_thread": False, "timeout": 30})


@event.listens_for(engine, "connect")
def _sqlite_pragmas(conn, _):
    cur = conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")            # API and worker can read/write at the same time
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


Session = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    settings.APP_DB.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)


def audit(session, actor: str, action: str, ticket_id: int | None = None, **detail) -> None:
    session.add(Audit(actor=actor, action=action, ticket_id=ticket_id, detail=detail))


def get_setting(session, key: str, default: str | None = None) -> str | None:
    s = session.get(Setting, key)
    return s.value if s else default


def set_setting(session, key: str, value: str) -> None:
    s = session.get(Setting, key)
    if s:
        s.value = value
    else:
        session.add(Setting(key=key, value=value))
