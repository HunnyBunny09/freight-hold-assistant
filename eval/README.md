# Evaluation set

30 labelled shipments (20 imports, 10 exports), chosen for variety, not for ease: every cause in
`docs/cause_taxonomy.md`, the jobs currently held or open on 20 Nov 2026, multi-cause jobs,
conflicting evidence (misfiled emails, wrong tracker remarks), credit notes, and "no issue" jobs.

* `cases_dev.jsonl`: 12 cases we may look at while building.
* `cases_test.jsonl`: 18 held-out cases, **not looked at while building**; scored once at the end.
* Split: random, seed 2026, stratified (dev = 8 imports + 4 exports).

Labels were drafted by reading the masked evidence (`ai_view.db`) and **reviewed by a person**.
They contain job numbers, cause codes, email IDs and amounts only: no personal data
(checked by `eval/leak_test.py --logs eval`).

## Fields
| Field | Meaning |
|---|---|
| `primary_cause`, `secondary_causes` | codes from the cause taxonomy |
| `responsible_party` | who bears the delay / D&D under POL-01 and the SOPs |
| `evidence_emails`, `evidence_fields` | the email IDs and table fields that prove the cause |
| `traps` | what a naive system would get wrong |
| `dd` | chargeable days, total billed MYR, credit notes, and the split by cause, days, amount and party (ASSUMPTIONS A13, A14) |
| `mode` | `draft` if a supported reply is possible, `manual` if it must go to a person |
| `needs_review` | label has a judgement call that a supervisor should confirm |

Message-level tests (unknown job numbers EX260019 / IM260048 / EX260056, prompt injection,
unlinked Telegram chat, unseen phrasing) are added with the ticket flow.
