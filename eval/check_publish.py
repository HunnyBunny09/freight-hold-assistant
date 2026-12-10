"""Pre-publication check. Run on YOUR computer from the repository folder, after `git add .` and before `git commit`:

    python eval/check_publish.py

It reads the secret values in .env (keys, tokens, secrets, passwords), then searches every file git is about to commit for those exact
values and for key-, token-, phone- and identity-number-shaped strings. It prints only file names and COUNTS, never a secret value.
Exit code 0 = nothing found. Placeholders in .env.example are fine.
"""
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
secrets = {}
env = root / ".env"
if env.exists():
    for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            if any(w in k.upper() for w in ("KEY", "TOKEN", "SECRET", "PASSWORD")) and len(v) >= 8:
                secrets[k] = v
files = subprocess.run(["git", "ls-files", "--cached"], cwd=root, capture_output=True, text=True).stdout.split("\n")
files = [f for f in files if f]
shapes = {"openai-style key": re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
          "telegram-style token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b"),
          "Malaysian phone": re.compile(r"(?<!\d)(\+?60|0)1[0-9][- ]?\d{3,4}[- ]?\d{4}(?!\d)"),
          "identity number": re.compile(r"(?<!\d)\d{6}-\d{2}-\d{4}(?!\d)")}
bad = 0
print(f"{len(files)} files staged; {len(secrets)} secret settings read from .env (values are not printed)")
bad_names = [f for f in files if re.search(r"(^|/)\.env$|\.db$|\.db-|\.pdf$|\.eml$|\.xlsx?$|\.csv$|vault|logs/raw|logs/llm", f)]
print("data-like file names staged:", bad_names or "none"); bad += len(bad_names)
for f in files:
    try:
        text = (root / f).read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for k, v in secrets.items():
        if v in text:
            print(f"SECRET {k} found in {f}"); bad += 1
    for name, p in shapes.items():
        n = len(p.findall(text))
        if n:
            print(f"{name}: {n} in {f}"); bad += n
print("RESULT:", "PASS, nothing found" if not bad else f"STOP: {bad} finding(s), fix before committing")
sys.exit(1 if bad else 0)
