"""Admin command line.

python -m app.api.manage create-user --username alia --role ops --name "Alia (Ops)" --email alia@selatbestari.example
python -m app.api.manage reset-password --username ops1      # asks for a new password (not shown, not stored in plain text)
python -m app.api.manage seed-demo          # demo staff accounts; passwords printed ONCE, not stored in plain text
python -m app.api.manage link-test-chats    # link the simulator's test chats (chat id -> party id only)
"""
from __future__ import annotations

import argparse
import csv
import getpass
import secrets

from sqlalchemy import select

from app import settings
from app.api.auth import hash_password
from app.api.db import ChatLink, Session, User, audit, init_db

DEMO = [("ops1", "ops", "Ops Executive 1", "ops1@selatbestari.example"),
        ("ops2", "ops", "Ops Executive 2", "ops2@selatbestari.example"),
        ("supervisor1", "supervisor", "Supervisor", "supervisor@selatbestari.example"),
        ("admin1", "admin", "Administrator", "admin@selatbestari.example")]


def create(username, role, name=None, email=None, password=None) -> str | None:
    with Session() as s:
        if s.scalars(select(User).where(User.username == username)).first():
            return None
        password = password or secrets.token_urlsafe(9)
        s.add(User(username=username, role=role, display_name=name, email=email, password_hash=hash_password(password)))
        audit(s, "cli", "user_created", None, user=username, role=role)
        s.commit()
        return password


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("--username", required=True)
    c.add_argument("--role", required=True, choices=["ops", "supervisor", "admin"])
    c.add_argument("--name")
    c.add_argument("--email")
    rp = sub.add_parser("reset-password")
    rp.add_argument("--username", required=True)
    sub.add_parser("seed-demo")
    sub.add_parser("link-test-chats")
    a = ap.parse_args()
    init_db()
    if a.cmd == "create-user":
        pw = getpass.getpass("Password (min 10 characters): ")
        if len(pw) < 10:
            raise SystemExit("password too short")
        print("created" if create(a.username, a.role, a.name, a.email, pw) else "username exists")
    elif a.cmd == "reset-password":
        pw = getpass.getpass("New password (min 10 characters): ")
        if len(pw) < 10:
            raise SystemExit("password too short")
        with Session() as s:
            u = s.scalars(select(User).where(User.username == a.username)).first()
            if not u:
                raise SystemExit("no such user")
            u.password_hash = hash_password(pw)
            audit(s, "cli", "password_reset", None, user=a.username)
            s.commit()
        print("password changed")
    elif a.cmd == "seed-demo":
        for u, r, n, e in DEMO:
            pw = create(u, r, n, e)
            print(f"{u:12} {r:10} " + (f"password: {pw}   (shown once; store it in your password manager)" if pw else "already exists"))
    elif a.cmd == "link-test-chats":
        path = settings.DATA_DIR / "company_files" / "telegram_contacts.csv"
        n = 0
        with Session() as s:
            for row in csv.DictReader(open(path, encoding="utf-8")):
                if not s.get(ChatLink, row["chat_id"]):
                    s.add(ChatLink(chat_id=row["chat_id"], party_id=row["party_id"], linked_by="cli"))
                    n += 1
            audit(s, "cli", "chat_links_imported", None, count=n, note="chat id -> party id only")
            s.commit()
        print(f"linked {n} test chats (only chat id and party id are stored)")


if __name__ == "__main__":
    main()
