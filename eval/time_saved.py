"""Time-saved estimate (Step 15). python eval/time_saved.py  -> writes docs/time_saved.md
Inputs are explicit assumptions at the top; change them and rerun."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BEFORE, AFTER = 20.0, 3.0            # minutes per held-shipment question: reported by the project owner (see document)
SHARE_DRAFTED = 0.6                  # share of incoming messages that get a drafted reply (test mix: 16 of 25 = 0.64)
RATE_RM_H = 20.0                     # RM per staff hour (assumption)
WORKDAYS = 22
SYS_SECONDS = 4.6                    # measured: message to draft, reasoning off
material = json.load(open(ROOT / "eval" / "material_per_job.json"))
m, it = material["summary"], material["items_per_job"]
cost = {20: 0.1438, 100: 0.7190, 500: 3.511}          # USD per month, from docs/cost_estimate.md
FX = 4.1

save = BEFORE - AFTER
cases = [("Cautious", 15.0, 4.0), ("Likely (reported)", BEFORE, AFTER), ("Hard job with conflicting evidence", 30.0, 5.0)]
scen = [("Small forwarder", 20), ("Medium forwarder", 100), ("Busy forwarder", 500)]
rows = []
for n, msgs in scen:
    tickets = msgs * SHARE_DRAFTED
    mins = tickets * save
    rows.append((n, msgs, round(tickets), mins / 60, mins / 60 * WORKDAYS, mins / 60 * RATE_RM_H * WORKDAYS, cost[msgs] * FX))

doc = f"""# Time saved (Step 15)

**One line:** answering a "why is my shipment held and what do I owe?" question takes about **{BEFORE:.0f} minutes by hand and about
{AFTER:.0f} minutes with the assistant, a saving of about {save:.0f} minutes ({save / BEFORE:.0%}) per question**, and the person still
reads, checks and approves every reply.

## 1. Before and after, per question

| Step | By hand (indicative split of the {BEFORE:.0f} min) | With the assistant |
|---|---|---|
| Read the message, find the job in the Excel tracker | about 2 min | automatic (job and customer found from the chat link and the reference) |
| Search the mailbox, open the emails for that job, spot misfiled ones | about 5.5 min | automatic (emails linked to the job; misfiled ones flagged) |
| Check customs, permit and charge tables | about 2.5 min | automatic |
| Work out demurrage and detention from the tariff | about 4.5 min | automatic, in code (same answer every time) |
| Check the procedure and what must not be promised | about 2.5 min | automatic (rules are applied and checked by the validator) |
| Write the reply | about 3 min | draft written (about {SYS_SECONDS} s, measured) |
| **Person: read the draft, check the evidence, edit if needed, approve** | (part of the above) | **about {AFTER:.0f} min** |
| **Total** | **about {BEFORE:.0f} min** | **about {AFTER:.0f} min** |

**Where the numbers come from, honestly:**
* **Before ({BEFORE:.0f} min):** the project owner's estimate of the manual way. It is an estimate, not a stopwatch measurement. The split between the steps
  is indicative only; the total is the figure that matters. It is plausible because the work is a search: per job a person has to go through
  about **{it['mean']:.0f} items on average (up to {it['max']})**: {m['emails']['mean']:.0f} emails, {m['docs']['mean']:.0f} documents (many scanned), {m['charge_lines']['mean']:.0f} charge lines,
  {m['customs_permits']['mean']:.1f} customs and permit rows and a tracker row, found among 575 emails and 497 documents (`eval/material_per_job.json`).
  In 24 of our 30 labelled shipments there was a trap (a misfiled email, a wrong tracker remark or conflicting evidence).
* **After ({AFTER:.0f} min):** reported by the project owner after trying the prototype on test tickets; one figure, not a log of separate timings.
  The system's own part, from message to draft, is measured: about {SYS_SECONDS} s.
* Nothing here was measured on real staff in a real office. Test data, one reviewer.

## 2. Range

| Case | By hand | With the assistant | Saved per question |
|---|---|---|---|
""" + "\n".join(f"| {n} | {b:.0f} min | {a:.0f} min | {b - a:.0f} min |" for n, b, a in cases) + f"""

## 3. Per day and per month

Assumptions: {SHARE_DRAFTED:.0%} of incoming messages end up with a drafted reply (in our 25-message test, 16 of 25 did); the other messages (unknown chats,
injections, no reference) still need a person, and we count **no saving** on them; {WORKDAYS} working days a month; a staff hour is valued at RM {RATE_RM_H:.0f}
(an assumption, replace with the real figure).

| Scenario | Messages / day | Drafted replies / day | Hours saved / day | Hours saved / month | Value / month | Model fees / month |
|---|---|---|---|---|---|---|
""" + "\n".join(f"| {n} | {a} | {b} | {c:.1f} | {d:.0f} | RM {e:,.0f} | RM {g:,.2f} |" for n, a, b, c, d, e, g in rows) + f"""

The busy case (500 messages a day) would need roughly a dozen people doing the work by hand, so read it as "capacity freed", not as a real saving
for a forwarder of that size. In all cases the model fees are a tiny fraction of the value of the time (see `docs/cost_estimate.md`).

## 4. What time does not show

* **Quality:** the amounts come from code, not from memory; misfiled emails are flagged instead of trusted; every statement carries its source; the same question gets the same evidence every time.
* **Speed to the customer:** the first draft is ready in seconds, so a reply no longer waits for someone to start digging.
* **Risk shifted, not removed:** a person must still read the evidence. A reviewer who approves without reading would lose the saving **and** the safety. The tool shows the evidence next to the draft to make checking quick.
* **Harder jobs:** with conflicting evidence the review takes longer than {AFTER:.0f} min (the "hard job" row), but so does the manual way.

## 5. Limits

* The "before" is an estimate and the "after" comes from one reviewer on test data. A pilot with the real team, timing 20 or more real tickets before and after, would replace both.
* Messages that need a person from the start (about {1 - SHARE_DRAFTED:.0%}) are not counted as saved.
* The value per hour and the volumes are placeholders for the company's own figures.
"""
(ROOT / "docs" / "time_saved.md").write_text(doc, encoding="utf-8")
print(doc[:600]); print(rows)
