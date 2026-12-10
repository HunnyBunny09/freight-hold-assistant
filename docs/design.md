# Design document

freight-hold-assistant for Selat Bestari Logistics Sdn Bhd (fictional). One system, two jobs:
**(1) shipment retrieval**: why is a shipment held or charged, with evidence, a timeline, demurrage and detention (D&D) calculated in code, and a
document mismatch check; **(2) procedures and closed cases**: answers with document, section and page, from current versions only.
A Telegram agent proposes replies; a person approves, edits or rejects each one.

## 1. Who does what: AI, plain code, or a person

| Step | Done by | Why |
|---|---|---|
| Read scanned PDFs, separate bundles, link documents to jobs | Plain code (Tesseract OCR, rules) | Must be repeatable and local; ID cards must never leave the machine |
| Mask personal data | Plain code (Presidio + Malaysian rules + name lists + spaCy) | Must be checkable with a leak test |
| Identify the customer and check ownership | Plain code | A wrong customer is a PDPA breach; no model judgement allowed |
| Find the cause, timeline, party, D&D days and amounts | Plain code (rule-based evidence engine) | Same answer every time, a source for every claim, money computed not guessed |
| Understand the customer's question (language, what is asked) | AI model (masked text) | Free text in English and Malay |
| Write the reply in plain words from numbered facts | AI model (masked facts), or a rules writer if the model is down | Tone and wording |
| Check the draft (amounts, dates, promises, other jobs, personal data) | Plain code (validator) | The model is not trusted to check itself |
| Answer procedure questions | Code retrieval (local embeddings) + model that must cite what was retrieved | Citation to rule and page |
| Approve, edit or reject; hard cases | **Person** | Nothing is sent without a person |

Users: customers (Telegram), Operations executives (review and approve their tickets), Supervisors (all tickets, reassign, audit log, dashboard),
Admin (users and Telegram links, no ticket access).

## 2. Architecture and data flow

```mermaid
flowchart LR
  subgraph SRC["Company data (local only)"]
    X["Excel tracker, job and charge exports"]
    E["Emails (.eml)"]
    P["PDFs and scans, incl. ID cards"]
    M["Party master, Telegram contacts"]
  end
  subgraph PIPE["Build once (local)"]
    O["OCR + clean + link to job"]
    DB[("shipments.db original")]
    G{{"Privacy gateway: Presidio, Malaysian rules, name lists, spaCy"}}
    V[("vault.db token to value")]
    AV[("ai_view.db masked")]
    IDX[("masked search index, local embeddings")]
  end
  X --> O
  E --> O
  P --> O
  M --> O
  O --> DB --> G
  G --> V
  G --> AV
  G --> IDX
  subgraph RUN["Run time (local backend)"]
    TG["Telegram polling"] --> T[("tickets in app.db, saved first")]
    T --> Q["queue + AGENT_WORKERS"]
    Q --> A["Agent: identify, screen, mask, understand, resolve, gather, draft, validate, decide"]
    AV --> A
    IDX --> A
    EN["Evidence engine (rules, D&D in code)"] --> A
  end
  A -- "masked prompt only (guard blocks unmasked text)" --> LLM["Model provider (cloud, outside the boundary)"]
  LLM --> A
  A --> D["Draft + evidence + citations"]
  D --> UI["Staff screens (Nuxt): role-checked on the server"]
  V -. "re-identify for staff only" .-> UI
  UI --> H{{"Person: approve / edit / reject"}}
  H --> S["Send to the same chat (ownership checked again)"]
  S --> TG2["Telegram"]
  UI --> AU[("audit log")]
  T --> R["One reminder email after REVIEW_REMINDER_MINUTES (no customer data)"]
```

**Privacy boundary:** everything left of the model provider and Telegram runs on the company's machine. Leaving it: masked text to the model provider,
and the customer's own conversation through Telegram. **New in this project:** every box except the legacy exports and the Telegram/model services.

## 3. Components

* `backend/pipeline/`: PDF text and OCR, cleaning of exports and the tracker, linking by job, B/L and container number, masked view, masked RAG index.
* `backend/app/privacy.py`: detection, token vault, masking. `eval/leak_test.py` checks the result.
* `backend/app/engine/`: evidence engine (cause, timeline, party, D&D, document mismatches). Assumptions in `ASSUMPTIONS.md` (A1 to A17).
* `backend/app/rag/`: rule-level chunks, version control, meaning-based, keyword and hybrid search, "no match" thresholds.
* `backend/app/agent/`: LangGraph agent, `llm.py` (only door to the model), `validate.py`, `guards.py`, `fallback.py`. Prompts in `prompts/`.
* `backend/app/api/`: FastAPI, Telegram client, ticket workflow, roles, audit, reminders, staff chatbot.
* `frontend/`: Nuxt 4 staff screens, with Demo mode (masked data).

## 4. Security

| Area | What is built | Status |
|---|---|---|
| Sign-in | bcrypt passwords; JWT in an HttpOnly, SameSite=Strict cookie; weak `JWT_SECRET` stops start-up; 10 logins a minute per address; `reset-password` command | BUILT+TESTED |
| Roles | `require_roles` on every route; ops see assigned or unassigned tickets; supervisors see all; admin has no ticket access; a hidden button cannot be bypassed by a direct request | BUILT+TESTED |
| Ownership | Every job, B/L and container in a reply must belong to the customer linked to the chat, checked at approve and again at send | BUILT+TESTED |
| Prompt injection | Message screen routes "ignore the rules", "show the internal cost sheet" and Malay equivalents to a person; the model has only masked facts for one customer and cannot call tools that read other data; the validator blocks unbacked content | BUILT+TESTED (13/13 phrasings) |
| Injection in emails or documents | Documents are data: only masked, fact-extracted text reaches the model; no instruction in a document can change a route | BUILT (partly tested through the evidence set) |
| Secrets | Keys and tokens only in `.env` (git-ignored); the bot token was rotated after one exposure; repository search shows no token | BUILT+TESTED |
| Files | Only procedure and closed-case PDFs can be opened (by name, `.pdf` only, path traversal refused), and each opening is audited; scanned PDFs are parsed locally | BUILT |
| Audit | Who asked, approved, edited, sent, rejected, logged in (and failed), changed a password; reminders and failures | BUILT+TESTED |
| Transport | Local HTTP only (127.0.0.1). A real deployment needs HTTPS in front | DESIGNED |
| Disk encryption, backups | Company controls | DESIGNED |

## 5. Load management

| Problem | What is built | Evidence |
|---|---|---|
| Many messages at once | A message is saved as a ticket first, then processed from a database queue by `AGENT_WORKERS` workers; the API stays fast; the Telegram update id is unique, so no message becomes two tickets | `eval/load_report.md`: 54 messages saved in 2 s, all processed in 8 s (instant model) and 72 s with 4 workers and a slow model |
| Model slow or down | Timeout and limited retries (`LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`); a rules-only writer produces a plain draft with the same validator; if even that is not possible the ticket goes to a person | Model-down run: 23 rules drafts, 31 correct manual tickets, none lost |
| Crash | Tickets in "processing" too long are re-queued after `PROCESSING_STALE_MINUTES` | Crash run: 30 of 30 recovered, 0 lost, 0 duplicate |
| Duplicate replies | Atomic approve, a status claim before sending, an unknown Telegram result is never resent | 120 approve attempts with 15% HTTP 500 and 10% lost responses: 0 duplicates |
| Login abuse | Rate limit on sign-in | BUILT |
| Repeated work | The masked view, search index and embeddings are built once; the vault caches tokens. **There is no cache of model answers**, which is a gap; at our volumes it does not matter (`docs/cost_estimate.md`) | BUILT (index); answer cache DESIGNED |

## 6. AI harness

* **One door.** All model calls go through `call_llm`: it refuses any prompt that still holds a personal-data pattern, sets timeout and retries, asks for
  JSON, and writes a masked trace (prompt name and version, prompt hash, model, reasoning effort, tokens, hidden reasoning tokens, cost, latency, outcome).
* **Structured output, checked.** The model must return JSON; an invalid answer is treated as a failure and never used.
* **Validator** (`validate.py`). A draft is rejected if: its cause differs from the engine, a cited source was not given, an amount, day count or date is
  not in the facts, it promises a date or waiver, it names another job or a token, it contains personal data, or it does a different job than asked.
  One retry with the reason; if it fails again the ticket goes to a person.
* **Guardrails.** Injection screen, unlinked-chat rule, "never say" rules always in the prompt (POL-02 section 3, POL-01 section 4.3), hand-over rules
  (`docs/handover_rules.md`) decide when a person must answer.
* **Fallback.** Rules-only writer (hand-over rule H11) when the model is unavailable.
* **Versioned prompts.** `prompts/<name>_v<N>.md`; every trace records the version. The change from draft v1 to v2 is logged in `eval/error_log.md`.
* **Model setting.** `gpt-6-luna` with reasoning off (`LLM_REASONING_EFFORT=none`): measured on the same 25 messages, none was 4.6 s per draft and
  $0.0053 per run against 10.7 s and $0.0106 at medium, with the same safety results (`eval/final_report.md` 4b).

## 7. Evaluation, cost and time in one place

| Topic | Result | Where |
|---|---|---|
| Held-out shipments (18) | cause 17/18, party 17/18, evidence 100%, D&D total 18/18, D&D split 17/18, draft-or-person 18/18, traps flagged 100% | `eval/final_report.md` |
| Retrieval (8 procedure questions + 1 out-of-scope + 1 cases) | right document at rank 1: keyword 7/8, meaning 8/8; right rule in top 3: keyword 6/8, meaning 6/8, hybrid 7/8; superseded versions returned 0; no-match 1/1 | same |
| Privacy | leak test: 602 values, 24,186 cells, 0 leaks | same, `eval/leak_test.py` |
| Real-model messages (25) | 14 drafted, 11 to a person, 0 fallback, 1 validator block | same, section 4 |
| Cost | about $0.00021 per customer message; 500 messages a day about $3.51 a month | `docs/cost_estimate.md` |
| Time saved | about 20 min by hand to about 3 min (85%); "after" is the owner's reported figure | `docs/time_saved.md` |
| Privacy design | design note and DPIA | `docs/privacy_design_note.md`, `docs/dpia.md` |
