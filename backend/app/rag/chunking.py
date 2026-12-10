"""Cut procedures and closed cases into citable pieces.

Procedures: one chunk per numbered section ("3. Actions: unpaid duty" + its 3.1, 3.2 ...), with the
page it starts on, so every citation is document + section + page. Version and status come from
PROCEDURE_REGISTER.csv; superseded versions are kept (for audit) but flagged `searchable=False`.

Closed cases: one chunk per case, MASKED before indexing (privacy gateway), labelled as history,
and quality-flagged: incomplete notes, self-contradicting records, and bad practice that must not be
copied (the sentence is wrapped in [BAD PRACTICE - DO NOT COPY: ...]).
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

HEADER_RE = re.compile(r"^Selat Bestari Logistics \|.*$")
FOOTER_RE = re.compile(r"^Fictional document.*?Page (\d+) of \d+\s*$")
SECTION_RE = re.compile(r"^\s*(\d{1,2})\.\s+([A-Z][^\n]{2,80})$")
BAD_PRACTICE_RE = re.compile(r"Handler (?:agreed|told|forwarded|promised|estimated|used|advanced|gave|sent)[^.]*\.")
LESSON_RE = re.compile(r"Supervisor note: do not repeat\.\s*[^.]*(?:\([A-Z]+-\d+\))?\.?")


def _pages(extracted_json: Path) -> list[tuple[int, list[str]]]:
    r = json.loads(extracted_json.read_text(encoding="utf-8"))
    out = []
    for p in r["pages"]:
        lines = [l.rstrip() for l in p["text"].splitlines()]
        lines = [l for l in lines if l.strip() and not HEADER_RE.match(l.strip()) and not FOOTER_RE.match(l.strip())]
        out.append((p["page"], lines))
    return out


RULE_RE = re.compile(r"^(\d{1,2}\.\d{1,2})\s+(.*)")


def _split_rules(sections: list[dict]) -> list[dict]:
    """One chunk per numbered rule (3.1, 3.2 ...), keeping the section title for context.
    Sections without numbered rules (tables) stay whole. Wrapped lines join the rule above them."""
    out = []
    for sec in sections:
        rules, cur = [], None
        for line, pg in zip(sec["lines"], sec["line_pages"]):
            m = RULE_RE.match(line)
            if m:
                cur = {**{k: v for k, v in sec.items() if k not in ("lines", "line_pages")},
                       "rule": m.group(1), "lines": [line], "page": pg, "pages": [pg]}
                rules.append(cur)
            elif cur is not None:
                cur["lines"].append(line)
        if not rules:
            out.append({**sec, "rule": None})
            continue
        out.extend(rules)
    return out


def procedure_chunks(extracted_dir: Path, register_csv: Path, granularity: str = "rule") -> list[dict]:
    reg = {row["file"]: row for row in csv.DictReader(open(register_csv, encoding="utf-8"))}
    chunks = []
    for f, meta in reg.items():
        jf = extracted_dir / "procedures" / (Path(f).stem + ".json")
        current = None
        for page, lines in _pages(jf):
            for line in lines:
                m = SECTION_RE.match(line)
                if m:
                    current = {"kind": "procedure", "doc_code": meta["doc_code"], "version": int(meta["version"]),
                               "status": meta["status"], "doc_title": meta["title"],
                               "effective": meta["effective_date"], "file": f,
                               "section": m.group(1), "section_title": m.group(2).strip(),
                               "page": page, "pages": [page], "lines": [], "line_pages": []}
                    chunks.append(current)
                elif current is not None:
                    current["lines"].append(" ".join(line.split()))
                    current["line_pages"].append(page)
                    if page not in current["pages"]:
                        current["pages"].append(page)
    if granularity == "rule":
        chunks = _split_rules(chunks)
    for c in chunks:
        c.pop("line_pages", None)
        c["text"] = "\n".join(c.pop("lines"))
        c["searchable"] = c["status"] == "Current"
        ref = c.get("rule") or c["section"]
        c["chunk_id"] = f"{c['doc_code']}_v{c['version']}_s{ref}"
        c["citation"] = f"{c['doc_code']} v{c['version']} §{ref} ({c['section_title']}), p.{c['page']}"
        c["link"] = f"/files/procedures/{c['file']}#page={c['page']}"
        c["embed_text"] = f"{c['doc_title']}. {c['section_title']}.\n{c['text']}"
    return [c for c in chunks if c["text"].strip()]


def case_chunks(extracted_dir: Path, index_csv: Path, masker) -> list[dict]:
    idx = {row["file"]: row for row in csv.DictReader(open(index_csv, encoding="utf-8"))}
    chunks = []
    for f, meta in idx.items():
        pages = _pages(extracted_dir / "closed_cases" / (Path(f).stem + ".json"))
        sections, page_of, cur = {}, {}, None
        for page, lines in pages:
            for line in lines:
                m = SECTION_RE.match(line)
                if m:
                    cur = m.group(1)
                    sections[cur] = {"title": m.group(2).strip(), "lines": []}
                    page_of[cur] = page
                elif cur:
                    sections[cur]["lines"].append(" ".join(line.split()))
        body = {k: " ".join(v["lines"]) for k, v in sections.items()}
        full = " ".join(body.values())
        flags = []
        if re.search(r"TBC|not recorded", full):
            flags.append("incomplete")
        if "No D&D arose" in full and re.search(r"charged: RM \d", full):
            flags.append("contradictory record")
        bad = [m.group(0) for m in BAD_PRACTICE_RE.finditer(full)]
        if bad:
            flags.append("bad practice recorded")
        text_parts = []
        for k in sorted(body, key=int):
            t = body[k]
            for b in bad:
                t = t.replace(b, f"[BAD PRACTICE - DO NOT COPY: {b}]")
            t = LESSON_RE.sub(lambda m: f"[SUPERVISOR LESSON: {m.group(0)}]", t)
            text_parts.append(f"{k}. {sections[k]['title']}: {t}")
        text = masker.mask("\n".join(text_parts))          # privacy gateway BEFORE indexing
        cause = masker.mask(body.get("3", ""))
        chunks.append({
            "kind": "closed_case", "chunk_id": meta["case_id"], "case_id": meta["case_id"],
            "closed_date": meta["closed_date"], "direction": meta["direction"], "carrier": meta["carrier"],
            "job_no": meta["job_no"], "file": f, "page": 1, "pages": sorted(set(page_of.values())),
            "section_pages": page_of, "quality_flags": flags, "searchable": True,
            "text": text, "cause_found": cause,
            "citation": f"Closed case {meta['case_id']} ({meta['closed_date']}), history only, not a rule",
            "link": f"/files/closed_cases/{f}#page=1",
            "embed_text": f"{meta['direction'].lower()} case. {text}",
        })
    return chunks
