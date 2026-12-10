"""Backend process used by load_test.py. Patches ONLY the model call (to simulate a slow or dead model),
then starts the real API + worker. LOAD_LLM_MODE = fallback | slow:<seconds> | down"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
mode = os.environ.get("LOAD_LLM_MODE", "fallback")
if mode != "fallback":
    import app.agent.graph as g
    from app.agent.llm import LLMUnavailable
    if mode.startswith("slow:"):
        delay = float(mode.split(":")[1])

        def fake(*a, **k):
            time.sleep(delay)
            raise LLMUnavailable("simulated slow model, then timeout")
    else:
        def fake(*a, **k):
            raise LLMUnavailable("simulated outage")
    g.call_llm = fake
import uvicorn  # noqa: E402

uvicorn.run("app.api.main:app", host="127.0.0.1", port=int(os.environ["LOAD_PORT"]), log_level="warning")
