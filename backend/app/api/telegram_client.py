"""Telegram Bot API client. The base address is a setting, so the same code runs against the
course simulator (http://127.0.0.1:8082) or real Telegram (https://api.telegram.org)."""
from __future__ import annotations

import httpx

from app import settings


class TelegramError(Exception):
    pass


class TelegramUncertain(TelegramError):
    """The request may have reached Telegram (timeout or connection lost after sending). For sendMessage this
    means the customer MAY already have the message, so it must not be sent again automatically."""


class Telegram:
    def __init__(self, base: str | None = None, token: str | None = None, timeout: float = 15):
        token = token if token is not None else settings.TELEGRAM_BOT_TOKEN
        if not token:
            raise TelegramError("TELEGRAM_BOT_TOKEN is not set (any value works for the simulator)")
        self.url = f"{(base or settings.TELEGRAM_API_BASE).rstrip('/')}/bot{token}"
        self.timeout = timeout

    def _call(self, method: str, payload: dict) -> dict:
        try:
            r = httpx.post(f"{self.url}/{method}", json=payload, timeout=self.timeout)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:     # never reached Telegram: safe to retry
            raise TelegramError(f"{method} failed: {type(e).__name__}")
        except Exception as e:                      # never log the URL: it contains the token
            raise TelegramUncertain(f"{method} result unknown: {type(e).__name__}")
        try:
            data = r.json()
        except Exception as e:
            raise TelegramUncertain(f"{method} result unknown: unreadable answer")
        if not data.get("ok"):
            raise TelegramError(f"{method} refused: {data.get('description', 'no description')}")
        return data["result"]

    def get_updates(self, offset: int | None) -> list[dict]:
        payload = {"timeout": 0, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        return self._call("getUpdates", payload)

    def send_message(self, chat_id: str, text: str) -> dict:
        return self._call("sendMessage", {"chat_id": chat_id, "text": text})

    def delete_webhook(self) -> None:
        self._call("deleteWebhook", {})
