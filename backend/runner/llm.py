"""Groq chat client with strict JSON-schema output, caching and a clear failure mode.

Callers must handle LLMUnavailable by falling back to deterministic logic; the LLM
never gates a safety decision on its own.
"""
import hashlib
import json
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar

import httpx
from pydantic import BaseModel, ValidationError

from . import db

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-20b"


class LLMUnavailable(Exception):
    pass


def model_name() -> str:
    return os.getenv("GROQ_MODEL") or DEFAULT_MODEL


_forced_off: ContextVar[bool] = ContextVar("llm_forced_off", default=False)


@contextmanager
def disabled():
    """Use the deterministic paths only (e.g. for reproducible test runs)."""
    token = _forced_off.set(True)
    try:
        yield
    finally:
        _forced_off.reset(token)


def enabled() -> bool:
    return bool(os.getenv("GROQ_API_KEY")) and os.getenv("LLM_DISABLED") != "1" and not _forced_off.get()


def complete_json(task: str, system: str, user: str, schema: dict, out: type[BaseModel],
                  model: str | None = None) -> tuple[BaseModel, dict]:
    if not enabled():
        raise LLMUnavailable("no GROQ_API_KEY configured")
    model = model or model_name()
    key = hashlib.sha256(json.dumps([model, system, user, schema], sort_keys=True).encode()).hexdigest()

    with db.connect() as conn:
        hit = conn.execute("SELECT response FROM llm_cache WHERE cache_key = ?", (key,)).fetchone()
    if hit:
        return out.model_validate_json(hit["response"]), {"model": model, "cached": True}

    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema", "json_schema": {"name": task, "strict": True, "schema": schema}},
        "temperature": 0.2,
    }
    if model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"

    started, last_error, wait = time.monotonic(), None, 1.5
    for attempt in range(3):
        try:
            resp = httpx.post(GROQ_URL, json=body, timeout=float(os.getenv("LLM_TIMEOUT_SECONDS", "25")),
                              headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"})
        except httpx.HTTPError as exc:
            last_error = f"network error: {exc}"
        else:
            if resp.status_code == 200:
                content = resp.json()["choices"][0]["message"]["content"]
                try:
                    parsed = out.model_validate_json(content)
                except ValidationError as exc:
                    last_error = f"output failed validation: {exc.errors()[:2]}"
                else:
                    with db.connect() as conn:
                        conn.execute("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?,?,?)",
                                     (key, task, model, parsed.model_dump_json(), db.now()))
                        db.log_event(conn, "llm", task, "llm.call",
                                     {"model": model, "ms": int((time.monotonic() - started) * 1000)})
                    return parsed, {"model": model, "cached": False}
            elif resp.status_code in (429, 500, 502, 503):
                last_error = f"HTTP {resp.status_code}"
                try:
                    wait = float(resp.headers.get("retry-after", wait * 2))
                except ValueError:
                    wait *= 2
            else:
                last_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
                break
        if attempt < 2:
            time.sleep(min(wait, 12))

    with db.connect() as conn:
        db.log_event(conn, "llm", task, "llm.failed", {"model": model, "error": last_error})
    raise LLMUnavailable(last_error)
