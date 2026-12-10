"""Compare retrieval modes on our own questions: keyword (BM25) vs semantic (embeddings) vs hybrid.

Measures per mode:
  hit@1 / hit@3   the expected document + section is the first / in the top 3 procedure results
  superseded      superseded procedure versions returned (must be 0)
  case_relevance  for "how was this handled before" questions: share of top-3 closed cases with that cause
  no_match        out-of-scope questions correctly answered "no matching procedure or case"
Usage: python eval/run_rag_eval.py --index data/index --models data/models [--split dev|test|all]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.rag.search import RagIndex  # noqa: E402


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default=str(root / "data" / "index"))
    ap.add_argument("--models", default=str(root / "data" / "models"))
    ap.add_argument("--split", default="all")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    qs = [json.loads(l) for l in open(root / "eval" / "rag_questions.jsonl")]
    qs = [q for q in qs if a.split == "all" or q["split"] == a.split]
    ix = RagIndex(a.index, a.models)
    thr = ix.meta.get("no_match_threshold_procedure", 0.50)
    report, details = {}, []
    for mode in ("keyword", "semantic", "hybrid"):
        h1 = h3 = n_proc = sup = 0
        case_rel, nm_ok, nm_n = [], 0, 0
        t0 = time.time()
        for q in qs:
            procs = ix.search(q["q"], mode, k=3, kind="procedure")
            sup += sum(1 for p in procs if p["chunk_id"] and "_v" in p["chunk_id"] and not
                       next(c for c in ix.chunks if c["chunk_id"] == p["chunk_id"])["searchable"])
            best_sem = ix.best_similarity(q["q"], "procedure")
            best_case = ix.best_similarity(q["q"], "closed_case")
            if q.get("expect") == "no_match":
                nm_n += 1
                nm_ok += best_sem < thr
                details.append({"mode": mode, "id": q["id"], "no_match_ok": best_sem < thr, "best_procedure": round(best_sem, 3),
                                "best_case": round(best_case, 3)})
                continue
            if "expect_case_cause" in q:
                details.append({"mode": mode, "id": q["id"], "best_case": round(best_case, 3)})
                cases = ix.search(q["q"], mode, k=3, kind="closed_case")
                rel = [q["expect_case_cause"] in (next(c for c in ix.chunks if c["chunk_id"] == x["chunk_id"])["cause_found"] or "").lower()
                       for x in cases]
                case_rel.append(sum(rel) / 3)
                details.append({"mode": mode, "id": q["id"], "cases": [x["case_id"] for x in cases], "relevant": rel})
                continue
            n_proc += 1
            want = {tuple(e) for e in q["expect"]}
            got = [(p["doc_code"], str(p["section"])) for p in procs]   # a rule 4.2 counts for section 4
            h1 += bool(got) and got[0] in want
            h3 += any(g in want for g in got)
            details.append({"mode": mode, "id": q["id"], "lang": q["lang"], "top3": [p["citation"] for p in procs],
                            "hit1": bool(got) and got[0] in want, "hit3": any(g in want for g in got),
                            "best_procedure": round(best_sem, 3), "best_case": round(best_case, 3)})
        report[mode] = {"procedure_questions": n_proc, "hit@1": round(h1 / n_proc, 2), "hit@3": round(h3 / n_proc, 2),
                        "superseded_returned": sup, "case_relevance@3": round(sum(case_rel) / len(case_rel), 2) if case_rel else None,
                        "no_match_correct": f"{nm_ok}/{nm_n}", "seconds": round(time.time() - t0, 2)}
    print(json.dumps({"split": a.split, "questions": len(qs), "no_match_threshold": thr, "results": report}, indent=1))
    for d in details:
        if d["mode"] == "hybrid" or not d.get("hit3", True):
            print(d)
    if a.out:
        Path(a.out).write_text(json.dumps({"report": report, "details": details}, indent=1))


if __name__ == "__main__":
    main()
