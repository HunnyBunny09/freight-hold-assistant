# Privacy Design Note

System: freight-hold-assistant for Selat Bestari Logistics Sdn Bhd (fictional). Law: Personal Data Protection Act 2010 (PDPA) as amended by the
Personal Data Protection (Amendment) Act 2024. The test data is treated as real personal data throughout.

**Status labels used below.** `BUILT+TESTED` = in the code and checked by a test or evaluation in this repo. `BUILT` = in the code, not separately
tested. `DESIGNED` = described only; the company would have to build or decide it before real use. Nothing marked DESIGNED is claimed as working.

## 1. In one paragraph

Personal data stays on the company's own machine. The AI model never sees it: every prompt is built only from a masked copy of the data in which
names, phone numbers, IC numbers, bank accounts, plates and addresses are replaced by tokens such as `[PERSON_07]`. The real values live in a local
vault. A person reads the draft with the tokens shown as real values, and a person approves every reply before it is sent. The only data that leaves
the machine is (a) masked text to the model provider and (b) the customer's own Telegram conversation with the company's bot.

## 2. What personal data there is, and where it sits

| Data | Where it comes from | Where it sits | Who can see it |
|---|---|---|---|
| Names, phones, emails, addresses of customers, agents, drivers, staff of other firms | Excel tracker, party master, emails, PDFs and scans, Telegram contacts | `data/shipments.db` (original, local) | Backend code only; shown to staff through the role-checked API |
| IC (NRIC) numbers, bank accounts, vehicle plates | Emails, scanned documents | Same; also vault | Same |
| ID card images and documents that are mostly an identity record | Scans | **Withheld whole** from the AI view (never masked-and-sent) | Not available to the AI path |
| Token to real value map | Created by the gateway | `data/vault.db` (local, git-ignored) | Backend only; never sent to the model |
| Masked copy of everything | Gateway output | `data/ai_view.db`, the search index | The AI path; contains tokens, not values |
| Telegram message text, chat id, drafts, final reply, who approved | Customers and staff | `data/app.db` (`tickets`, `chat_links`, `audit_log`) | Staff by role (section 6) |
| Staff accounts (username, work email, bcrypt hash, role) | Admin creates | `data/app.db` (`users`) | Admin |
| Model call traces (prompt version, tokens, cost, outcome) | Each model call | `logs/llm/*.jsonl` | Masked; no raw text |

Biometric data is now "sensitive personal data" under the amended Act. We do not process faces or any biometric template; ID card images are
withheld whole and never sent anywhere (`BUILT+TESTED`: leak test and the withheld-document check).

## 3. Data flow and the privacy gateway

```
Excel / emails / PDFs / scans ──► load + OCR (local) ──► shipments.db  (original, local only)
                                                    │
                          privacy gateway (Presidio + Malaysian rules + name lists + spaCy NER)
                                                    │
                           vault.db (token ↔ value, local)      ai_view.db + search index (masked)
                                                                         │
Telegram customer ──► ticket saved ──► agent (reads ONLY masked data) ──► draft (tokens)
                                                                         │ model call: masked text only
                                                              staff screen: tokens shown as values
                                                              person approves / edits / rejects
                                                                         │
                                                       approved reply ──► Telegram to the same customer
```

* **Masking before indexing** (`BUILT+TESTED`). Detection uses a deny-list of every name the company already holds, custom Malaysian recognisers
  (IC, phone, bank account, plate, Malay and Indian name forms such as bin, binti, a/l, a/p, greetings, signatures, addresses) and spaCy NER for
  unknown names. Replacement is by our own stable tokens, so the same person is always the same token.
* **Guard on the way out** (`BUILT+TESTED`). `call_llm` scans the finished prompt for personal-data patterns and refuses to call the model if any
  remain (trace outcome `blocked_unmasked_input`). The prompt is built only from `ai_view.db`.
* **Customer message handling** (`BUILT+TESTED`). The raw Telegram text is kept for staff only (`tickets.message_text`). A masked copy is made before the
  agent reads it. If the sender's chat is not linked to a customer, no job data is looked up and no draft is written; a person decides.
* **Replies cannot leak another customer's data** (`BUILT+TESTED`). Every job, B/L and container number in a draft is checked against the linked customer
  at approval and again at sending. The validator also blocks amounts, dates or promises that are not backed by the evidence.
* **Human in the loop** (`BUILT+TESTED`). Nothing is sent without an approval by a person. Approval is atomic, so two people cannot both approve and a
  lost Telegram answer is never resent (`eval/load_report.md`).
* **Evidence of the gateway** (`BUILT+TESTED`). `eval/leak_test.py`: 602 known personal values and 24,186 cells checked in `ai_view.db`, the logs and
  the eval outputs; 0 known values leaked, 0 residual patterns. See `eval/final_report.md`.

## 4. Which PDPA principles this meets (and how)

| PDPA principle | How the design meets it | Status |
|---|---|---|
| General (consent, notice) | Customers write to the bot to ask about their own shipment. The bot's welcome text should say who runs it, what it does with the message, that a person reviews replies, and where to ask questions. | DESIGNED (text not yet in the bot) |
| Notice and choice | A privacy notice for customers and for staff is needed; we give the contents in section 8 | DESIGNED |
| Disclosure | Data goes only to the customer it belongs to (ownership check) and, masked, to the model provider | BUILT+TESTED |
| Security | Local storage, bcrypt passwords, JWT in an HttpOnly, SameSite=Strict cookie, 10 logins a minute, server-side roles, audit log, tokens never in the repo. Processors now also carry the security duty directly. | BUILT (roles and ownership tested) |
| Retention | Raw messages and masked copies need a rule and a delete job | DESIGNED (not built; see section 7) |
| Data integrity | The answer comes from the source records with sources shown; a person checks | BUILT+TESTED |
| Access | A customer can ask what the company holds; staff can find a person's items through the vault token | DESIGNED (manual procedure) |

## 5. Third parties and cross-border transfer

The transfer rules changed on 1 April 2025: the old "whitelist" is gone. A controller may transfer personal data outside Malaysia if the destination
has a law substantially similar to the PDPA or ensures an equivalent level of protection (shown by a Transfer Impact Assessment, TIA), or another
statutory condition applies, such as the person's consent or safeguards in a contract. The Commissioner's Cross Border Personal Data Transfer Guideline
(29 April 2025) says how to assess this. The full assessment is in `docs/dpia.md`, part C. Short version:

| Recipient | What leaves | Is it personal data? | Our position |
|---|---|---|---|
| OpenAI (model API) | Masked text only: tokens, job numbers, container numbers, dates, amounts, document wording | Treated as **possibly still personal data** (pseudonymised; the vault key stays here) | Assess as a transfer anyway. Minimise to the masked view, keep the guard, agree contract terms (no training on our data, retention, location) before real use. |
| Telegram | The customer's own messages in, and our approved replies out | Yes, personal data the customer chose to send over their own channel | The customer starts the exchange on a public messaging service; we send only to the same chat. Telegram messages in the Bot API are not end-to-end encrypted. Tell customers in the welcome text and never send sensitive documents over this channel. |
| fastembed (meaning-based search) | Nothing: the model runs locally on CPU | No | No transfer. |
| Email (reminder) | Ticket number, minutes waited, link | No: the body states "no customer details" | `BUILT+TESTED` |

## 6. Roles

Operations executive, Supervisor and Admin, checked on the server for every request (`BUILT+TESTED`). Operations see the tickets assigned to them and unassigned ones; Supervisors see all
tickets and the audit log; Admin manages users and the Telegram links and has no access to tickets. Demo mode shows masked data for screenshots and the video. The admin links page
shows a real chat id and must stay out of screenshots.

## 7. Retention and deletion (DESIGNED; not built)

The code keeps tickets, drafts and the audit log indefinitely and has no delete job. Proposed rule for real use, to be confirmed by the company and
its DPO: raw customer messages and drafts for 12 months after the ticket is closed; the audit log for 24 months (it holds ids and actions, not message
text); the vault and the masked copies for as long as the shipment record itself must be kept (customs and accounting law decide), then deleted
together so a token can no longer be turned back into a value. A delete request means removing the value from `shipments.db` and the vault; the masked
copies then hold only a token with no way back.

## 8. Contents for the privacy notice (DESIGNED)

Who we are and a contact; what we collect (the message and the shipment records we already hold for the job); why (to answer your shipment question);
that a person reviews every reply; that an AI service helps to draft it using a masked version of the records; that messages pass through Telegram;
how long we keep them; how to ask for access or correction; how to complain.

## 9. Organisation duties under the 2024 amendments

* **Data protection officer.** Required for controllers and processors that meet the Commissioner's thresholds (Guideline on Appointment of a DPO,
  in force 1 June 2025). Whether this company meets them is a company decision. DESIGNED.
* **Breach notification.** In force 1 June 2025. Notify the Commissioner as soon as practicable and no later than 72 hours after the breach, for a
  breach likely to cause significant harm or of significant scale; affected people are told too (reported timing: within 7 days). The plan is in
  `docs/dpia.md`, part E. DESIGNED.
* **Processors.** If the company uses a hosting or model provider, it carries the security duty directly and should report breaches to us.

## 10. What is **not** guaranteed

* Masking is probabilistic. The leak test proves the known values did not leak in our data, not that a new type of value never will. A person
  reading the prompt log should be able to see that nothing is exposed; the guard is the second line, the human review is the third.
* Masked text is still business information. Job numbers, container numbers and amounts go to the model provider.
* Re-identification: a determined reader with outside knowledge could guess who a token is from the surrounding facts (a rare cargo, one route).
  Mitigation: minimal prompts, no free text beyond what the question needs, and the vault stays local.
* Local storage is not encrypted by this project. Disk encryption on the laptop or server is a company control (DESIGNED).

## Sources checked (December 2026)

* Baker McKenzie, "Malaysia: Personal Data Protection (Amendment) Act 2024 to come into force" (dates and cross-border change).
* Mayer Brown, July 2025 article on the amendments and the cross-border guideline.
* CMS Law, "New Guidelines on Mandatory Breach Notifications under Malaysia's PDPA" (72 hours; 1 June 2025).
* CMS Law, "Malaysian guidelines on cross border data transfers" (29 April 2025).
* DLA Piper, Data Protection in Malaysia; Chambers, Data Protection & Privacy 2026, Malaysia (list of guidelines, including the DPIA guideline).
These are law-firm summaries. The Commissioner's own guidelines (pdp.gov.my) are the authority and should be read before real use.
