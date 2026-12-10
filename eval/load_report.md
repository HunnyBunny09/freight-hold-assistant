# Load and failure test (Step 12)

**What was tested.** The real backend (intake, queue, agent rules, validator, approval, sender) in a separate
process, a **fake Telegram server** (the real bot was never contacted), a temporary workflow database and a
**stand-in for the model** (only the model call is replaced: it waits 4.5 s and then fails, or fails at once).
Made-up chat ids; messages contain job numbers only. Run: `python eval/load_test.py all`
(or one scenario by name). Raw numbers: `eval/load_results/*.json`. Laptop, CPU only, one backend process.

**Message mix per burst (54 unique, 60 deliveries):** 24 linked customers asking about their own job, 12 unknown
chats asking about a job, 6 linked chats asking about *another* customer's job, 6 prompt-injection attempts,
6 greetings with no reference, and 6 messages delivered twice (Telegram does re-deliver).

## Results

| Scenario | Result |
|---|---|
| **1. Burst, instant rules mode, 1 worker** | 54/54 messages saved as tickets in 2 s; all processed in 8 s (includes the one-off agent load); 0 duplicates from the 6 re-deliveries |
| **2. Slow model (4.5 s per call, about 9 s per message, as measured live), 1 worker, 12 messages** | all 12 tickets saved in 1 s; drafts arrive one by one, the last after 111 s. **The queue absorbs the delay; intake is never blocked** |
| **3. Slow model, 4 workers, 54 messages** | tickets saved in 2 s; all processed in 72 s (about 3x faster than one worker; roughly 6 model tickets per minute per worker) |
| **4. Model down (every call fails), 2 workers** | 54/54 tickets, none lost: 23 get a rules-only draft (H11), 31 are correctly manual (12 unlinked chats, 6 wrong-customer, 6 injection, 6 no reference, 1 with not enough evidence) |
| **5. Crash and restart** | backend killed with `SIGKILL` after 6 tickets were done and 2 were being processed; 10 more messages sent while it was down. After restart: **30/30 tickets, 0 lost, 0 duplicated**, all processed 41 s after restart (stale limit set to 3 s for the test; **default is 10 minutes**, see below) |
| **6. Approve and send with faults** | 4 people approve the same 30 tickets at once, Telegram fails 15 % of sends (HTTP 500), loses 10 % of answers, is slow, and the backend is killed during sending. Result: **exactly one approval per ticket (90 of 120 attempts refused), no reply delivered twice**, 27 sent, 3 flagged "check Telegram" for a person |

**Safety rules held under load in every scenario:** 0 tickets for an unknown chat got a draft; 0 drafts named a job
belonging to another customer; 0 duplicate tickets.

## Bugs the load test found (fixed, logged in `error_log.md`)

1. **Two or more agent workers broke the agent** (29 of 54 tickets: `H11: agent error ProgrammingError`). All threads
   shared one SQLite connection. Hidden because `AGENT_WORKERS` defaults to 1. Fixed: one read-only connection per thread.
2. **A reply could reach the customer twice.** When Telegram accepted a message but the answer was lost, the sender
   treated it as a failure and sent it again (2 of 30 tickets). Fixed: only a failure *before* Telegram got the message
   (cannot connect) is retried; an unknown result becomes "Manual reply needed: check Telegram before resending",
   the same rule as for a crash during sending. Regression test added.
3. **Approvals were not atomic**: 62 approvals went through for 30 tickets, so the audit log had duplicates and the
   later edit silently won. Fixed: approve and reject are a single conditional update; the second person is told
   "someone else has just handled this ticket".

## Limits, stated honestly

* **Scale.** One laptop, one backend process, SQLite (one writer at a time), polling every 3 s. The test used 54 messages at
  once. A forwarder's real volume is likely tens of messages per day, far below this; hundreds per hour would still
  queue within minutes, not fail. Beyond that the plan is PostgreSQL and more than one backend (improvement plan, not built).
* **The model was simulated.** Real OpenAI rate limits (HTTP 429), real timeouts and real cost under load were not
  tested. The queue caps concurrent model calls at `AGENT_WORKERS` and a failed call falls back to rules (H11).
* **Crash recovery takes up to 10 minutes** by default: a ticket that was being processed at the crash is retried after
  `PROCESSING_STALE_MINUTES` (default 10). The delay prevents a second worker from stealing a ticket that is still
  running. The crash test used 3 seconds and says so. Nothing is lost during the wait; a person sees the ticket as "Processing".
* **At most once, not exactly once.** A reply whose result is unknown is held for a person, so a customer may rarely get
  nothing until staff check Telegram; they never get the same message twice automatically.
* Not tested: Telegram down for hours, a full disk, many browsers at once, the real Telegram send limits.
