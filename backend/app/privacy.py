"""Privacy gateway: detect personal data and replace it with stable vault tokens.

Detection = Microsoft Presidio AnalyzerEngine with:
  * a deny-list recogniser built from every name we already know (party master, tracker,
    Telegram contacts, email headers): exact, case-insensitive;
  * custom Malaysian pattern recognisers: IC (NRIC), phones, bank accounts, vehicle plates,
    Malay/Indian name patterns (bin, binti, a/l, a/p), greetings, signatures, addresses;
  * spaCy NER (en_core_web_lg) for PERSON names we did not know about.
Replacement = our own step: each value gets a token like [PERSON_07] stored in the vault,
so the same person is always the same token and staff can re-identify it on screen.

The AI path only ever receives text that has passed through mask_text().
"""
from __future__ import annotations

import re
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpEngineProvider

# ---------------- vault ----------------


def _norm(kind: str, value: str) -> str:
    v = value.strip()
    if kind in ("PHONE", "NRIC", "BANK_ACCOUNT", "CHAT_ID"):
        return re.sub(r"\D", "", v.replace("O", "0").replace("o", "0"))
    return re.sub(r"\s+", " ", v).lower()


class Vault:
    """token <-> real value. Lives only on this machine (data/vault.db, git-ignored)."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, str], str] = {}
        with self._con() as c:
            c.execute("create table if not exists vault (token text primary key, kind text, "
                      "norm text, value text, unique(kind, norm))")
            for t, k, n in c.execute("select token, kind, norm from vault"):
                self._cache[(k, n)] = t

    def _con(self):
        return sqlite3.connect(self.path)

    def token_for(self, kind: str, value: str) -> str:
        key = (kind, _norm(kind, value))
        if key in self._cache:
            return self._cache[key]
        with self._lock, self._con() as c:
            row = c.execute("select token from vault where kind=? and norm=?", key).fetchone()
            if row:
                tok = row[0]
            else:
                n = c.execute("select count(*) from vault where kind=?", (kind,)).fetchone()[0] + 1
                tok = f"[{kind}_{n:02d}]"
                c.execute("insert into vault values (?,?,?,?)", (tok, kind, key[1], value.strip()))
        self._cache[key] = tok
        return tok

    def reidentify(self, text: str) -> str:
        """For authorised staff screens ONLY. Never call this on the AI path."""
        with self._con() as c:
            mapping = dict(c.execute("select token, value from vault"))
        return re.sub(r"\[[A-Z_]+_\d{2,}\]", lambda m: mapping.get(m.group(0), m.group(0)), text)

    def all_values(self) -> list[tuple[str, str]]:
        with self._con() as c:
            return list(c.execute("select kind, value from vault"))


# ---------------- recognisers ----------------
NAME = r"[A-Z][a-z'’]+(?:[ -][A-Z][a-z'’]+){0,3}"
MY_PATTERNS = {
    # NNNNNN-NN-NNNN ; OCR may turn digits into O/I and drop dashes
    "NRIC": [r"\b[0-9O]{6}[-\s]?[0-9O]{2}[-\s]?[0-9O]{4}\b"],
    # +60 1N-NNN NNNN | +60 N-NNNN NNNN | 01N-NNN NNNN | O01 N-NNN NNNN (OCR) | +62 NNN NNN NNNN
    "PHONE": [r"\+\d{1,3}[\s-]?\d{1,3}[\s-]?\d{3,4}[\s-]?\d{3,4}\b",
              # local format needs a separator: 01N-NNN NNNN. (A bare 03048900 is an HS code.)
              r"\b[0O][0-9O][0-9O]?\s?\d?[\s-]\d{3,4}[\s-]?\d{3,4}\b",
              r"\+\d{2}\s\d{1,2}-\d{3,4}\b",    # first half of a phone split across lines
              r"\b60\s?1\d[\s-]?\d{3,4}[\s-]?\d{3,4}\b"],   # OCR dropped the '+': 601N-NNN NNNN
    "EMAIL": [r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"],
    "BANK_ACCOUNT": [r"(?<=A/C:\s)[\d-]{6,}", r"(?<=A/C\s)[\d-]{6,}", r"(?<=Account No\.?\s)[\d-]{6,}",
                     r"(?<=Akaun:\s)[\d-]{6,}"],
    "VEHICLE": [r"(?<=Vehicle:\s)[A-Z]{1,3}\s?\d{1,4}\s?[A-Z]?\b", r"(?<=Lori:\s)[A-Z]{1,3}\s?\d{1,4}\b"],
    "ADDRESS": [r"\bLot\s\d+[A-Z]?,\s[^\n]{5,80}?\b\d{5}\s[A-Z][A-Za-z]+(?:\s[A-Z][a-z]+)*(?:,\s?[A-Za-z]*)?",
                r"\bNo\.\s?\d+[A-Z]?,?\s[A-Z][A-Za-z ]+(?:Road|Street|Avenue|Jalan|Lane)[^\n]{0,40}?(?=\s{2,}|\n|$)"],
    # Malay / Indian naming: "Farah Najwa binti Kamal", "Ravi a/l Gopal", OCR "a/I"
    "PERSON": [NAME + r"\s(?:bin|binti|bt|[aA]/[lLpPI1|\]])\s" + NAME],
}
CONTEXT_PERSON = [  # name right after a greeting, a signature label, or "call"
    r"(?<=Dear\s)" + NAME, r"(?<=Hi\s)" + NAME, r"(?<=Hello\s)" + NAME, r"(?<=Hai\s)" + NAME,
    r"(?<=Signed:\s)" + NAME, r"(?<=signature:\s)" + NAME, r"(?<=Attn:\s)" + NAME,
    r"(?<=Driver:\s)" + NAME, r"(?<=Contact\s)" + NAME, r"(?<=call\s)" + NAME, r"(?<=PIC:\s)" + NAME,
]
SCORES = {"PERSON": 0.85, "NRIC": 0.9, "PHONE": 0.8, "EMAIL": 0.95, "BANK_ACCOUNT": 0.95,
          "VEHICLE": 0.9, "ADDRESS": 0.8}


# Words spaCy wrongly includes in a PERSON span (greetings, labels, Malay/English shipping words)
NER_STOP = {w.lower() for w in """Dear Hi Hello Hai Contact Container Kontena Consignee Shipper Haulier
    Valued Customer Customers Sir Madam Tel Fax HP IC Attn Signed Signature Driver Description Gross Net
    Cartons Bill Form Status Approved Received Permit Application Date Kastam Customs Jalan Lot Selat
    Please Pls Thanks Regards Best Update Released Shipment Vessel Voyage Notice Duty Invoice Packing
    List Delivery Order Seal Carrier Freight Port Terminal Yard Gate Slip Weighbridge Trailer Slot Box
    Barang Bayaran Cuaca Dokumen Giliran Kapal Kenapa Lori Pelanggan Kontena Gudang Tunggu Sudah Belum
    Tolong Boleh Hantar Gambar Penuh Tahan Lambat Caj Cukai Bila Mana Apa Kami Saya Encik Puan Tuan
    Terima Kasih Selamat Pagi Petang Bos Boss Abang Kak
    Berapa Siapa Bagaimana Macam Mengapa Adakah Bolehkah Tolonglah Maaf Harap Sila Mohon Esok Semalam""".split()}
NAME_TOKEN = re.compile(r"^(?:[A-Z][a-z'’]{1,}|bin|binti|bt|[aA]/[lLpPI1|\]])$")


def trim_ner_person(text: str, start: int, end: int) -> tuple[int, int] | None:
    """Keep only the leading run of name-like words on the first line of a spaCy PERSON span.
    'Container KMRU5708441' -> None ; 'Farah Najwa binti Kamal / Tel' -> 'Farah Najwa binti Kamal'."""
    span = text[start:end]
    cut = re.search(r"\n|\s{2,}| / |\d", span)
    if cut:
        span = span[:cut.start()]
    tokens = list(re.finditer(r"\S+", span))
    while tokens and tokens[0].group(0).strip(",.:;").lower() in NER_STOP:
        tokens.pop(0)
    kept = []
    for t in tokens:
        w = t.group(0).strip(",.:;")
        if w.lower() in NER_STOP or not NAME_TOKEN.match(w):
            break
        kept.append(t)
    while kept and not re.match(r"^[A-Z]", kept[-1].group(0)):   # don't end on 'bin' / 'a/l'
        kept.pop()
    if not kept or sum(len(t.group(0)) for t in kept) < 3:
        return None
    return start + kept[0].start(), start + kept[-1].start() + len(kept[-1].group(0).rstrip(",.:;"))


@dataclass
class KnownValue:
    kind: str     # PERSON, COMPANY_PERSON, ADDRESS, ...
    value: str


class Masker:
    def __init__(self, vault: Vault, known: list[KnownValue], allow: list[str],
                 spacy_model: str = "en_core_web_lg", use_ner: bool = True,
                 allow_numbers: set[str] | None = None):
        self.vault = vault
        # company registration numbers look like an IC without dashes; they are business data
        self.allow_numbers = {re.sub(r"\D", "", n) for n in (allow_numbers or set()) if n}
        self.use_ner = use_ner
        provider = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": spacy_model}]})
        self.analyzer = AnalyzerEngine(nlp_engine=provider.create_engine(), supported_languages=["en"])
        # Name and address patterns rely on capital letters, so they must be case-sensitive
        # (Presidio's default is case-insensitive, which turned "call me at" into a name).
        case_sensitive = re.MULTILINE | re.DOTALL
        for kind, pats in MY_PATTERNS.items():
            self.analyzer.registry.add_recognizer(PatternRecognizer(
                supported_entity=kind, name=f"MY_{kind}", global_regex_flags=case_sensitive,
                patterns=[Pattern(f"{kind}_{i}", p, SCORES[kind]) for i, p in enumerate(pats)]))
        self.analyzer.registry.add_recognizer(PatternRecognizer(
            supported_entity="PERSON", name="CONTEXT_PERSON", global_regex_flags=case_sensitive,
            patterns=[Pattern(f"ctx_{i}", p, 0.75) for i, p in enumerate(CONTEXT_PERSON)]))
        # deny-lists: every personal value we already know, matched exactly (case-insensitive)
        by_kind: dict[str, set[str]] = {}
        for k in known:
            if k.value and len(k.value.strip()) >= 3:
                by_kind.setdefault(k.kind, set()).add(k.value.strip())
        for kind, values in by_kind.items():
            pats = [Pattern(f"deny_{kind}", "|".join(
                re.escape(v).replace(r"\ ", r"\s+") for v in sorted(values, key=len, reverse=True)), 1.0)]
            self.analyzer.registry.add_recognizer(PatternRecognizer(
                supported_entity=kind, name=f"DENY_{kind}", patterns=pats,
                global_regex_flags=re.IGNORECASE | re.MULTILINE))
        self.entities = sorted({"PERSON", "NRIC", "PHONE", "EMAIL", "BANK_ACCOUNT", "VEHICLE",
                                "ADDRESS"} | set(by_kind))
        self.allow = allow
        self._allow_re = re.compile("|".join(re.escape(a) for a in sorted(allow, key=len, reverse=True)),
                                    re.IGNORECASE) if allow else None

    def _allowed(self, span: str) -> bool:
        """NER sometimes tags vessels, companies or products as PERSON: keep those."""
        s = span.strip().lower()
        return len(s) >= 4 and any(s in a.lower() or (len(a) >= 6 and a.lower() in s) for a in self.allow)

    def find(self, text: str) -> list[RecognizerResult]:
        results = self.analyzer.analyze(text=text, language="en", entities=self.entities,
                                        score_threshold=0.5)
        keep = []
        for r in results:
            span = text[r.start:r.end]
            from_ner = r.recognition_metadata.get("recognizer_name") == "SpacyRecognizer"
            if from_ner and (not self.use_ner or r.entity_type != "PERSON" or r.score < 0.8):
                continue
            name_rule = r.recognition_metadata.get("recognizer_name") in ("SpacyRecognizer", "CONTEXT_PERSON",
                                                                          "MY_PERSON")
            if name_rule:   # same clean-up for every rule-based or NER name (not the exact deny-lists)
                trimmed = trim_ner_person(text, r.start, r.end)
                if not trimmed:
                    continue
                r = RecognizerResult(r.entity_type, trimmed[0], trimmed[1], r.score, r.analysis_explanation,
                                     r.recognition_metadata)
                span = text[r.start:r.end]
                if self._allowed(span):
                    continue
            if r.entity_type in ("NRIC", "PHONE") and re.sub(r"\D", "", span) in self.allow_numbers:
                continue
            keep.append(r)
        # resolve overlaps: longest span first, then highest score
        keep.sort(key=lambda r: (-(r.end - r.start), -r.score))
        chosen: list[RecognizerResult] = []
        for r in keep:
            if all(r.end <= c.start or r.start >= c.end for c in chosen):
                chosen.append(r)
        return sorted(chosen, key=lambda r: r.start)

    _lock = threading.Lock()          # spaCy/Presidio shared by the worker and the API: one at a time

    def mask(self, text: str | None) -> str | None:
        if not text:
            return text
        with self._lock:
            return self._mask(text)

    def _mask(self, text: str) -> str:
        out, last = [], 0
        for r in self.find(text):
            span = text[r.start:r.end]
            kind = r.entity_type
            out.append(text[last:r.start])
            out.append(self.vault.token_for(kind, span))
            last = r.end
        out.append(text[last:])
        return "".join(out)
