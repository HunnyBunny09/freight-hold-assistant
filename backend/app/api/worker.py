"""Background worker: four small loops in threads.

intake   - poll Telegram every TELEGRAM_POLL_SECONDS and store new messages as tickets
agent    - process 'New' tickets, AGENT_WORKERS at a time (queue: protects the model's rate limits)
sender   - send replies a person has approved
reminder - one email per draft waiting longer than REVIEW_REMINDER_MINUTES
Each loop catches its own errors, so one failing part (e.g. Telegram down) does not stop the others.
"""
from __future__ import annotations

import logging
import threading
import time

from app import settings
from app.api import service
from app.api.telegram_client import Telegram, TelegramError

log = logging.getLogger("worker")


class Worker:
    def __init__(self, agent_factory, telegram: Telegram | None = None):
        self.agent_factory = agent_factory
        self.tg = telegram
        self.stop = threading.Event()
        self.threads: list[threading.Thread] = []
        self.health: dict[str, str] = {}

    def _loop(self, name: str, fn, every: float):
        while not self.stop.is_set():
            try:
                fn()
                self.health[name] = f"ok {time.strftime('%H:%M:%S')}"
            except TelegramError as e:
                self.health[name] = f"telegram unavailable: {e}"
            except Exception as e:                      # keep running; details in the log, no message text
                log.exception("%s loop error", name)
                self.health[name] = f"error {type(e).__name__}"
            self.stop.wait(every)

    def _agent_loop(self):
        agent = self.agent_factory()
        while not self.stop.is_set():
            from app.api.db import Session
            with Session() as s:
                t = service.claim_new(s)
            if t is None:
                self.stop.wait(1.0)
                continue
            service.process_ticket(agent, t.id)
            self.health["agent"] = f"ok {time.strftime('%H:%M:%S')}"

    def start(self):
        service.recover_after_restart()
        if self.tg is None:
            try:
                self.tg = Telegram()
            except TelegramError as e:
                log.warning("Telegram not configured: %s", e)
        if self.tg:
            try:
                self.tg.delete_webhook()                # polling and a webhook cannot both be active
            except TelegramError:
                pass
            self.threads.append(threading.Thread(target=self._loop, args=("intake", lambda: service.intake(self.tg),
                                                                           settings.TELEGRAM_POLL_SECONDS), daemon=True))
            self.threads.append(threading.Thread(target=self._loop, args=("sender", lambda: service.send_approved(self.tg), 2.0),
                                                 daemon=True))
        for _ in range(max(1, settings.AGENT_WORKERS)):
            self.threads.append(threading.Thread(target=self._agent_loop, daemon=True))
        self.threads.append(threading.Thread(target=self._loop, args=("reminder", service.send_reminders, 30.0), daemon=True))
        for t in self.threads:
            t.start()

    def shutdown(self):
        self.stop.set()
