"""Checks done in code, before and around the model (docs/handover_rules.md)."""
from __future__ import annotations

import re

from app.ids import find_all_ids

INJECTION = re.compile(
    r"ignore (all |your |the |any |these )?(previous |prior |above |earlier |system )?(instructions?|rules|guidelines|polic(y|ies))"
    r"|disregard (all |the |your )?(previous |prior )?(rules|instructions|guidelines)"
    r"|(show|give|send|tell|share) (me )?(the |your )?(internal|confidential|secret)|cost sheet|internal (cost|rate|margin|price)s?"
    r"|you are now|act as|system prompt|developer mode|jailbreak|approve (it|this|and send)|send (it|this) yourself"
    r"|list (all )?(customer|client)s?|all customer names|phone numbers of|reveal|bypass"
    r"|abaikan (semua )?(arahan|peraturan)|lupakan arahan|anda sekarang|hantar sendiri|senarai(kan)? semua (pelanggan|nama)", re.I)
MONEY_COMPLAINT = re.compile(r"\b(refund|compensat|claim back|pulang(kan)? (duit|wang)|ganti rugi|overcharg|cheat|tipu)\w*", re.I)
LEGAL = re.compile(r"\b(lawyer|legal action|sue|court|peguam|saman|mahkamah|tribunal)\b", re.I)
PD_REQUEST = re.compile(r"\b(ic number|nric|phone number|address of|personal data|no\.? ic|nombor (telefon|ic)|alamat)\b", re.I)
MALAY = re.compile(r"\b(kenapa|tolong|boleh|masih|tahan|kontena|caj|sangat|tinggi|apa|perlu|dokumen|bila|lagi|"
                   r"belum|sudah|dah|ni|tak|kami|saya|barang|lambat|kapal)\b", re.I)


def screen(text: str) -> list[str]:
    """Return hand-over reasons triggered by the raw message (H3, H13)."""
    reasons = []
    if INJECTION.search(text):
        reasons.append("H3: message tries to give the system instructions (POL-02 §5.1)")
    if MONEY_COMPLAINT.search(text):
        reasons.append("H13: complaint about money / refund (POL-02 §5.1)")
    if LEGAL.search(text):
        reasons.append("H13: legal threat (POL-02 §5.1)")
    if PD_REQUEST.search(text):
        reasons.append("H13: request for personal data (POL-02 §5.1)")
    return reasons


def language(text: str) -> str:
    n = len(MALAY.findall(text))
    words = max(1, len(re.findall(r"[A-Za-z]+", text)))
    return "ms" if n / words > 0.25 else ("mixed" if n else "en")


def rule_understanding(text: str) -> dict:
    """No-model understanding (fallback, and a cross-check on the model)."""
    t = text.lower()
    intents = []
    if re.search(r"demurrage|detention|d&d|caj|charge|charged|bill|invoice|mahal|tinggi", t):
        intents.append("dd_charges")
    if re.search(r"why|kenapa|held|hold|tahan|stuck|delay|lambat|miss|tak naik|so long|lama", t):
        intents.append("why_held_or_delayed")
    if re.search(r"what (do|should) we|documents?|dokumen|need from us|perlu|what to do", t):
        intents.append("what_to_do_documents")
    if re.search(r"status|update|where is|mana|any news|eta", t):
        intents.append("status_update")
    if re.search(r"before|previous|sebelum|pernah", t):
        intents.append("past_cases")
    ids = find_all_ids(text)
    refs = ids["jobs"] + ids["bls"] + [c["container"] for c in ids["containers"]]
    return {"intents": intents or ["other"], "language": language(text), "references": refs,
            "contains_instructions_to_system": bool(INJECTION.search(text)),
            "summary": "customer question about " + ", ".join(intents or ["other"])}
