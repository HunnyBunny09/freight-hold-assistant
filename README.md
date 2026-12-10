# freight-hold-assistant

- Author: Nur Hannani Hanis (individual project, SHRDC GenAI Capstone 2)
- Repository: https://github.com/HunnyBunny09/freight-hold-assistant

**An AI helper that tells a freight forwarder's staff why a customer's container is held or charged, shows the evidence, and drafts the reply. A person always checks and approves it before anything is sent.**

> Capstone 2, SHRDC GenAI. All data in the scenario is fictional but is treated as real personal data
> under Malaysia's PDPA 2010 (amended 2024). **No project data is in this repository.**

**Demo video (3 minutes or less, no personal data):** _to be added: the video plays here once recorded (Step 19)._

**Documents:** [design](docs/design.md) · [assumptions](ASSUMPTIONS.md) · [privacy design note](docs/privacy_design_note.md) · [DPIA](docs/dpia.md) ·
[final evaluation](eval/final_report.md) · [load and failure test](eval/load_report.md) · [cost estimate](docs/cost_estimate.md) ·
[time saved](docs/time_saved.md) · [error log](eval/error_log.md)

## What this is about (in plain words)

### The background
Selat Bestari Logistics Sdn Bhd (a made-up company in this project) moves containers in and out of Port Klang and handles the customs paperwork for its customers.
A container can be **held** or **delayed** for many reasons: Customs asks a question about the goods, a permit has not arrived, the import duty has not been paid, the papers
do not match, a delivery order has not been released, the ship is late, the port is crowded, or the customer or the lorry is not ready.
When a container waits too long at the port, the shipping line charges **demurrage and detention (D&D)**: a daily fee for keeping the container or its box.

### The problem
Customers (and the company's own sales team) keep asking by chat:
* **"Why is my container held?"**
* **"Why was I charged D&D, and whose fault is it?"**

The answer is not stored in one place. A staff member has to open the job system, the customs portal, permit status, the shipping line's emails, scanned documents and an Excel tracker,
one after the other, then work out the charges by hand and write a reply. That takes about **20 minutes** a question, it depends on memory of the company rules,
and mistakes are easy: an email filed under the wrong job, two documents that disagree, a day counted twice. Wrong answers cost customers money and trust.

On top of that, the files contain **personal data** (names, phone numbers, identity card numbers, bank accounts). Malaysia's data protection law (PDPA 2010, amended 2024) says that must be handled with care,
which makes it risky to simply paste everything into an AI service.

### What we built to solve it
| The problem | What this system does |
|---|---|
| Information is scattered across many places | Collects the emails, documents (including scans), tracker and records for a job and links them together by job, bill of lading and container number |
| Working out *why* takes long and depends on memory | Finds the most likely cause, shows a timeline and points to the exact email, document or field that proves it. If the evidence is missing or conflicting it says so instead of guessing |
| D&D sums go wrong | The money and day counts are calculated by ordinary code (not by the AI), split by cause and by who is responsible |
| Staff do not remember every company rule | Answers questions about procedures and past cases, always naming the document, section and page, and using only the current version |
| Replies are slow and inconsistent | Reads the customer's Telegram message, drafts a polite reply with its sources, and puts it in front of a person |
| An AI can say something wrong or unsafe | The AI only words the reply from facts the code has already checked. A checker rejects anything not backed by those facts, and **a person approves, edits or rejects every reply** |
| Personal data and the AI | Personal details are replaced with labels such as `[PERSON_07]` **before** anything reaches the AI. The real values never leave the company's computer |

**How this answers the problem statement of the course (Capstone 2):** it does the two jobs asked for, in one system: (1) *shipment answers* (cause, timeline, evidence, D&D in code, scanned and mismatched documents,
"not enough evidence" when true) and (2) *procedures and closed cases* with citations. It reads Telegram messages and *proposes* replies that a person decides on, has roles for operations staff, supervisors and admins,
and follows the PDPA expectations (masking, leak test, impact assessment, breach plan). All the evidence for this is under [Results at a glance](#results-at-a-glance).

### How a question gets answered
1. A customer writes on Telegram, for example *"Why is IM260028 held?"*
2. The system checks who is asking. Shipment details go **only** to the customer that owns the shipment.
3. Ordinary code gathers the evidence and calculates the charges.
4. Personal details are masked, and the AI writes a short, polite reply using only those facts.
5. A checker tests the reply against the facts. A staff member sees the reply **with its evidence beside it**, then approves, edits or rejects it.
6. Only after approval is the reply sent. Everything is recorded in an audit log.

## What the AI is given, and what it never sees

Only one part of the system uses an outside AI service: a language model (`gpt-6-luna` from OpenAI). It is used to understand the question and to word the reply.
It does **not** find the cause, calculate money, choose who to reply to, or send anything.

**Sent to the AI model (always masked first):**
| What | Why |
|---|---|
| The customer's question, with personal details replaced by labels | To understand what is being asked, and in which language |
| The facts the code already worked out: cause, who is responsible, timeline, days and amounts of D&D | So the reply states them exactly |
| Short excerpts of the evidence (emails, remarks) with personal details replaced by labels | So the reply can point to the source |
| The text of the matching company procedure, and past cases (marked "history only, not a rule") | To answer staff questions with a citation |
| The company's writing rules ("never promise a date", "never mention other customers") | To keep replies safe |

Job numbers, container numbers, vessel names, dates, amounts and company names are sent as they are: they are business information, not personal data about a person.

**Never sent to the AI model:**
* Names of people, phone numbers, email addresses, identity card numbers, bank account numbers, addresses and vehicle plates: replaced by labels, and the list that turns labels back into real values stays on the company's computer
* Identity card copies and scanned images: they are read on the company's own computer only, and ID documents are withheld completely
* The customer list (party master) and the Telegram contact list
* The customer's original, unmasked message
* Passwords, keys and tokens

A last safety check refuses to call the AI at all if any personal-data pattern is still found in what is about to be sent. We tested this: 602 known personal values, 0 found in what the AI could see ([leak test](eval/final_report.md)).

**What reads the data at each step (not all of it is "the AI"):**
| Step | Who or what reads it | Where it runs |
|---|---|---|
| Reading scanned documents | OCR program (Tesseract) | The company's computer only |
| Finding personal data to mask | Privacy tools (Presidio, a language tool called spaCy) | The company's computer only |
| Searching procedures and cases by meaning | A small search model (fastembed), which reads the *masked* text | The company's computer only |
| Finding the cause, timeline and charges | Ordinary rules and code | The company's computer only |
| Understanding the question, wording the reply, answering staff questions | The language model (OpenAI) | **Outside**, receives masked text only |
| Delivering the reply | Telegram (the customer's own conversation) | **Outside**, the customer chose this channel |

Two honest limits: masking is not perfect, which is why a person reads every reply and why the leak test is run again on any new data; and we have not yet confirmed the AI provider's data terms
for real customers (see the [privacy note](docs/privacy_design_note.md) and [DPIA](docs/dpia.md)).

## GitHub "About" box (the short description on the repository page)

**Description:** *AI helper for a freight forwarder: explains why a container is held or charged, with evidence and sources, and drafts customer replies that a person approves. Personal data is masked before any AI step.*

**Topics:** `genai` `rag` `llm` `fastapi` `nuxt` `langgraph` `pdpa` `logistics` `telegram-bot` `human-in-the-loop` `privacy` `ocr`

## Status
- [x] Project skeleton
- [x] Data layer and linking (OCR, cleaning, linking: `backend/pipeline/`)
- [x] Privacy gateway + leak test (`backend/app/privacy.py`, `eval/leak_test.py`)
- [x] Evidence engine: cause, timeline, D&D, document mismatches (`backend/app/engine/`)
- [x] Procedures and closed cases RAG, masked index, keyword comparison (`backend/app/rag/`)
- [x] Agent: identity, screening, masking, understanding, evidence + search, draft, validation (`backend/app/agent/`, `prompts/`)
- [x] Backend: tickets, Telegram intake, approval, roles, reminders, staff chatbot API, audit log (`backend/app/api/`, tests in `backend/tests/`)
- [x] Staff screens: sign-in, tickets with evidence and citations, approval, badge, chatbot, supervisor dashboard and audit, admin users and Telegram links (`frontend/`)
- [x] Held-out evaluation, load and failure test (`eval/`)
- [x] Cost estimate and time-saved estimate (`docs/`)
- [x] Privacy design note, DPIA, cross-border assessment (`docs/`)
- [x] Design document with architecture diagram (`docs/design.md`)
- [ ] Public repository, masked run log, demo video

## How to run

1. Python 3.12, then in this folder:
   ```
   py -3.12 -m venv .venv
   .venv\Scripts\activate
   pip install -r backend\requirements.txt
   python -m spacy download en_core_web_lg
   copy .env.example .env      (then fill in your own values)
   ```
2. Install **Tesseract OCR** and **Poppler** and put both on PATH (needed to read scanned PDFs).
3. Download the local embedding model once (about 220 MB, saved in `data/models`, never published):
   ```
   python backend\pipeline\download_model.py
   ```
4. Put the course data folder `Capstone2_student` next to this repository (setting `DATA_DIR`), then build:
   ```
   cd backend
   python -m pipeline.extract_pdfs      # text + OCR of every PDF
   python -m pipeline.load_exports      # clean the legacy exports and the Excel tracker
   python -m pipeline.link_all          # link emails and documents to jobs
   python -m pipeline.build_ai_view     # privacy gateway: masked copy for the AI
   python -m pipeline.build_rag_index   # masked search index over procedures and closed cases
   cd ..
   python eval/leak_test.py --source data/shipments.db --vault data/vault.db --target data/ai_view.db --logs data/index
   ```

5. Start the backend (API + background worker), after the legacy system is running (`system_start.bat`):
   ```
   cd backend
   python -m app.api.manage seed-demo        # demo staff accounts; passwords are shown once
   python -m app.api.manage link-test-chats  # links simulator chats: chat id -> customer id only
   uvicorn app.api.main:app --port 8000
   ```
   API documentation: http://127.0.0.1:8000/docs. Tests: `cd backend && pytest -q`.
6. Start the staff screens (Node.js 18+), in a second terminal:
   ```
   cd frontend
   npm install
   npm run dev
   ```
   Open **http://127.0.0.1:3000** and sign in with a demo account. Use **Demo mode** (top bar) for screenshots and the video: data is shown masked.

## Design choices (and why)

| Choice | Why |
|---|---|
| **Tesseract OCR, run locally** | Scanned documents, including identity card copies, never leave the machine. Rotation is chosen by OCR confidence, because Tesseract's own orientation guess was wrong on sparse pages. |
| **Microsoft Presidio + Malaysian rules + known-value deny-lists** | Presidio is built for US data; custom recognisers add Malaysian IC numbers, +60 phones, bank accounts, vehicle plates and Malay/Indian name patterns (bin, binti, a/l, a/p). Exact deny-lists catch every name we already know. |
| **Separate masked database (`ai_view.db`)** | The AI's tools can only open this database, so the party master, ID cards and Telegram contacts cannot reach a model by construction. |
| **Rule-based evidence engine; D&D in code** | The README requires the arithmetic in code. Rules give the same answer every time with a source for every claim, and handle the planted traps (misfiled emails, wrong tracker remarks). The AI is used where language matters: understanding messages and writing replies. |
| **fastembed + a local multilingual model** (`paraphrase-multilingual-MiniLM-L12-v2`) for semantic search | *What it is:* fastembed runs an embedding model on this computer with ONNX Runtime. It turns each text into a vector of 384 numbers, so texts with similar meaning are close together even when the words differ (for example a Malay question and an English procedure). *Why:* (1) **privacy**: no text leaves the machine to be indexed, so there is no cross-border transfer for search; (2) **runs on a normal CPU laptop**: no GPU and no PyTorch install, and all 305 pieces embed in seconds; (3) **multilingual**: understands Malay and English, which the closed cases and customer messages mix. *Alternatives considered:* sentence-transformers (same model but needs PyTorch, much heavier), OpenAI embeddings (good quality, but text would go overseas and it costs money), ChromaDB's default embedder (English only). |
| **numpy instead of a vector database** | About 300 vectors: a plain matrix search is instant, easy to explain and one less dependency. |
| **One search piece per numbered rule** (3.1, 3.2 …) | Citations point to the exact rule and its own page (e.g. *SOP-IMP-04 v3 §7.1, p.4*). On our dev questions this raised "right rule first" from 50 % to 88 %. |
| **Meaning-based search by default; keyword and hybrid only as comparisons** | On our dev questions: keyword (BM25) found the right section in the top 3 for 50 %, meaning-based for 100 %, hybrid 88 % (keyword noise pushed good results down). Superseded versions are excluded in every mode. |
| **"No matching procedure or case" thresholds**, separate for procedures and cases | One shared threshold failed because long closed-case texts are vaguely similar to anything. Set on dev questions only; the margin is thin (0.501 vs 0.542), noted as a limitation. Closed cases are shown only with a matching procedure or when the question asks about the past. |
| **"Never say" rules always in the prompt, not retrieved** | POL-02 §3 and POL-01 §4.3 are absolute rules; the small local model did not always rank them first, so they are fixed guardrails. |
| **LangGraph agent with fixed steps** | identify → screen → mask → understand → resolve → gather → draft → validate → decide. Code decides identity, ownership, safety, facts, numbers and the final status; the model only reads the message and words the reply. Each step is timed (used for the time-saved estimate). |
| **LiteLLM as the only door to the model** | One function (`call_llm`) refuses unmasked text, records prompt version, tokens, cost and latency in a masked trace log, applies timeouts and retries, and drops settings a model does not support, so the model is a setting in `.env`. |
| **Prompts as versioned files** (`prompts/<name>_v<N>.md`) | Every trace records the prompt version and hash. v1 → v2 of the draft prompt was a measured change (see `eval/error_log.md`). |
| **Validator after the model** | A draft is rejected if its cause differs from the evidence engine, a source was not provided, an amount, day count or date is not in the facts, it promises a date/waiver/refund, or it contains personal data. One retry with the errors, then manual hand-over. |
| **Rules-only fallback writer** | If the model is down or slow, a plain reply is assembled from the same facts and passes the same validator (hand-over rule H11). |
| **FastAPI backend, roles checked on every route** | `require_roles(...)` on each endpoint: a direct request cannot do what a screen hides (tested: admin cannot approve, ops cannot manage users or read the audit log, nobody signed out can open a cited PDF). |
| **Session in an httpOnly, SameSite=Strict cookie; bcrypt passwords** | JavaScript cannot read the session; a weak or missing `JWT_SECRET` stops the app from starting. |
| **Telegram polling, not a webhook** | Works on a laptop with no public address, for both the simulator and real Telegram (`TELEGRAM_API_BASE` is a setting). |
| **Ticket saved before processing; unique Telegram update id; offset saved after the ticket** | A message is never lost or turned into two tickets, even after a crash (tested). |
| **Database queue + `AGENT_WORKERS`** | Messages wait in the database and are processed a few at a time, so many customers at once cannot overload the model; the API stays fast. |
| **Approval → status claim → send** | Only approved replies are sent; the send is claimed with a status change so it happens once; a crash during sending is flagged for a person, never re-sent automatically. |
| **Ownership check at approval and at send time** | Every job, B/L or container in a reply must belong to the customer linked to that chat (found by a test: a linked chat of another customer could otherwise get details). |
| **Reminder flag stored on the ticket** | One email per ticket after `REVIEW_REMINDER_MINUTES`, even across restarts; the email has only a link, no customer data. |
| **Nuxt staff screens, one address** | The browser talks only to Nuxt (port 3000); `/api` and `/files` are forwarded to the backend, so the session cookie can be strict (SameSite=Strict, httpOnly). Screens hide what a role cannot do, but every permission is enforced again by the backend. |
| **Demo mode** | Shows the stored masked data (tokens, shortened chat ids) instead of re-identified names, so screenshots and the video contain no personal data. |
| **Supervisor dashboard** (README bonus) | Overdue count, median review time, message-to-reply time, share drafted by the assistant, most common causes. |
| **Staff chatbot: tickets answered by code, procedures by retrieval** | Ticket answers come from the database within the user's role (no model, no leakage across roles); procedure answers cite only retrieved rules. |

## Who does what

Customers write on Telegram. The assistant finds the evidence and proposes a reply. An Operations executive reviews and approves; a Supervisor handles
flagged cases and sees the dashboard and audit log; an Admin manages users and Telegram links (and cannot see tickets). Plain code does identity,
ownership, evidence, amounts and checks; the AI model only understands the question and words the reply from masked facts; a person decides.
Details and the AI / code / person table: [docs/design.md](docs/design.md).

## Architecture and data flow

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

Left of the model provider and Telegram everything runs on the company's machine. What crosses the boundary: masked text to the model provider, and the
customer's own conversation through Telegram.

## Roles

| Role | Can do | Cannot do |
|---|---|---|
| Operations executive | See tickets assigned to them or unassigned; read evidence and sources; edit, approve or reject a draft; use the staff chatbot | See other people's tickets; manage users; see the audit log |
| Supervisor | Everything an operations executive can, for all tickets; reassign; dashboard; audit log | Manage users and Telegram links |
| Admin | Manage users, roles and Telegram chat links | See ticket content, approve or send replies |

Every permission is checked on the server; the screens only hide what a role cannot do.

## Example

Customer message on Telegram: *"Why is IM260028 held?"* The linked customer gets a draft like the one in [logs/sample_run_masked.md](logs/sample_run_masked.md): the model
saw only masked facts (cause `CUSTOMS_HS_QUERY`, the timeline, D&D RM2,050.00 over 5 chargeable days split by cause), the validator checked every amount and source, and a
person approved it before it was sent. The staff screen shows the evidence, the timeline and the D&D split beside the draft.

## Time saved

| Step | Before (minutes) | After (minutes) |
|---|---|---|
| Read the message, find the job in the tracker | 2 | automatic |
| Search the mailbox, open and sort the emails | 5.5 | automatic |
| Check customs, permit and charge tables | 2.5 | automatic |
| Work out D&D from the tariff | 4.5 | automatic (code) |
| Check the procedure and what must not be promised | 2.5 | automatic |
| Write the reply | 3 | draft in about 4.6 s (measured) |
| Person reads the evidence, edits if needed, approves | (in the steps above) | about 3 |
| **Total** | **about 20** | **about 3** |

Time saved: about 17 minutes per question (85%). Assumptions: the "before" is the project owner's estimate and the split between steps is indicative; the "after" is the
owner's reported figure from trying the prototype on test tickets, not a stopwatch log; the system's own part (4.6 s) is measured. See [docs/time_saved.md](docs/time_saved.md).

## Results at a glance

| Topic | Result (details in the linked file) |
|---|---|
| Held-out shipments (18, scored once after a freeze) | cause 17/18, evidence 100%, D&D total 18/18, D&D split 17/18, draft-or-person 18/18 ([report](eval/final_report.md)) |
| Retrieval, compared with keyword search | right document at rank 1: meaning-based 8/8, keyword 7/8; right rule in top 3: 6/8, 6/8, hybrid 7/8; 0 superseded versions returned |
| Privacy leak test | 602 known personal values, 24,186 cells: 0 leaks |
| Real model on 25 messages | 14 drafted, 11 sent to a person, 1 draft blocked by the validator |
| Load and failure | 54 messages saved in 2 s; crash: 30 of 30 recovered; lost or duplicate replies: 0 ([report](eval/load_report.md)) |
| Cost | about $0.00021 per customer message; 500 a day about $3.51 a month ([estimate](docs/cost_estimate.md)) |
| Time saved | about 20 min by hand to about 3 min with the assistant (85%) ([estimate](docs/time_saved.md)) |

## Assumptions

All assumptions are in [ASSUMPTIONS.md](ASSUMPTIONS.md) (A1 to A17): the scenario date is fixed (A1), dates are day-first (A2), a hold lasts until the release it blocks
(A13), holds on one job are allocated in time order (A14), a tracker remark with no support is a claim, not evidence (A16). **A17 is an open question for
the business owner:** when does a duty hold start? It is the cause of our one held-out error.

## What is built and what is only designed

| Built and tested | Built, lightly tested | Only designed (not built) |
|---|---|---|
| OCR, linking, masking gateway, leak test, evidence engine, RAG with citations, agent with validator and fallback, tickets, approval, atomic send, roles, audit, reminder email, staff chatbot, load and failure harness | Injection resistance for text inside emails and documents; Demo mode; supervisor dashboard | Retention delete job; customer access and correction procedure; privacy notice and Telegram welcome text; HTTPS; disk encryption; cache of model answers; DPO appointment; real provider contract terms; breach drill |

## Risks and limits

* **Masking is probabilistic.** The leak test shows our known values did not leak, not that no new kind of value ever will. The outgoing guard and the human review are the next lines.
* **The model provider's data terms and location were not checked.** The cross-border assessment is conditional until they are ([DPIA](docs/dpia.md), part C).
* **Telegram is not end-to-end encrypted.** Do not send IC copies or bank details over it.
* **Small test sets.** 18 shipments and 10 retrieval questions: one case moves a rate by 5 to 10 points. The model part was run once on 25 messages and shows behaviour, not a rate.
* **Time saved.** The "before" is an estimate and the "after" is a reported figure from one reviewer on test data, not a stopwatch log.
* **Over-reliance.** If a reviewer approves without reading the evidence, the safety and the saving are both lost.

## When not to trust the answer

* When the screen says a person is needed, or the ticket shows "Manual reply needed": the assistant could not support a reply.
* When two sources disagree or evidence is missing: it says so and does not guess. Read the evidence list before approving.
* When the D&D split depends on when a duty hold started (A17): the total is reliable, the split is not.
* When the document check says "not checked": it found no mismatch because it could not look (it caught 4 of 8 email-confirmed mismatches).
* For a procedure answer without a citation, or a citation whose page does not match: do not rely on it. Closed cases are history, not rules.
* For any customer whose chat is not linked, or any change in company rules after the indexed versions.

## Improvement plan (not built)

1. **Pilot with the real team** and time 20 or more real tickets before and after, replacing the estimated times and the 60% drafted share.
2. **Settle A17** with the business owner, then re-run the held-out set as a new frozen set; add more test cases around holds that overlap.
3. **Raise rule-level retrieval** (4 of 8 right rule at rank 1): add a small re-ranking step and measure it on a fresh question set.
4. **Document mismatch recall** (4 of 8): read more fields in scanned documents and add a "not checked" list for the reviewer.
5. **Privacy:** build the retention delete job, a subject-access procedure and the customer notice; confirm the model provider's terms; enable disk encryption; add HTTPS.
6. **Operations:** a cache for repeated answers, a dashboard for queue length and model latency, and an alert when the reminder email fails.
7. **Later:** a local model for the most sensitive steps with a measured comparison; a customer feedback button.

## Settings that matter

`LLM_MODEL`, `LLM_REASONING_EFFORT` (default `none`, measured), `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `AGENT_WORKERS`, `PROCESSING_STALE_MINUTES`,
`REVIEW_REMINDER_MINUTES` (default 120), `TELEGRAM_POLL_SECONDS`, `TODAY` (scenario clock). Helper commands: `python -m pipeline.check_bot` (bot connected,
token never printed), `python -m app.api.manage reset-password --username X`. Load test: `python eval/load_test.py all`.

## AI assistance

The code, prompts and documents were written with **Claude (Anthropic)** as a coding and writing assistant, under my direction: I set the requirements, reviewed each step
before it was built, ran the system and the tests on my own computer, and made the decisions listed in `ASSUMPTIONS.md` and `eval/error_log.md`. While building, the assistant
worked inside my project folder and ran the data pipeline, the evidence engine and the tests locally, so it could read project files. That is a development-time exposure
and is separate from the running system's design, in which a model sees masked text only. For real customer data this would have to be avoided or covered by the assistant
provider's terms ([DPIA](docs/dpia.md), risk R15). The running system calls `gpt-6-luna` (OpenAI) through LiteLLM with masked prompts only. I can explain every part of the code and each choice.

## Repository, licence and data

MIT licence (`LICENSE`). The repository holds code, prompts, documents and evaluation summaries only. Company files, exports, emails, PDFs, the tracker,
the vault, the indexes, unmasked logs and `.env` are git-ignored and never published. Test data is treated as real personal data.
