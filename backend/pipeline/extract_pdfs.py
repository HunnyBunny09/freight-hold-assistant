"""Step 2: extract text from every PDF once and cache it as JSON.

For each page:
  1. try the PDF text layer (pdftotext);
  2. if empty, OCR it with Tesseract: detect rotation (OSD), rotate, OCR,
     and retry with image clean-up if confidence is low;
  3. classify the page (B/L, invoice, K1 ... ID card) and pull out job/B/L/container ids.
Pages are then grouped into documents, so a bundle (several documents in one PDF) is split.

Output: <WORK_DIR>/extracted/<source>/<file>.json and a manifest.jsonl.
The text here is NOT masked yet. It never leaves this machine and is git-ignored;
masking happens in the privacy gateway before anything reaches a model or an index.

Needs Poppler (pdftotext, pdfinfo, pdftoppm) and Tesseract on PATH.
Usage: python -m pipeline.extract_pdfs [--data-dir ../Capstone2_student] [--work-dir ./data]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from multiprocessing import Pool

# Tesseract 4 multithreading (OpenMP) is ~20x slower on small CPUs; we parallelise by process instead.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
from pathlib import Path

import pytesseract
from pdf2image import convert_from_path
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ids import find_all_ids  # noqa: E402

SOURCES = {
    "documents": "exports/documents",
    "procedures": "company_files/procedures",
    "closed_cases": "company_files/closed_cases",
}
MIN_TEXT_CHARS = 30      # fewer real characters than this -> treat page as an image
GOOD_CONFIDENCE = 80     # mean OCR confidence at or above this -> accept as-is
LOW_CONFIDENCE = 70      # below this -> also retry with image clean-up
OCR_DPI = 300

# Page title -> document type. Checked against the first lines of the page, in this order.
# Patterns tolerate common OCR slips in titles (FORM Kl / PORM Ki, COMMERCEAL IN OICE, PACRING LIST).
DOC_TYPES = [
    ("ID_CARD", r"IDENTITY CARD|KAD PENGENALAN|MYKAD"),
    ("K1", r"[FP]ORM\s*K[1LI!|]\b|BORANG\s*K1"),
    ("K2", r"[FP]ORM\s*K2\b|BORANG\s*K2"),
    ("BL", r"BILL OF LADING|NON-NEGOTIABLE COPY"),
    ("PL", r"PA[CG][KR]ING\s*LI[S5]T"),          # before INV: packing lists mention "INVOICE REF."
    ("INV", r"COMM?ERC[IE]A[L1]\s*IN\s*V?OICE|\bINVOICE\b"),
    ("DO", r"DELIVERY ORDER"),
    ("PERMIT", r"PERMIT|LICEN[CS]E|APPROVAL|CERTIFICATE"),
    ("NOTICE", r"NOTICE|NOTIS|ADVICE"),
]
SIGNATURE_RE = re.compile(r"SIGNATURE|SIGNED|TANDATANGAN|T/TANGAN", re.I)


def page_count(pdf: Path) -> int:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    return int(m.group(1)) if m else 0


def text_layer(pdf: Path, page: int) -> str:
    return subprocess.run(["pdftotext", "-layout", "-f", str(page), "-l", str(page), str(pdf), "-"],
                          capture_output=True, text=True, errors="replace").stdout


def _ocr_image(img: Image.Image) -> tuple[str, float]:
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    confs = [float(c) for c, w in zip(data["conf"], data["text"]) if w.strip() and float(c) >= 0]
    text = pytesseract.image_to_string(img)
    return text, (sum(confs) / len(confs) if confs else 0.0)


def ocr_page(pdf: Path, page: int) -> dict:
    """OCR one page. Rotation is chosen by OCR confidence, not by Tesseract's OSD alone,
    because OSD guesses wrongly on sparse pages (seen: a correct page reported as 180 degrees)."""
    img = ImageOps.grayscale(convert_from_path(str(pdf), dpi=OCR_DPI,
                                               first_page=page, last_page=page)[0])
    text, conf = _ocr_image(img)
    rotation, method = 0, "ocr"
    if conf < GOOD_CONFIDENCE:  # maybe rotated or poor quality: try the other orientations
        for angle in (90, 180, 270):
            t, c = _ocr_image(img.rotate(-angle, expand=True))
            if c > conf + 5:  # clearly better
                text, conf, rotation = t, c, angle
    if conf < LOW_CONFIDENCE:  # poor scan: boost contrast and binarise, keep the better result
        base = img.rotate(-rotation, expand=True) if rotation else img
        clean = ImageOps.autocontrast(base).point(lambda p: 255 if p > 150 else 0)
        t, c = _ocr_image(clean)
        if c > conf:
            text, conf, method = t, c, "ocr_cleaned"
    return {"text": text, "method": method, "ocr_confidence": round(conf, 1), "rotation": rotation}


def classify(text: str, fallback: str | None) -> tuple[str, bool]:
    """Return (doc_type, has_title). Looks only at the top of the page, where the title is."""
    head = "\n".join([l for l in text.splitlines() if l.strip()][:6]).upper()
    for doc_type, pattern in DOC_TYPES:
        if re.search(pattern, head):
            return doc_type, True
    return (fallback or "OTHER"), False


def process_pdf(args: tuple[str, str, str]) -> dict:
    source, pdf_str, out_dir = args
    pdf = Path(pdf_str)
    prefix = pdf.name.split("_")[0].upper()
    fallback = prefix if prefix in {"BL", "INV", "PL", "K1", "K2", "DO", "PERMIT"} else None
    pages = []
    for n in range(1, page_count(pdf) + 1):
        raw = text_layer(pdf, n)
        if len(re.sub(r"\s", "", raw)) >= MIN_TEXT_CHARS:
            page = {"text": raw, "method": "text_layer", "ocr_confidence": None, "rotation": 0}
        else:
            page = ocr_page(pdf, n)
        doc_type, has_title = classify(page["text"], fallback if source == "documents" else None)
        page.update({
            "page": n,
            "doc_type": doc_type if source == "documents" else source.upper(),
            "has_title": has_title,
            "ids": find_all_ids(page["text"]),
            "flags": {
                "id_card": doc_type == "ID_CARD",
                "signature": bool(SIGNATURE_RE.search(page["text"])),
            },
        })
        pages.append(page)

    # Split bundles: a page with its own title starts a new document; untitled pages continue it.
    documents, current = [], None
    for p in pages:
        # procedures and closed cases are one document each; shipment PDFs may be bundles
        starts_new = current is None or (source == "documents" and p["has_title"])
        if starts_new:
            current = {"doc_index": len(documents) + 1, "doc_type": p["doc_type"], "pages": []}
            documents.append(current)
        current["pages"].append(p["page"])
    for d in documents:
        ps = [p for p in pages if p["page"] in d["pages"]]
        merged = "\n".join(p["text"] for p in ps)
        d["ids"] = find_all_ids(merged)
        d["never_send_to_model"] = any(p["flags"]["id_card"] for p in ps)

    result = {
        "source": source, "file": pdf.name, "page_count": len(pages),
        "is_bundle": len(documents) > 1, "documents": documents, "pages": pages,
    }
    target = Path(out_dir) / source / (pdf.stem + ".json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return {k: result[k] for k in ("source", "file", "page_count", "is_bundle")} | {
        "doc_types": [d["doc_type"] for d in documents],
        "methods": sorted({p["method"] for p in pages}),
        "min_ocr_conf": min([p["ocr_confidence"] for p in pages if p["ocr_confidence"] is not None],
                            default=None),
        "rotated_pages": [p["page"] for p in pages if p["rotation"]],
        "never_send_to_model": any(d["never_send_to_model"] for d in documents),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.getenv("DATA_DIR", "../Capstone2_student"))
    ap.add_argument("--work-dir", default=os.getenv("WORK_DIR", "./data"))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--force", action="store_true", help="re-extract files already done")
    ap.add_argument("--only", nargs="*", default=None, help="re-extract only these PDF file names")
    args = ap.parse_args()

    out_dir = Path(args.work_dir) / "extracted"
    jobs = []
    for source, rel in SOURCES.items():
        for pdf in sorted((Path(args.data_dir) / rel).glob("*.pdf")):
            if args.only is not None:
                if pdf.name in args.only:
                    jobs.append((source, str(pdf), str(out_dir)))
            elif args.force or not (out_dir / source / (pdf.stem + ".json")).exists():
                jobs.append((source, str(pdf), str(out_dir)))
    print(f"{len(jobs)} PDFs to process with {args.workers} workers", flush=True)

    start = time.time()
    manifest_path = out_dir / "manifest.jsonl"
    out_dir.mkdir(parents=True, exist_ok=True)
    with Pool(args.workers) as pool, open(manifest_path, "a", encoding="utf-8") as mf:
        for i, row in enumerate(pool.imap_unordered(process_pdf, jobs), 1):
            mf.write(json.dumps(row) + "\n")
            mf.flush()
            if i % 25 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)} done, {time.time() - start:.0f}s", flush=True)


if __name__ == "__main__":
    main()
