# Time saved (Step 15)

**One line:** answering a "why is my shipment held and what do I owe?" question takes about **20 minutes by hand and about
3 minutes with the assistant, a saving of about 17 minutes (85%) per question**, and the person still
reads, checks and approves every reply.

## 1. Before and after, per question

| Step | By hand (indicative split of the 20 min) | With the assistant |
|---|---|---|
| Read the message, find the job in the Excel tracker | about 2 min | automatic (job and customer found from the chat link and the reference) |
| Search the mailbox, open the emails for that job, spot misfiled ones | about 5.5 min | automatic (emails linked to the job; misfiled ones flagged) |
| Check customs, permit and charge tables | about 2.5 min | automatic |
| Work out demurrage and detention from the tariff | about 4.5 min | automatic, in code (same answer every time) |
| Check the procedure and what must not be promised | about 2.5 min | automatic (rules are applied and checked by the validator) |
| Write the reply | about 3 min | draft written (about 4.6 s, measured) |
| **Person: read the draft, check the evidence, edit if needed, approve** | (part of the above) | **about 3 min** |
| **Total** | **about 20 min** | **about 3 min** |

**Where the numbers come from, honestly:**
* **Before (20 min):** the project owner's estimate of the manual way. It is an estimate, not a stopwatch measurement. The split between the steps
  is indicative only; the total is the figure that matters. It is plausible because the work is a search: per job a person has to go through
  about **24 items on average (up to 39)**: 7 emails, 8 documents (many scanned), 7 charge lines,
  1.5 customs and permit rows and a tracker row, found among 575 emails and 497 documents (`eval/material_per_job.json`).
  In 24 of our 30 labelled shipments there was a trap (a misfiled email, a wrong tracker remark or conflicting evidence).
* **After (3 min):** reported by the project owner after trying the prototype on test tickets; one figure, not a log of separate timings.
  The system's own part, from message to draft, is measured: about 4.6 s.
* Nothing here was measured on real staff in a real office. Test data, one reviewer.

## 2. Range

| Case | By hand | With the assistant | Saved per question |
|---|---|---|---|
| Cautious | 15 min | 4 min | 11 min |
| Likely (reported) | 20 min | 3 min | 17 min |
| Hard job with conflicting evidence | 30 min | 5 min | 25 min |

## 3. Per day and per month

Assumptions: 60% of incoming messages end up with a drafted reply (in our 25-message test, 16 of 25 did); the other messages (unknown chats,
injections, no reference) still need a person, and we count **no saving** on them; 22 working days a month; a staff hour is valued at RM 20
(an assumption, replace with the real figure).

| Scenario | Messages / day | Drafted replies / day | Hours saved / day | Hours saved / month | Value / month | Model fees / month |
|---|---|---|---|---|---|---|
| Small forwarder | 20 | 12 | 3.4 | 75 | RM 1,496 | RM 0.59 |
| Medium forwarder | 100 | 60 | 17.0 | 374 | RM 7,480 | RM 2.95 |
| Busy forwarder | 500 | 300 | 85.0 | 1870 | RM 37,400 | RM 14.40 |

The busy case (500 messages a day) would need roughly a dozen people doing the work by hand, so read it as "capacity freed", not as a real saving
for a forwarder of that size. In all cases the model fees are a tiny fraction of the value of the time (see `docs/cost_estimate.md`).

## 4. What time does not show

* **Quality:** the amounts come from code, not from memory; misfiled emails are flagged instead of trusted; every statement carries its source; the same question gets the same evidence every time.
* **Speed to the customer:** the first draft is ready in seconds, so a reply no longer waits for someone to start digging.
* **Risk shifted, not removed:** a person must still read the evidence. A reviewer who approves without reading would lose the saving **and** the safety. The tool shows the evidence next to the draft to make checking quick.
* **Harder jobs:** with conflicting evidence the review takes longer than 3 min (the "hard job" row), but so does the manual way.

## 5. Limits

* The "before" is an estimate and the "after" comes from one reviewer on test data. A pilot with the real team, timing 20 or more real tickets before and after, would replace both.
* Messages that need a person from the start (about 40%) are not counted as saved.
* The value per hour and the volumes are placeholders for the company's own figures.
