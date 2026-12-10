"""Download the local multilingual embedding model once (about 220 MB) into data/models.

Run from the repository folder:  python backend/pipeline/download_model.py
After this, search runs fully offline: no text leaves the machine.
"""
from pathlib import Path

from fastembed import TextEmbedding

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
target = Path(__file__).resolve().parents[2] / "data" / "models"
target.mkdir(parents=True, exist_ok=True)
print(f"Downloading {MODEL} into {target} ...")
model = TextEmbedding(MODEL, cache_dir=str(target))
vector = list(model.embed(["ujian test"]))[0]
print(f"OK: model works, vector length = {len(vector)} (expected 384)")
