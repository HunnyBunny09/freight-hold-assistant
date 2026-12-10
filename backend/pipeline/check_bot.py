"""Checks the Telegram settings WITHOUT printing the token.
Run from the backend folder:  python -m pipeline.check_bot"""
from urllib.parse import urlparse

from app import settings
from app.api.telegram_client import Telegram, TelegramError

host = urlparse(settings.TELEGRAM_API_BASE).netloc
print(f"Telegram server in use : {host}")
print(f"Token set              : {'yes' if settings.TELEGRAM_BOT_TOKEN else 'NO'}")
if host.startswith("127.0.0.1") or host.startswith("localhost"):
    print("-> This is the SIMULATOR, not real Telegram. Set TELEGRAM_API_BASE=https://api.telegram.org in .env")
else:
    try:
        me = Telegram()._call("getMe", {})
        print(f"Bot connected          : yes (@{me.get('username')})")
    except TelegramError as e:
        print(f"Bot connected          : NO ({e})")
