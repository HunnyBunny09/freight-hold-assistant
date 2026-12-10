"""Step 7: build the masked RAG index over procedures and closed cases.

Writes <work>/index/chunks.jsonl (masked text + citation metadata), embeddings.npy, meta.json.
Embeddings are computed LOCALLY (fastembed + ONNX, multilingual model): no text leaves the machine.
Usage: python -m pipeline.build_rag_index [--data-dir ..] [--work-dir ./data] [--models ./data/models]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.known_values import build_lists  # noqa: E402
from app.privacy import Masker, Vault  # noqa: E402
from app.rag.chunking import case_chunks, procedure_chunks  # noqa: E402
from app.rag.search import MODEL_NAME  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.getenv("DATA_DIR", "../Capstone2_student"))
    ap.add_argument("--work-dir", default=os.getenv("WORK_DIR", "./data"))
    ap.add_argument("--db", default=None)
    ap.add_argument("--vault", default=None)
    ap.add_argument("--models", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    work = Path(a.work_dir)
    comp = Path(a.data_dir) / "company_files"
    src = sqlite3.connect(a.db or work / "shipments.db")
    known, allow, regnos = build_lists(src)
    masker = Masker(Vault(a.vault or work / "vault.db"), known, allow, allow_numbers=regnos)

    chunks = procedure_chunks(work / "extracted", comp / "procedures" / "PROCEDURE_REGISTER.csv")
    chunks += case_chunks(work / "extracted", comp / "closed_cases" / "CASE_INDEX.csv", masker)
    out = Path(a.out or work / "index")
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "chunks.jsonl", "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    meta = {"built": dt.datetime.now().isoformat(timespec="seconds"), "model": MODEL_NAME,
            "chunks": len(chunks), "procedure_chunks": sum(c["kind"] == "procedure" for c in chunks),
            "searchable_procedure_chunks": sum(c["kind"] == "procedure" and c["searchable"] for c in chunks),
            "case_chunks": sum(c["kind"] == "closed_case" for c in chunks),
            # set on the DEV questions only (rule-level chunks): lowest answerable procedure question 0.542,
            # out-of-scope 0.501 -> 0.52; out-of-scope case similarity 0.477 -> 0.50 (see eval/error_log.md)
            "no_match_threshold_procedure": 0.52, "no_match_threshold_case": 0.50, "default_mode": "semantic",
            "procedure_granularity": "rule"}
    models = Path(a.models or work / "models")
    if models.exists():
        from fastembed import TextEmbedding
        t = time.time()
        model = TextEmbedding(MODEL_NAME, cache_dir=str(models), local_files_only=True)
        vecs = np.array(list(model.embed([c["embed_text"] for c in chunks], batch_size=32)), dtype=np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        np.save(out / "embeddings.npy", vecs)
        meta["embedding_seconds"] = round(time.time() - t, 1)
        meta["dimensions"] = int(vecs.shape[1])
    else:
        print(f"model folder {models} not found: chunks written, embeddings skipped")
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
