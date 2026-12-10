"""Sign-in and role checks. Authority is enforced HERE, on the server, for every request:
hiding a button in the screen is never the protection."""
from __future__ import annotations

import datetime as dt

import bcrypt
import jwt
from fastapi import Cookie, Depends, HTTPException, status

from app import settings
from app.api.db import Session, User

COOKIE = "fha_session"


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def check_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def _secret() -> str:
    if not settings.JWT_SECRET or len(settings.JWT_SECRET) < 24 or "change-me" in settings.JWT_SECRET:
        raise RuntimeError("JWT_SECRET is missing or weak: set a long random value in .env")
    return settings.JWT_SECRET


def make_token(user: User) -> str:
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=settings.SESSION_HOURS)
    return jwt.encode({"sub": str(user.id), "role": user.role, "exp": exp}, _secret(), algorithm="HS256")


def current_user(fha_session: str | None = Cookie(default=None)) -> User:
    if not fha_session:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in")
    try:
        data = jwt.decode(fha_session, _secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session expired or invalid")
    with Session() as s:
        u = s.get(User, int(data["sub"]))
        if not u or not u.active:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user disabled")
        if u.role != data["role"]:                        # role changed since sign-in: sign in again
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "role changed, sign in again")
        return u


def require_roles(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"role '{user.role}' may not do this")
        return user
    return dep
