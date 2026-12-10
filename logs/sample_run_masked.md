# Sample masked run log

One real run of the agent on a held-import question, taken from `logs/llm/` and shortened (the fixed rules at the top of the prompt are left out; they are in
`prompts/draft_reply_v2.md`). The whole `logs/llm/` folder is git-ignored: it holds many more masked prompts and is not published. This sample shows what
reaches the model: **masked text only**. Job, vessel and container numbers are business data (assumption A10); people, phones, IC numbers, accounts and
addresses would appear as tokens such as `[PERSON_07]`.

## Trace line (what `call_llm` records for each model call)

| Field | Value |
|---|---|
| run id | `2470180fd7e8` |
| prompt | `draft_reply_v2` (hash `c4d12d450bfc`) |
| model | `gpt-6-luna` |
| outcome | ok |
| tokens in / out | 1257 / 423 (out includes any hidden reasoning tokens) |
| latency | 4.17 s |
| cost | $0.00037 |

## What the model received (masked)

```
<message>
Why is IM260028 held?
</message>

<facts>
{
 "job_no": "IM260028",
 "direction": "IMPORT",
 "job_status": "CLS",
 "vessel": "PELICAN CREST",
 "eta_or_etd": "2026-07-29",
 "cause_code": "CUSTOMS_HS_QUERY",
 "secondary_causes": [],
 "responsible_party": "consignee",
 "procedure_refs": [
  "SOP-IMP-01 v3 §5.1"
 ],
 "timeline": [
  "2026-08-03: Customs release and D/O issued",
  "2026-08-03: K1 approved by Customs",
  "2026-08-05: Gate out (FQVU6659194)",
  "2026-08-05: Gate out (FQVU6626230)",
  "2026-08-05: Gate out (XQZU4031299)",
  "2026-08-09: Empty returned (FQVU6659194)",
  "2026-08-09: Empty returned (FQVU6626230)",
  "2026-08-09: Empty returned (XQZU4031299)"
 ],
 "dd": {
  "total_myr": 2050.0,
  "chargeable_days": 5,
  "running": false,
  "credit_myr": 0,
  "by_cause": {
   "CUSTOMS_HS_QUERY": {
    "days": 3,
    "amount_myr": 1230.0,
    "party": "CONSIGNEE"
   },
   "NO_HOLD_LATE_RETURN": {
    "days": 2,
    "amount_myr": 820.0,
    "party": "CONSIGNEE"
   }
  },
  "tariff": "TAR-01 v3 §2-3",
  "free_time_ends": null,
  "free_days": 5
 },
 "cause_not_known": false
}
</facts>

<sources>
{
 "E1": {
  "kind": "email",
  "ref": "20260731_0169",
  "date": "2026-07-31",
  "text": "FW: notification - IM260028: Hi [PERSON_51], see the forwarded message below. Pls revert. ---------- Forwarded message ---------- From: SMK Notification Customs notification (SMK): K1 declaration queried. Tariff classification of 'Ceramic floor tile"
 },
 "D1": {
  "kind": "calculation",
  "ref": "D&D calculator (TAR-01 v3, POL-01 v2 §2)",
  "text": "{\"total_myr\": 2050.0, \"chargeable_days\": 5, \"running\": false, \"credit_myr\": 0, \"by_cause\": {\"CUSTOMS_HS_QUERY\": {\"days\": 3, \"amount_myr\": 1230.0, \"party\": \"CONSIGNEE\"}, \"NO_HOLD_LATE_RETURN\": {\"days\": 2, \"amount_myr\": 820.0, \"party\": \"CONSIGNEE\"}}, \"tariff\": \"TAR-01 v3 \\u00a72-3\", \"free_time_ends\": null, \"free_days\": 5}"
 }
}
</sources>
```

## What the model returned (checked by the validator before use)

```json
{
  "reply": "Hello,\n\nIt was held because Customs queried the tariff classification of the ceramic floor tile.\n\nWe’ll keep you updated.",
  "statements": [
    {
      "text": "Customs queried the tariff classification of the ceramic floor tile.",
      "sources": [
        "E1"
      ]
    }
  ],
  "cause_code": "CUSTOMS_HS_QUERY"
}
```

The validator then checks the cause code against the evidence engine, that every cited source id exists, that amounts, day counts and dates appear in the
facts, that no promise or other customer's job is present, and that no personal data is in the text. A failed check gets one retry and then a person.
A person approves, edits or rejects the reply before it is sent.
