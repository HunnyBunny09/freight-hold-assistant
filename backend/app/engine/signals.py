"""Rules that turn evidence into dated cause signals (see docs/cause_taxonomy.md).

Strong signals come from emails with specific content (customs, carrier, terminal, depot, haulier,
customer, internal ops) and from table fields. Tracker remarks are WEAK: a claim, not evidence (A16).
"""
from __future__ import annotations

import re

# (cause, pattern over subject + body, applies to direction)
EMAIL_RULES: list[tuple[str, str, str]] = [
    ("DOC_MISMATCH", r"do not match the invoice / packing list|Discrepancy B/L vs invoice|waiting for the shipper to amend", "IMPORT"),
    ("CUSTOMS_HS_QUERY", r"Tariff classification .{0,80}doubtful|queried the HS classification|Customs query HS code", "IMPORT"),
    ("CUSTOMS_VALUATION_QUERY", r"valuation unit|valuation query|lower than reference price", "IMPORT"),
    ("CUSTOMS_EXAM", r"selected for physical examination|Customs examination", "IMPORT"),
    ("PERMIT_PENDING", r"has not been approved\. Agency requested|Permit not approved yet", "IMPORT"),
    ("DUTY_UNPAID", r"Import duty and SST payable|not received funds|Duty payment required", "IMPORT"),
    ("DO_NOT_RELEASED", r"D/O for B/L .{0,30}cannot be released|freight .{0,40}unpaid|D/O pending, outstanding charges|D/O hold", "IMPORT"),
    ("CONSIGNEE_NOT_READY", r"warehouse is full|Gudang penuh|hold the container, we will inform", "IMPORT"),
    ("HAULIER_SHORTAGE", r"no trailer available|no driver available", "IMPORT"),
    ("VESSEL_DELAY", r"is delayed due to|Vessel delay notice", "IMPORT"),
    ("PORT_CONGESTION", r"yard utilisation|Yard congestion advisory", "IMPORT"),
    ("MISSED_CUTOFF_DOCS", r"documents received after the cut-off", "EXPORT"),
    ("VGM_MISSING", r"not received the VGM|VGM missing", "EXPORT"),
    ("K2_QUERY", r"K2 export declaration queried|K2 query", "EXPORT"),
    ("EXPORT_PERMIT_PENDING", r"still pending approval\. K2 cannot be approved|Export permit pending", "EXPORT"),
    ("ROLLED_BY_CARRIER", r"rolled to the next sailing|due to space constraint|Roll notice", "EXPORT"),
    ("EMPTY_SHORTAGE", r"no empty \w+ available|Empty release", "EXPORT"),
]
# Warnings that are not causes by themselves but support one
SUPPORT_RULES: list[tuple[str, str]] = [
    ("CUTOFF_WARNING_DOCS", r"We still do not have the final invoice, packing list and shipping instruction"),
    ("MISSED_VESSEL", r"did not make cut-off for"),
    ("RELEASED", r"Customs release obtained and D/O issued"),
    ("FREE_TIME_WARNING", r"Free time ends|free time ends"),
]
# Tracker remarks (mixed English/Malay, typed from memory): weak claims only
TRACKER_RULES: list[tuple[str, str, str]] = [
    ("DOC_MISMATCH", r"mismatch|bl vs inv|amend", "IMPORT"),
    ("CUSTOMS_HS_QUERY", r"\bhs\b|k1 query", "IMPORT"),
    ("CUSTOMS_VALUATION_QUERY", r"valu|value low", "IMPORT"),
    ("CUSTOMS_EXAM", r"exam|\bce selected", "IMPORT"),
    ("PERMIT_PENDING", r"permit|oga|approval", "IMPORT"),
    ("DUTY_UNPAID", r"duty|payment", "IMPORT"),
    ("DO_NOT_RELEASED", r"d/o|frt", "IMPORT"),
    ("VESSEL_DELAY", r"vessel late|new eta", "IMPORT"),
    ("PORT_CONGESTION", r"yard full|congest", "IMPORT"),
    ("HAULIER_SHORTAGE", r"trailer|haulier|lori", "IMPORT"),
    ("CONSIGNEE_NOT_READY", r"gudang|warehouse", "IMPORT"),
    ("VGM_MISSING", r"vgm", "EXPORT"),
    ("MISSED_CUTOFF_DOCS", r"late docs", "EXPORT"),
    ("ROLLED_BY_CARRIER", r"rolled", "EXPORT"),
    ("EMPTY_SHORTAGE", r"kosong|empty", "EXPORT"),
    ("K2_QUERY", r"\bk2\b", "EXPORT"),
    ("EXPORT_PERMIT_PENDING", r"permit|lesen|licen", "EXPORT"),
]

DATE_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
SHORT_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})\b(?!/)")
UP_TO_DAYS_RE = re.compile(r"delays of up to (\d+) days")
REVISED_ETA_RE = re.compile(r"Revised ETA Port Klang: (\d{2}/\d{2}/\d{4}) \(previously (\d{2}/\d{2}/\d{4})\)")
SAILING_RE = re.compile(r"(?:next available sailing|rolled to the next sailing|next vessel)\s+(\d{2}/\d{2}(?:/\d{4})?)")


def match_email(subject: str, body: str, direction: str) -> list[str]:
    text = f"{subject}\n{body}"
    return [c for c, pat, d in EMAIL_RULES if d == direction and re.search(pat, text, re.I)]


def match_support(subject: str, body: str) -> list[str]:
    text = f"{subject}\n{body}"
    return [c for c, pat in SUPPORT_RULES if re.search(pat, text)]


def match_tracker(remark: str | None, direction: str) -> list[str]:
    if not remark:
        return []
    r = remark.lower()
    return [c for c, pat, d in TRACKER_RULES if d == direction and re.search(pat, r)]
