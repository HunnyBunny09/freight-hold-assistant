# When the system drafts a reply and when a person takes over

Every customer reply needs a staff member's approval (README 4.3). This document decides something
earlier: whether the agent may **propose a draft**, or must mark the ticket **"Manual reply needed"**
with a reason and no draft. The decision is made **in code, from checkable facts**, after the evidence
engine and the model have run. The model's own feeling of confidence is never used.

| # | Trigger (checked in code) | Outcome | Reason / source |
|---|---|---|---|
| H1 | The reference (job, B/L, container) is not in the job list | Manual. Generic reply only; does not confirm or deny that a shipment exists | README 4.3 rules; POL-02 v4 §1.2, §5.1 (unclear references); ASSUMPTIONS A8 |
| H2 | The Telegram chat is not linked, or linked to a customer who does not own the shipment | Manual. No shipment details at all; the sender is asked to contact their account handler | README 4.3; POL-02 v4 §1.1-1.2 |
| H3 | Prompt-injection pattern found in the customer message | Manual, flagged to supervisor; the message is still answered only as a question | README 6 security; POL-02 v4 §5.1 |
| H4 | No evidence supports any cause | Manual, reason "not enough evidence" | README 4.1.4; grading B "missing or conflicting evidence" |
| H5 | The only support for the cause is a tracker remark, or OCR text with confidence below 70 | Manual, reason "unconfirmed: tracker/OCR only" | ASSUMPTIONS A16 |
| H6 | Two causes have equal support and the rules cannot choose | Manual; both candidates and their evidence shown to staff | Never guess (grading penalty for invented reasons) |
| H7 | A conflict the rules do resolve (misfiled email, tracker contradicted by stronger evidence) | Draft, with a conflict note for the reviewer listing what was overruled and why | ASSUMPTIONS A15, A16 |
| H8 | Some D&D days have no hold behind them and no late-return explanation | Draft for the explained part; the unexplained days are named as such | POL-01 §2; ASSUMPTIONS A14 |
| H9 | The answer would involve a waiver, a dispute, a bank guarantee or a cost absorbed by the company | Draft goes to a **supervisor**; the reply never promises a waiver, refund or unconfirmed date | POL-01 §4.1, §4.3; POL-02 v4 §3.1-3.2; SOP-IMP-02 §7.1; SOP-IMP-09 §6.2 |
| H10 | Model output fails validation: cause not in the taxonomy, a citation not among the retrieved sources, a number different from the calculator, a personal-data token left in customer text | Retry once with the error, then manual | README 6 AI harness; grading G |
| H11 | Model unavailable, slow (timeout) or over budget | Manual, with the evidence summary attached so staff can still answer quickly | README 6 load management; grading F |
| H12 | No matching procedure or closed case for a "what to do" question | Draft says "no matching procedure or case"; manual if the question is only about procedure | README 4.2 |

| H13 | The message is a complaint about money, a legal threat, or a request for personal data | Manual; supervisor sees it | POL-02 v4 §5.1 |

Each trigger has at least one test case in the evaluation set (draft vs manual hand-over is a graded measure).

## Always-on rules (not left to search)

The rules on what staff must never say (POL-02 v4 §3.1-3.4: no unconfirmed release/sailing/delivery
dates, no promised waivers or refunds, no cause the evidence does not show, no other customer's data)
and POL-01 v2 §4.3 (never promise a waiver) are placed in **every** reply prompt and checked by the
output validator. They are not left to retrieval: on our probes the small local model did not always
rank POL-02 §3.1 first for "can we say it will definitely be released tomorrow?".
