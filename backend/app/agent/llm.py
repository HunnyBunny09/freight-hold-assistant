"""The one door to a language model (LiteLLM). Every call goes through call_llm():

* refuses text that still looks like personal data (last line of defence after the privacy gateway);
* loads the prompt from prompts/<name>_v<N>.md and records its version and hash;
* timeout, limited retries, JSON output;
* writes a masked trace line (prompt version, tokens, cost, latency, outcome) to logs/llm/*.jsonl.
If the model is unavailable, raises LLMUnavailable so the agent can fall back (handover rule H11).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import time
from pathlib import Path

from app import settings

PII_PATTERNS = [re.compile(p) for p in (
    r"\b\d{6}-\d{2}-\d{4}\b",                                   # Malaysian IC
    r"\+60[\s-]?\d{1,2}[\s-]?\d{3,4}[\s-]?\d{3,4}\b",           # +60 phone
    r"\b01\d-?\s?\d{3,4}\s?\d{4}\b",                            # 01x phone
    r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b",                        # email
)]


class LLMUnavailable(Exception):
    pass


class UnmaskedInput(Exception):
    pass


def load_prompt(name: str, version: int) -> tuple[str, str]:
    path = settings.PROMPTS_DIR / f"{name}_v{version}.md"
    text = path.read_text(encoding="utf-8")
    body = text.split("---", 2)[2].strip() if text.startswith("---") else text
    return body, hashlib.sha256(text.encode()).hexdigest()[:12]


def _trace(record: dict) -> None:
    folder = Path(settings.LOG_DIR) / "llm"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{dt.date.today():%Y%m%d}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def call_llm(name: str, version: int, variables: dict, run_id: str, model: str | None = None) -> dict:
    model = model or settings.LLM_MODEL
    template, phash = load_prompt(name, version)
    prompt = template
    for k, v in variables.items():
        prompt = prompt.replace("{" + k + "}", v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=1))
    for pat in PII_PATTERNS:
        if pat.search(prompt):
            _trace({"run_id": run_id, "prompt": f"{name}_v{version}", "outcome": "blocked_unmasked_input"})
            raise UnmaskedInput(f"prompt {name} contains text that looks like personal data; not sent")
    record = {"time": dt.datetime.now().isoformat(timespec="seconds"), "run_id": run_id,
              "prompt": f"{name}_v{version}", "prompt_hash": phash, "model": model}
    if model == "fallback":
        raise LLMUnavailable("LLM_MODEL=fallback: rules-only mode")
    try:
        import litellm
    except ImportError as e:  # pragma: no cover
        raise LLMUnavailable(f"litellm not installed: {e}")
    t0 = time.time()
    try:
        # drop_params: settings a given model does not accept (e.g. temperature on some newer models)
        # are removed instead of failing, so the model can be changed in .env without code changes.
        extra = {"reasoning_effort": settings.LLM_REASONING_EFFORT} if settings.LLM_REASONING_EFFORT else {}
        resp = litellm.completion(model=model, messages=[{"role": "user", "content": prompt}],
                                  temperature=0, timeout=settings.LLM_TIMEOUT,
                                  num_retries=settings.LLM_MAX_RETRIES,
                                  response_format={"type": "json_object"}, drop_params=True, **extra)
    except Exception as e:
        record.update({"outcome": "error", "error": type(e).__name__, "detail": str(e)[:300],
                       "latency_s": round(time.time() - t0, 2)})
        _trace(record)
        raise LLMUnavailable(f"{type(e).__name__}: {str(e)[:200]}")
    content = resp.choices[0].message.content or "{}"
    usage = getattr(resp, "usage", None)
    try:
        cost = litellm.completion_cost(completion_response=resp)
    except Exception:
        cost = None
    record.update({"outcome": "ok", "latency_s": round(time.time() - t0, 2),
                   "tokens_in": getattr(usage, "prompt_tokens", None),
                   "tokens_out": getattr(usage, "completion_tokens", None),
                   "reasoning_effort": settings.LLM_REASONING_EFFORT or "model default",
                   "reasoning_tokens": getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", None),
                   "cost_usd": cost, "prompt_masked": prompt, "output": content})
    _trace(record)
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return {"_invalid_json": content}
