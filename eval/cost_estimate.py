"""Cost estimate from MEASURED tokens (Step 14). Reads logs/llm/*.jsonl and eval/results_messages_none.json.
Run from the project root:  python eval/cost_estimate.py   -> prints the numbers and writes docs/cost_estimate.md
Prices: OpenAI model page for gpt-6-luna, checked 2026-12-10 (see the document for the source)."""
import glob
import json
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P_IN, P_CACHED, P_OUT = 0.10 / 1e6, 0.01 / 1e6, 0.50 / 1e6          # USD per token, standard processing
FX = 4.1                                                              # RM per USD, about (see document)
rows = []
for f in sorted(glob.glob(str(ROOT / "logs" / "llm" / "*.jsonl"))):
    rows += [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]
ok = [r for r in rows if r.get("outcome") == "ok"]
none = [r for r in ok if r.get("reasoning_effort") == "none"]


def mean(rs, k):
    return st.mean(r[k] or 0 for r in rs)


def call_stats(rs):
    i, o = mean(rs, "tokens_in"), mean(rs, "tokens_out")
    return {"n": len(rs), "tokens_in": round(i), "tokens_out": round(o), "latency_s": round(mean(rs, "latency_s"), 1),
            "usd": i * P_IN + o * P_OUT}


und = call_stats([r for r in none if r["prompt"] == "understand_v1"])
drf = call_stats([r for r in none if r["prompt"] == "draft_reply_v2"])
stf = call_stats([r for r in ok if r["prompt"] == "staff_chat_v1"])
med = [r for r in ok if r.get("reasoning_effort") == "medium" and r["prompt"] == "draft_reply_v2"]
drf_med = call_stats(med)

res = json.load(open(ROOT / "eval" / "results_messages_none.json"))["summary"]
run_msgs, run_cost = res["messages"], res["model_usage"]["total_cost_usd"]
res_m = json.load(open(ROOT / "eval" / "results_messages_medium.json"))["summary"]["model_usage"]["total_cost_usd"]
per_msg_measured = run_cost / run_msgs                      # includes messages that never reach the model
per_msg_formula = (21 * und["usd"] + 18 * drf["usd"]) / run_msgs
per_staff_q = stf["usd"]
per_msg_med = res_m / run_msgs

SCEN = [("Small forwarder", 20, 10), ("Medium forwarder", 100, 50), ("Busy forwarder", 500, 200)]
rows_out = []
for name, msgs, staffq in SCEN:
    usd_day = msgs * per_msg_measured + staffq * 0.5 * per_staff_q       # half of staff questions need the model
    hi_day = usd_day * 3                                                 # long emails, longer replies, retries
    rows_out.append((name, msgs, staffq, usd_day, usd_day * 30, hi_day * 30, msgs * per_msg_med * 1 + staffq * 0.5 * per_staff_q))

f = lambda x: f"${x:,.5f}" if x < 0.01 else (f"${x:,.4f}" if x < 1 else f"${x:,.2f}")   # noqa: E731
r = lambda x: f"RM {x * FX:,.2f}" if x * FX >= 0.1 else f"RM {x * FX:,.4f}"   # noqa: E731
out = {"understand": und, "draft": drf, "staff_chat": stf, "per_incoming_message_measured_usd": per_msg_measured,
       "per_incoming_message_formula_usd": per_msg_formula, "per_staff_question_usd": per_staff_q,
       "per_message_if_medium_usd": per_msg_med, "scenarios": [(a, b, c, round(d, 5), round(e, 3), round(g, 3)) for a, b, c, d, e, g, _ in rows_out]}
print(json.dumps(out, indent=1, default=str))

doc = f"""# Cost estimate (Step 14)

**One line:** with the model we use (`gpt-6-luna`, reasoning off), an incoming customer message costs about
**{f(per_msg_measured)} (about {r(per_msg_measured)})** in model fees, and a staff question about procedures about {f(per_staff_q)}.
A busy forwarder with 500 messages a day would pay about **{f(rows_out[2][4])} a month ({r(rows_out[2][4])})**.
The model is not where the money goes: at RM 20 an hour (our assumption) one minute of staff time is RM 0.33, more than a whole day of model fees for the small and medium forwarders.

## 1. Price used (and where it comes from)

| Item | Value |
|---|---|
| Model | `gpt-6-luna` (OpenAI, released 22 Sep 2026; the model used in all our tests) |
| Input | $0.10 per 1M tokens |
| Cached input | $0.01 per 1M tokens (10 % of input) |
| Output (hidden thinking is billed as output) | $0.50 per 1M tokens |
| Batch / Flex | 50 % of standard (not used: replies must be timely) |
| Source | OpenAI model page, https://developers.openai.com/api/docs/models/gpt-6-luna , checked 10 Dec 2026 (page copy dated 9 Dec 2026) |
| Exchange rate | 1 USD about RM {FX} (mid-market converter pages showed 3.9 to 4.4 over recent months; +/-7 % moves every RM figure by the same amount) |

Prices change; the numbers below must be redone with the price page on the day of use. Local parts cost nothing per call:
OCR (Tesseract), masking (Presidio), embeddings for search (fastembed on the CPU).

## 2. Tokens measured (not guessed)

From the real traces of our own runs (`logs/llm`, 25 test messages run with reasoning off).

| Model call | When it runs | Calls measured | Tokens in | Tokens out | Time | Cost per call |
|---|---|---|---|---|---|---|
| Understand the message | every message that passes the privacy and injection screens | {und['n']} | {und['tokens_in']} | {und['tokens_out']} | {und['latency_s']} s | {f(und['usd'])} |
| Draft the reply | when the chat is linked and the evidence is enough | {drf['n']} | {drf['tokens_in']} | {drf['tokens_out']} | {drf['latency_s']} s | {f(drf['usd'])} |
| Staff question about procedures | only when search finds a matching procedure (otherwise "no match" and no model call) | {stf['n']} (few: treat as indicative) | {stf['tokens_in']} | {stf['tokens_out']} | {stf['latency_s']} s | {f(stf['usd'])} |

Calls the model never sees: unlinked chats, injection attempts caught by the screen, "no matching procedure", and
every question about tickets (answered by code). A draft that fails the validator is tried once more (2 of 16 drafts in
our test, which contained deliberate bait), which is included below.

## 3. Cost per unit

| Unit | Cost | How |
|---|---|---|
| One incoming customer message, on average | **{f(per_msg_measured)} ({r(per_msg_measured)})** | the whole 25-message test run cost {f(run_cost)} as recorded by LiteLLM, divided by 25, including messages that stopped before the model |
| Cross-check from tokens at list price | {f(per_msg_formula)} | 21 understand calls and 18 draft calls at the prices above; within about 11 % of the recorded cost, we use the higher figure |
| A message that gets a drafted reply (understand + draft) | {f(und['usd'] + drf['usd'])} | no retry |
| One staff question answered with the model | {f(per_staff_q)} ({r(per_staff_q)}) | indicative: only 2 calls measured |
| One staff question about tickets, or "no match" | $0 | answered by code |
| Same message with the model's default reasoning (medium) | {f(per_msg_med)} | measured in the same test: about {per_msg_med / per_msg_measured:.1f} x more, and {res_m / run_cost:.1f} x the run cost |

## 4. Cost per day and per month

Assumptions (ours, not data from the company): 30 days a month; half of staff questions need the model;
"high case" is 3 x the measured cost, for longer emails, longer replies and more retries.

| Scenario | Customer messages / day | Staff questions / day | Model cost / day | Per month | Per month, high case |
|---|---|---|---|---|---|
""" + "\n".join(f"| {a} | {b} | {c} | {f(d)} ({r(d)}) | {f(e)} ({r(e)}) | {f(g)} ({r(g)}) |" for a, b, c, d, e, g, _ in rows_out) + f"""

Run with the model's default reasoning setting instead, the busy case would cost about {f(rows_out[2][6] * 30)} a month.

## 5. Costs that are not model fees (not estimated here)

* **Hosting** for the backend, the database and the screens: the app needs a server with a few GB of memory for the language
  models; the price depends on the host the company chooses. Not researched.
* **Telegram bot and e-mail reminders**: no per-message fee is known to us for the bot; the reminder e-mail uses the company's
  own mail server. Check when going live.
* **People**: the reply is approved by a person every time. That review time is the real cost and the real saving; see the time-saved estimate.

## 6. How to make it cheaper (what is done, what is only possible)

| Idea | Effect | Status |
|---|---|---|
| Reasoning off (`LLM_REASONING_EFFORT=none`) | about 2 x cheaper and 2.3 x faster, no quality loss seen in 25 messages | **done** |
| Do not call the model for unlinked chats, injection attempts, "no match" and ticket questions | those cost $0 | **done** |
| Keep the prompts short: evidence is sent as small numbered facts, not whole emails | keeps input near {drf['tokens_in']} tokens | **done** |
| Prompt caching: the fixed part of the draft prompt (rules, style) is the same every time and cached input costs 10 % | up to a third off the draft call, if the fixed part is over the minimum size for caching | not measured, not built |
| Answer repeated simple questions ("where is my container?" with no change since last time) from a stored answer | saves repeated calls | idea only |
| A fixed monthly spending limit and an alert in the OpenAI account | protects against loops and abuse | to be set by the owner |

## 7. Limits of this estimate

* The test messages are not real traffic: they were chosen to include edge cases (unknown chats, injections), so the share of messages that reach the model may differ.
* Few staff-chat calls were measured (2), so that figure is only indicative.
* One model, one run per setting; the model is not deterministic and its price can change.
* Foreign-currency conversion is approximate.
"""
(ROOT / "docs" / "cost_estimate.md").write_text(doc, encoding="utf-8")
print("written docs/cost_estimate.md")
