# Cause taxonomy and D&D rules

The fixed list of causes the system may give, how each is recognised in the evidence, who is
responsible, and which current procedure applies. Built from the company procedures (current versions
only). The evidence engine must pick from this list or say "not enough evidence"; it never invents a cause.

## Import causes

| Code | Cause | Typical evidence signals | Responsible for delay and D&D | Procedure |
|---|---|---|---|---|
| `CUSTOMS_HS_QUERY` | Customs query on HS classification | email "Customs query HS code", "tariff classification … doubtful"; CUSREF status `QRY`/`SUB` after arrival; tracker "k1 query (hs)" | Consignee | SOP-IMP-01 v3 §5.1 |
| `CUSTOMS_VALUATION_QUERY` | Customs query on declared value | email "Valuation query", "value too low", "proof of payment"; tracker "value low?" | Consignee | SOP-IMP-02 v3 §5.1 |
| `CUSTOMS_EXAM` | Physical examination | email "Customs examination"; tracker "kena exam" | Consignee (waiver may be requested from carrier) | SOP-IMP-03 v3 §5.2, POL-01 §3 |
| `PERMIT_PENDING` | Import permit / agency approval pending | PRMMST status `PND` or approval after arrival; HS code needs a permit (REF_hs); email "Permit not approved yet"; tracker "waiting permit" | Consignee | SOP-IMP-04 v3 §5.1 |
| `DUTY_UNPAID` | Duty and tax payment pending | email "Duty payment required", "not received funds"; tracker "pending payment duty" | Consignee | SOP-IMP-05 v3 §5.1 |
| `DO_NOT_RELEASED` | Delivery order held by the line (freight/local charges unpaid, original B/L) | email from carrier / internal about D/O hold, freight unpaid, telex release | Consignee, recoverable from shipper if shipper did not pay freight | SOP-IMP-06 v3 §5.1, POL-01 §3 |
| `DOC_MISMATCH` | Document mismatch (consignee, weight > 1 %, quantity, description) | email "Discrepancy B/L vs invoice", "amendment"; differences found between B/L, invoice, packing list, K1 | Party who made the error, usually the shipper (billed to consignee, recoverable) | SOP-IMP-07 v3 §5.1, POL-01 §3 |
| `VESSEL_DELAY` | Vessel delayed before arrival | carrier "Vessel delay notice", revised ETA | No D&D (free time starts at discharge) | SOP-IMP-08 v3 §3.3, §6.1 |
| `PORT_CONGESTION` | Yard / gate congestion at the terminal | terminal "Yard congestion advisory"; tracker "yard full, delay" | Claim from carrier or terminal | SOP-IMP-08 v3 §6.2, POL-01 §3 |
| `CONSIGNEE_NOT_READY` | Consignee asked to delay delivery | customer email asking to hold delivery / warehouse full | Consignee | SOP-IMP-09 v3 §6.1 |
| `HAULIER_SHORTAGE` | No trailer / driver (company-booked haulier) | haulier email "no trailer", tracker "trailer" | Company (supervisor approval) | SOP-IMP-09 v3 §6.2, POL-01 §3 |

## Export causes

| Code | Cause | Typical evidence signals | Responsible | Procedure |
|---|---|---|---|---|
| `MISSED_CUTOFF_DOCS` | Late documents, missed vessel cut-off | email "Missed cut-off"; tracker "late docs, next vsl" | Exporter | SOP-EXP-01 v3 §6.1 |
| `VGM_MISSING` | Verified gross mass not filed | email "VGM missing"; tracker "tunggu VGM" | Exporter | SOP-EXP-01 v3 §6.1 |
| `K2_QUERY` | Customs query on the export declaration | email "K2 query"; CUSREF K2 not approved; tracker "k2 pending" | Exporter | SOP-EXP-02 v3 §6.1 |
| `EXPORT_PERMIT_PENDING` | Export licence / certificate not issued | email "Export permit pending"; PRMMST not approved; tracker "lesen eksport tunggu" | Exporter | SOP-EXP-02 v3 §6.1 |
| `ROLLED_BY_CARRIER` | Carrier rolled the booking to a later vessel | carrier roll-over notice | Claim from carrier | SOP-EXP-03 v3 §6.1, POL-01 §3 |
| `EMPTY_SHORTAGE` | Depot has no empty containers | depot / carrier email "no empty", "kontena kosong takde" | Claim from carrier | SOP-EXP-03 v3 §6.1, POL-01 §3 |

## Other outcomes

| Code | Meaning |
|---|---|
| `NO_ISSUE` | Shipment moved normally (no hold, no D&D) |
| `INSUFFICIENT_EVIDENCE` | Evidence is missing or conflicting; the answer says so and the ticket goes to manual reply |
| `UNKNOWN_SHIPMENT` | The reference is not in the job list; nothing is disclosed |

## D&D calculation (done in code, never by the model)

Source: TAR-01 v3 (2026 terms), POL-01 v2. Verified against `LEGACY_CHARGES.csv`: the rule below
reproduces 57 of 58 billed DEM/DET charge groups exactly (the exception is an interim charge on a box
not yet returned).

- **Import (combined demurrage + detention):** days used = empty return date − discharge date.
  Chargeable days = days used − carrier import free days (MRDN 7, ORCH 10, PLCN 5, TJMR 7).
- **Export (empty detention):** days used = full gate-in date − empty pick-up date.
  Chargeable days = days used − carrier export free days (MRDN 5, ORCH 5, PLCN 4, TJMR 5).
- **Amount:** per container, tier 1 rate for the first tier days, then the "thereafter" rate (TAR-01 §3.1).
- **Port storage for rolled export boxes:** after 4 free days, RM30/day (20ft), RM60/day (40ft) (TAR-01 §4.1).
- **Split by cause (POL-01 §2):** days caused by a hold = min(chargeable days, hold days);
  amount for a cause = total amount × days caused ÷ chargeable days.
- **Credit notes** (`CRD`, negative amounts) reduce what the customer finally pays and are shown separately.
- For a box still out on 20 Nov 2026 (no return date), the count runs to "today" and is labelled *running, not final*.
