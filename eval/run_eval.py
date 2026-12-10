"""Score the evidence engine against the labelled cases.

Usage: python eval/run_eval.py --split dev [--ai-view data/ai_view.db] [--out eval/results_dev.json]
Only run --split test for the final evaluation (the test set is held out while building).
Measures: primary cause, responsible party, evidence recall, D&D total, D&D split by cause,
draft-vs-manual decision, conflict detection on cases with planted traps.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.engine.engine import PARTY, Engine  # noqa: E402

PARTIES = ("CONSIGNEE", "SHIPPER", "CARRIER", "COMPANY", "EXPORTER", "NONE", "UNCONFIRMED", "NOT ENOUGH")


def party_key(p: str) -> str:
    p = (p or "").upper()
    return next((k for k in PARTIES if p.startswith(k)), p.split()[0] if p else "")


def norm_cause(c: str, primary: str) -> str:
    if c.startswith("PORT_STORAGE"):
        return primary
    if c.startswith("UNEXPLAINED") or c.startswith("NOT_ENOUGH"):
        return "NOT_ENOUGH_EVIDENCE"
    return c.split()[0]


def engine_split(r: dict) -> dict:
    out: dict[str, float] = {}
    for c in r["dd"]["containers"]:
        for s in c["split"]:
            out[s["cause"]] = out.get(s["cause"], 0) + s["amount"]
    for s in r["dd"]["storage"]:
        out[s["cause"]] = out.get(s["cause"], 0) + s["amount"]
    return {k: round(v, 2) for k, v in out.items()}


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--ai-view", default=str(root / "data" / "ai_view.db"))
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    cases = [json.loads(l) for l in open(root / "eval" / f"cases_{a.split}.jsonl")]
    eng = Engine(a.ai_view)
    rows, t0 = [], time.time()
    for c in cases:
        r = eng.analyse(c["job_no"]).to_dict()
        label_split: dict[str, float] = {}
        for s in c["dd"]["split"]:
            k = norm_cause(s["cause"], c["primary_cause"])
            label_split[k] = round(label_split.get(k, 0) + s["amount_myr"], 2)
        got_split = engine_split(r)
        ev_ids = {e["ref"] for e in r["evidence"] if e["kind"] == "email"}
        want = c["evidence_emails"]
        trap = any(re.search(r"misfiled|another job|unsupported|tracker says|NOT responsible", t, re.I) for t in c["traps"])
        rows.append({
            "job_no": c["job_no"], "label": c["primary_cause"], "got": r["primary_cause"],
            "cause_ok": r["primary_cause"] == c["primary_cause"],
            "party_ok": party_key(r["responsible_party"]) == party_key(c["responsible_party"]),
            "evidence_recall": round(len(ev_ids & set(want)) / len(want), 2) if want else None,
            "dd_total_ok": abs(r["dd"]["total_myr"] - c["dd"]["total_myr"]) < 0.01,
            "dd_split_ok": all(abs(got_split.get(k, 0) - v) < 0.02 for k, v in label_split.items())
                           and set(got_split) <= set(label_split) | {k for k, v in got_split.items() if v == 0},
            "mode_ok": r["decision"] == c["mode"],
            "trap_flagged": (bool(r["conflicts"]) if trap else None),
            "got_split": got_split, "label_split": label_split,
            "decision": r["decision"], "reasons": r["decision_reasons"], "conflicts": len(r["conflicts"]),
        })
    n = len(rows)
    rate = lambda k: round(sum(1 for x in rows if x[k]) / len([x for x in rows if x[k] is not None]), 3)  # noqa: E731
    evr = [x["evidence_recall"] for x in rows if x["evidence_recall"] is not None]
    summary = {"split": a.split, "cases": n, "engine_seconds": round(time.time() - t0, 2),
               "primary_cause_accuracy": rate("cause_ok"), "party_accuracy": rate("party_ok"),
               "evidence_recall_mean": round(sum(evr) / len(evr), 3), "dd_total_accuracy": rate("dd_total_ok"),
               "dd_split_accuracy": rate("dd_split_ok"), "draft_vs_manual_accuracy": rate("mode_ok"),
               "trap_flag_rate": rate("trap_flagged")}
    print(json.dumps(summary, indent=1))
    for x in rows:
        bad = [k for k in ("cause_ok", "party_ok", "dd_total_ok", "dd_split_ok", "mode_ok") if not x[k]]
        if bad or (x["evidence_recall"] is not None and x["evidence_recall"] < 1) or x["trap_flagged"] is False:
            print(f"- {x['job_no']}: label={x['label']} got={x['got']} failed={bad} evidence={x['evidence_recall']} "
                  f"trap_flagged={x['trap_flagged']}\n    label_split={x['label_split']}\n    got_split={x['got_split']}")
    if a.out:
        Path(a.out).write_text(json.dumps({"summary": summary, "cases": rows}, indent=1))


if __name__ == "__main__":
    main()
