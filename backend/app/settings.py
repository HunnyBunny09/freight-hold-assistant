"""Settings from environment variables (and a .env file if present). No secrets in code."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


def get(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)


DATA = Path(get("WORK_DIR", str(ROOT / "data")))
if not DATA.is_absolute():
    DATA = (ROOT / DATA).resolve()
SHIPMENTS_DB = Path(get("SHIPMENTS_DB", str(DATA / "shipments.db")))
AI_VIEW_DB = Path(get("AI_VIEW_DB", str(DATA / "ai_view.db")))
VAULT_DB = Path(get("VAULT_DB", str(DATA / "vault.db")))
INDEX_DIR = Path(get("INDEX_DIR", str(DATA / "index")))
MODELS_DIR = Path(get("MODELS_DIR", str(DATA / "models")))
LOG_DIR = Path(get("LOG_DIR", str(ROOT / "logs")))
PROMPTS_DIR = ROOT / "prompts"
LLM_MODEL = get("LLM_MODEL", "openai/gpt-4o-mini")           # "fallback" = no model, rules only
# how much hidden "thinking" a reasoning model may do: none | low | medium | high ... ; empty = the model's own default
LLM_REASONING_EFFORT = get("LLM_REASONING_EFFORT", "none").strip().lower()   # chosen from measurements: eval/final_report.md 4b
LLM_TIMEOUT = float(get("LLM_TIMEOUT_SECONDS", "30"))
LLM_MAX_RETRIES = int(get("LLM_MAX_RETRIES", "2"))
TODAY = get("TODAY", "2026-11-20")
APP_DB = Path(get("APP_DB", str(DATA / "app.db")))
JWT_SECRET = get("JWT_SECRET", "")
SESSION_HOURS = float(get("SESSION_HOURS", "8"))
TELEGRAM_API_BASE = get("TELEGRAM_API_BASE", "http://127.0.0.1:8082").rstrip("/")
TELEGRAM_BOT_TOKEN = get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_POLL_SECONDS = float(get("TELEGRAM_POLL_SECONDS", "3"))
SMTP_HOST = get("SMTP_HOST", "127.0.0.1")
SMTP_PORT = int(get("SMTP_PORT", "1026"))
SMTP_FROM = get("SMTP_FROM", "assistant@selatbestari.example")
REVIEW_REMINDER_MINUTES = float(get("REVIEW_REMINDER_MINUTES", "120"))
APP_BASE_URL = get("APP_BASE_URL", "http://127.0.0.1:3000")
AGENT_WORKERS = int(get("AGENT_WORKERS", "1"))          # agent runs at the same time (protects model rate limits)
PROCESSING_STALE_MINUTES = float(get("PROCESSING_STALE_MINUTES", "10"))   # after a crash, tickets stuck in Processing restart after this long
RUN_WORKER = get("RUN_WORKER", "1") == "1"
DATA_DIR = Path(get("DATA_DIR", str(ROOT.parent / "Capstone2_student")))
if not DATA_DIR.is_absolute():
    DATA_DIR = (ROOT / DATA_DIR).resolve()
