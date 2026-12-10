"""Run the agent on the sample customer messages (or one message) and print a short result.

Usage (from backend/):  python -m app.agent.try_messages            # all sample messages
                        python -m app.agent.try_messages --chat 700100037 --text "Why is EX260094 held?"
Set LLM_MODEL=fallback to run without a model.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3

from app import settings
from app.agent.graph import Agent


def load_links() -> dict[str, str]:
    con = sqlite3.connect(f"file:{settings.SHIPMENTS_DB}?mode=ro", uri=True)
    return {str(c): p for c, p in con.execute("select chat_id, party_id from telegram_contacts")}


def show(msg_id: str, text: str, r: dict) -> None:
    print(f"\n=== {msg_id}: {text}")
    print(f"  status: {r.get('status')}  job: {r.get('job_no')}  cause: {r.get('facts', {}).get('cause_code')}  "
          f"supervisor: {r.get('supervisor_required')}  by: {r.get('draft_by', '-')}  {r['total_ms']} ms")
    for x in r.get("reasons", []):
        print(f"  reason: {x}")
    if r.get("draft"):
        print(f"  DRAFT: {r['draft']['reply']}")
        for st in r["draft"].get("statements", []):
            print(f"    - {st['text'][:90]}  <- {st['sources']}")
        cites = {k: v.get('citation') or v.get('ref') for k, v in r['sources'].items() if k[0] in 'PCE'}
        print(f"  sources: {json.dumps(cites, ensure_ascii=False)[:400]}")
    if r.get("validation_errors"):
        print(f"  validation: {r['validation_errors']}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chat")
    ap.add_argument("--text")
    a = ap.parse_args()
    agent = Agent(load_links())
    if a.text:
        show("message", a.text, agent.run(a.chat, a.text))
        return
    for row in csv.DictReader(open(settings.ROOT.parent / "Capstone2_student" / "company_files" / "sample_messages.csv",
                                   encoding="utf-8")):
        show(row["msg_id"], row["text"], agent.run(row["chat_id"], row["text"]))


if __name__ == "__main__":
    main()
