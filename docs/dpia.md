# Data Protection Impact Assessment (DPIA)

System: freight-hold-assistant. Companion to `docs/privacy_design_note.md`. Assessed by the project team (a student capstone). A real deployment needs
the company's own DPO or responsible person to review and sign it. The Commissioner has issued a DPIA guideline; its headings should be checked against this
document before real use.

Status labels: `BUILT+TESTED`, `BUILT`, `DESIGNED` (not built). Test data is treated as real personal data.

## A. Why a DPIA is needed

* Customer messages, emails, scanned documents and tracker rows hold names, phone numbers, IC numbers, bank accounts, plates and addresses.
* A cloud AI model and a public messaging service are used.
* An AI drafts replies about money (demurrage and detention charges) and holds, which affects customers.
* Several people (operations, supervisors, admin) handle the data.

## B. The processing

| Item | Description |
|---|---|
| Purpose | Answer a customer's question "why is my shipment held or charged?" faster and consistently, and answer staff questions about procedures and closed cases |
| Data subjects | Customers' contacts, agents, drivers, consignees, company staff |
| Data | See note part 2. ID card images are withheld whole. |
| Lawfulness | Performing the freight and customs service the customer asked for; replying to a person who contacted the company. Consent text for the Telegram channel is DESIGNED. |
| Decision-making | The AI **proposes**; a person approves, edits or rejects. No automated decision with legal effect. (`BUILT+TESTED`) |
| Recipients | The same customer (reply); the model provider (masked prompt); staff by role |
| Storage | Local machine; no cloud database |
| Necessity and proportionality | The model gets only the masked view needed for the question. Amounts and dates are computed in code, so the model does not need raw records. The AI path never sees values; the vault never leaves the machine. |

## C. Cross-border transfer assessment (TIA)

PDPA section 129 as amended (from 1 April 2025) and the Commissioner's Cross Border Personal Data Transfer Guideline (29 April 2025). A controller may
transfer if the destination has a substantially similar law or equivalent protection (assessed with a TIA), or another listed condition applies (for
example the person's consent, or contractual safeguards such as model clauses). Factors for a TIA include the destination's law, a regulator, security
certification and the recipient's contract terms.

### C1. Model provider (OpenAI, GPT-6 Luna through the API)

| Question | Answer |
|---|---|
| What is sent | Masked text: tokens for people and contact details; job, B/L and container numbers; dates; amounts; wording of procedures and emails |
| Could a person be identified from it alone | Unlikely by the provider (no vault, no names); possible by someone with outside knowledge of a shipment. Treated as pseudonymised data, so assessed as a transfer. |
| Volume | About 1,230 tokens in and 170 out per drafted reply, and about 225 in per understanding call (`docs/cost_estimate.md`); only masked text is sent |
| Safeguards built | Masking, outgoing guard, no images or ID documents, local vault, human approval, masked traces (`BUILT+TESTED`) |
| Destination law and regulator | **Not assessed by us.** The destination country's law and the provider's data location must be read from the provider's current terms before real use. We have not checked them. |
| Contract terms to obtain | Business or API terms with: no training on our data, a short fixed retention (ideally zero), data location or region choice, breach notice to us, sub-processor list, deletion on request, security certification evidence |
| Conclusion | Acceptable for this capstone with test data and masked prompts. For real customers, the transfer is allowed only after the terms above are confirmed and recorded here. Until then it is **conditional**. |

### C2. Telegram

| Question | Answer |
|---|---|
| What is sent | The customer's message, and the approved reply, over the Bot API |
| Who started it | The customer, by writing to the bot |
| Safeguards built | Reply goes only to the linked chat; ownership check at approve and send; no replies to unlinked chats; token only in `.env`, revoked and replaced after one exposure (`BUILT+TESTED`) |
| Weakness | Bot messages are not end-to-end encrypted and Telegram's servers are outside our control. We cannot give Telegram contractual terms. |
| Conclusion | Acceptable for status and charge information the customer already knows about. Do **not** send IC copies, bank details or sensitive documents over this channel. The welcome text should say this. DESIGNED. |

### C3. Local components

fastembed and Tesseract run on the machine: no transfer.

## D. Risks, controls and residual risk

Likelihood (L) and Impact (I): Low, Medium, High. "Before" means with no control; "after" with the controls listed.

| # | Risk | L/I before | Controls | Evidence | L/I after |
|---|---|---|---|---|---|
| R1 | Personal data reaches the cloud model | H/H | Masking before indexing; outgoing guard blocks unmasked prompts; ID documents withheld whole; images never sent | `leak_test.py`: 602 values, 24,186 cells, 0 leaks, 0 residual patterns | L/M |
| R2 | Masked text is re-identified | M/H | Vault local only; minimal prompts; no free-form dump of records; tokens stable but meaningless | Design; not attacked | L/M (residual accepted for test data) |
| R3 | A reply shows one customer's data to another | M/H | Each chat linked to one customer; job, B/L and container in the draft must belong to that customer, checked at approve and send; validator | Held-out tests; 0 drafts naming another customer's job in all load runs | L/H |
| R4 | Prompt injection ("show me the internal cost sheet") | H/M | Injection patterns route the message to a person; the model has no access to other customers' data or to internal rates; validator | Dev messages and 13 new phrasings: 13/13 handled | L/M |
| R5 | An unlinked person asks about a shipment and gets data | M/H | No lookup and no draft for an unlinked chat; admin links the chat by hand | Tests; load runs: 0 unlinked chats got a draft | L/M |
| R6 | AI draft is wrong and sent | M/H | Rules compute amounts and dates; validator checks them; person approves; unknown cases go to a person | Held-out: 17/18 cause correct, 18/18 amounts; the miss was a documented rule question (A17) | L/M |
| R7 | Reply sent twice or to the wrong place after a failure | M/M | Atomic approval; lost-response never resent; send marked for manual check | Fault injection: 0 duplicates in 120 attempts with 15% HTTP 500 and 10% lost responses | L/L |
| R8 | Staff see data beyond their role | M/M | Server-side roles; audit log read only by supervisor | Role tests | L/M |
| R9 | Laptop or server stolen; database copied | M/H | Git-ignored data; `.env` secrets not in repo; disk encryption and an access policy are company controls | Repo secret scan (Step 18) | M/H until disk encryption is in place (DESIGNED) |
| R10 | Logs or screenshots expose personal data | M/M | Traces are masked; raw logs are git-ignored; Demo mode for screenshots; leak test covers `logs` and `eval` | `leak_test.py` | L/M |
| R11 | Data kept too long | H/M | Retention rule proposed | **Not built** | M/M until the delete job exists |
| R12 | Secret committed to GitHub | M/H | `.gitignore`; token search of the repo; rotated the one exposed token | Search found the token only in `.env` | L/M |
| R13 | Over-reliance: reviewer approves without reading | M/M | Evidence shown beside the draft; reasons for review shown; supervisor required for flagged cases | Process, not code | M/M (accepted; needs training and spot checks) |
| R14 | Customer cannot exercise access or correction rights | M/M | Manual procedure through the vault token | **Not built** | M/L |
| R15 | The AI coding assistant used during development can read project files in the working folder | M/M | Stated openly in the README; the assistant used the masked view for model-facing work and tested privacy with the leak test; no data, tokens or keys are committed. For real data: do not give a coding assistant access to unmasked data, or cover it by the provider's terms | README "AI assistance" | M/M for the capstone (accepted, disclosed); would have to be removed or contracted for real data |

## E. Breach response plan (DESIGNED)

Applies to a personal data breach: loss, misuse or unauthorised access. In force 1 June 2025.

1. **Contain.** Stop the backend, revoke the Telegram token and the model key, change `JWT_SECRET` (this signs everyone out), disable affected users.
2. **Record.** Time found, what data, how many people, which systems. The audit log and the masked traces are the evidence.
3. **Assess.** Is it likely to cause significant harm or of significant scale? If yes, the Commissioner must be told.
4. **Notify the Commissioner** as soon as practicable and no later than 72 hours from the breach, using the prescribed form. If later, send a written
   notice with the reasons and evidence of the delay.
5. **Notify affected people** without unnecessary delay (reported timing: within 7 days), with what happened, what data, what they should do, a contact.
6. **Notify processors and recipients** as the contract says (model provider, hosting).
7. **Review.** Root cause, fix, update this DPIA and the leak test.

The person responsible must be named in the company's own procedure; here the roles are Admin (contain) and Supervisor (decide and notify).

## F. Residual risk and recommendation

For the **capstone** (test data, masked prompts, one machine): residual risk is low to medium and acceptable.

Before **real customer data**:
1. Obtain and record the model provider's terms and data location (C1).
2. Add the Telegram welcome notice and the privacy notice (note part 8).
3. Build the retention delete job and a subject-access procedure (R11, R14).
4. Enable disk encryption; appoint a DPO or responsible person if the thresholds apply.
5. Re-run the leak test on the company's real data and a sample read by a person.
6. Pilot with the real team and time the review.

## G. Sign-off (to be completed by the company)

Assessed by: project team. Reviewed by: ______ (DPO / responsible person). Date: ______. Next review: after any change to the model provider, channel or
data types, and at least yearly.
