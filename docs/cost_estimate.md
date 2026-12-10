# Cost estimate (Step 14)

**One line:** with the model we use (`gpt-6-luna`, reasoning off), an incoming customer message costs about
**$0.00021 (about RM 0.0009)** in model fees, and a staff question about procedures about $0.00011.
A busy forwarder with 500 messages a day would pay about **$3.51 a month (RM 14.39)**.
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
| Exchange rate | 1 USD about RM 4.1 (mid-market converter pages showed 3.9 to 4.4 over recent months; +/-7 % moves every RM figure by the same amount) |

Prices change; the numbers below must be redone with the price page on the day of use. Local parts cost nothing per call:
OCR (Tesseract), masking (Presidio), embeddings for search (fastembed on the CPU).

## 2. Tokens measured (not guessed)

From the real traces of our own runs (`logs/llm`, 25 test messages run with reasoning off).

| Model call | When it runs | Calls measured | Tokens in | Tokens out | Time | Cost per call |
|---|---|---|---|---|---|---|
| Understand the message | every message that passes the privacy and injection screens | 21 | 225 | 53 | 1.7 s | $0.00005 |
| Draft the reply | when the chat is linked and the evidence is enough | 18 | 1228 | 169 | 2.1 s | $0.00021 |
| Staff question about procedures | only when search finds a matching procedure (otherwise "no match" and no model call) | 2 (few: treat as indicative) | 716 | 82 | 3.2 s | $0.00011 |

Calls the model never sees: unlinked chats, injection attempts caught by the screen, "no matching procedure", and
every question about tickets (answered by code). A draft that fails the validator is tried once more (2 of 16 drafts in
our test, which contained deliberate bait), which is included below.

## 3. Cost per unit

| Unit | Cost | How |
|---|---|---|
| One incoming customer message, on average | **$0.00021 (RM 0.0009)** | the whole 25-message test run cost $0.00529 as recorded by LiteLLM, divided by 25, including messages that stopped before the model |
| Cross-check from tokens at list price | $0.00019 | 21 understand calls and 18 draft calls at the prices above; within about 11 % of the recorded cost, we use the higher figure |
| A message that gets a drafted reply (understand + draft) | $0.00026 | no retry |
| One staff question answered with the model | $0.00011 (RM 0.0005) | indicative: only 2 calls measured |
| One staff question about tickets, or "no match" | $0 | answered by code |
| Same message with the model's default reasoning (medium) | $0.00042 | measured in the same test: about 2.0 x more, and 2.0 x the run cost |

## 4. Cost per day and per month

Assumptions (ours, not data from the company): 30 days a month; half of staff questions need the model;
"high case" is 3 x the measured cost, for longer emails, longer replies and more retries.

| Scenario | Customer messages / day | Staff questions / day | Model cost / day | Per month | Per month, high case |
|---|---|---|---|---|---|
| Small forwarder | 20 | 10 | $0.00479 (RM 0.0197) | $0.1438 (RM 0.59) | $0.4314 (RM 1.77) |
| Medium forwarder | 100 | 50 | $0.0240 (RM 0.0983) | $0.7190 (RM 2.95) | $2.16 (RM 8.84) |
| Busy forwarder | 500 | 200 | $0.1170 (RM 0.48) | $3.51 (RM 14.39) | $10.53 (RM 43.18) |

Run with the model's default reasoning setting instead, the busy case would cost about $6.68 a month.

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
| Keep the prompts short: evidence is sent as small numbered facts, not whole emails | keeps input near 1228 tokens | **done** |
| Prompt caching: the fixed part of the draft prompt (rules, style) is the same every time and cached input costs 10 % | up to a third off the draft call, if the fixed part is over the minimum size for caching | not measured, not built |
| Answer repeated simple questions ("where is my container?" with no change since last time) from a stored answer | saves repeated calls | idea only |
| A fixed monthly spending limit and an alert in the OpenAI account | protects against loops and abuse | to be set by the owner |

## 7. Limits of this estimate

* The test messages are not real traffic: they were chosen to include edge cases (unknown chats, injections), so the share of messages that reach the model may differ.
* Few staff-chat calls were measured (2), so that figure is only indicative.
* One model, one run per setting; the model is not deterministic and its price can change.
* Foreign-currency conversion is approximate.
