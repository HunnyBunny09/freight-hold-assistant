"""Search procedures and closed cases: semantic (embeddings), keyword (BM25) or hybrid.

Rules applied to every search:
* superseded procedure versions are never returned (only `searchable` chunks);
* procedures and closed cases are ranked separately, so a case can never outrank or replace a rule;
* if the best score is under a threshold, the answer is "no matching procedure or case".
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
# Malay <-> English shipping words, so keyword search is not unfairly weak on Malay questions
SYNONYMS = {"kontena": "container", "tahan": "held hold", "kastam": "customs", "permit": "permit approval",
            "lesen": "licence permit", "dokumen": "documents", "bayar": "pay payment", "cukai": "duty tax",
            "lambat": "delay late", "kapal": "vessel", "gudang": "warehouse", "lori": "haulier trailer",
            "caj": "charge charges", "kosong": "empty"}
TOKEN_RE = re.compile(r"[a-z0-9]+")
# a closed case is history: show it alone only when the question asks about the past
HISTORY_RE = re.compile(r"\b(before|previous(ly)?|past|history|last time|similar case|cases?|"
                        r"sebelum|pernah|dulu|kes)\b", re.I)


def tokens(text: str) -> list[str]:
    out = []
    for t in TOKEN_RE.findall(text.lower()):
        out.append(t)
        out += SYNONYMS.get(t, "").split()
    return out


class RagIndex:
    def __init__(self, index_dir: str | Path, model_dir: str | Path | None = None):
        d = Path(index_dir)
        self.chunks = [json.loads(l) for l in open(d / "chunks.jsonl", encoding="utf-8")]
        self.meta = json.loads((d / "meta.json").read_text())
        emb = d / "embeddings.npy"
        self.emb = np.load(emb) if emb.exists() else None
        self.bm25 = BM25Okapi([tokens(c["embed_text"]) for c in self.chunks])
        self.model_dir = model_dir
        self._model = None

    def _embed_query(self, q: str) -> np.ndarray:
        if self._model is None:
            from fastembed import TextEmbedding
            self._model = TextEmbedding(MODEL_NAME, cache_dir=str(self.model_dir), local_files_only=True)
        v = np.array(list(self._model.embed([q]))[0], dtype=np.float32)
        return v / np.linalg.norm(v)

    def _allowed(self, kind: str | None) -> np.ndarray:
        return np.array([c["searchable"] and (kind is None or c["kind"] == kind) for c in self.chunks])

    def scores(self, q: str, mode: str) -> np.ndarray:
        if mode == "keyword":
            s = np.array(self.bm25.get_scores(tokens(q)))
            return s / (s.max() or 1.0)
        sem = self.emb @ self._embed_query(q)
        if mode == "semantic":
            return sem
        # hybrid: reciprocal rank fusion of both rankings
        kw = np.array(self.bm25.get_scores(tokens(q)))
        r_sem = np.argsort(np.argsort(-sem))
        r_kw = np.argsort(np.argsort(-kw))
        return 1 / (60 + r_sem) + 1 / (60 + r_kw)

    def search(self, q: str, mode: str = "semantic", k: int = 3, kind: str | None = None) -> list[dict]:
        s = self.scores(q, mode)
        s = np.where(self._allowed(kind), s, -np.inf)
        order = np.argsort(-s)[:k]
        return [{"score": float(s[i]), **{f: self.chunks[i].get(f) for f in (
            "chunk_id", "kind", "citation", "link", "doc_code", "version", "section", "section_title", "page",
            "case_id", "quality_flags", "text")}} for i in order if np.isfinite(s[i])]

    def best_similarity(self, q: str, kind: str) -> float:
        sem = self.emb @ self._embed_query(q)
        return float(np.where(self._allowed(kind), sem, -1.0).max())

    def answer_sources(self, q: str, mode: str = "semantic") -> dict:
        """Top rules and top closed cases. "No match" is decided separately for procedures and for
        cases (long case texts are vaguely similar to almost anything, so one shared threshold fails)."""
        tp = self.meta.get("no_match_threshold_procedure", 0.50)
        tc = self.meta.get("no_match_threshold_case", 0.50)
        bp, bc = self.best_similarity(q, "procedure"), self.best_similarity(q, "closed_case")
        procs = self.search(q, mode, k=3, kind="procedure") if bp >= tp else []
        asks_history = bool(HISTORY_RE.search(q))
        cases = self.search(q, mode, k=3, kind="closed_case") if bc >= tc and (procs or asks_history) else []
        return {"query": q, "no_match": not procs and not cases,
                "best_similarity": {"procedure": round(bp, 3), "closed_case": round(bc, 3)},
                "procedures": procs, "closed_cases": cases}
