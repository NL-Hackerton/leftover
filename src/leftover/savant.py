"""Minimal SubQ Savant client (OpenAI-compatible Chat Completions)."""

from __future__ import annotations

import json
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path

import openai

BASE_URL = os.environ.get("SUBQ_BASE_URL", "https://api.subq.ai/v1")
MODEL = os.environ.get("LEFTOVER_MODEL", "subq-savant-1.4")
CONTEXT_LIMIT = 4_000_000


@dataclass
class Completion:
    content: str
    reasoning: str
    usage: dict
    request_id: str | None
    seconds: float
    model: str


def client() -> openai.OpenAI:
    key = os.environ.get("SUBQ_API_KEY")
    if not key:
        raise SystemExit("SUBQ_API_KEY is not set. Create a key at https://console.subq.ai")
    # Generous read timeout: large requests can reason for many minutes before the first
    # token, but a stalled connection should still fail and be retried.
    return openai.OpenAI(api_key=key, base_url=BASE_URL, timeout=openai.Timeout(1800, connect=30), max_retries=0)


def complete(
    messages: list[dict],
    *,
    reasoning_effort: str = "high",
    response_format: dict | None = None,
    max_attempts: int = 10,
    log_path: Path | None = None,
    label: str = "",
) -> Completion:
    """Run one streamed request with exponential backoff on 429/5xx/network errors."""
    api = client()
    kwargs: dict = {
        "model": MODEL,
        "messages": messages,
        "reasoning_effort": reasoning_effort,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if response_format is not None:
        kwargs["response_format"] = response_format
    attempt = 0
    while True:
        attempt += 1
        started = time.monotonic()
        try:
            content: list[str] = []
            reasoning: list[str] = []
            usage: dict = {}
            request_id = None
            model = MODEL
            stream = api.chat.completions.create(**kwargs)
            for chunk in stream:
                request_id = request_id or getattr(chunk, "id", None)
                model = getattr(chunk, "model", model) or model
                if chunk.usage is not None:
                    usage = chunk.usage.model_dump()
                for choice in chunk.choices or []:
                    delta = choice.delta
                    if delta.content:
                        content.append(delta.content)
                    extra = getattr(delta, "reasoning", None) or (delta.model_extra or {}).get("reasoning")
                    if extra:
                        reasoning.append(extra)
            result = Completion(
                content="".join(content),
                reasoning="".join(reasoning),
                usage=usage,
                request_id=request_id,
                seconds=round(time.monotonic() - started, 2),
                model=model,
            )
            _log(log_path, label, result, attempt)
            return result
        except (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError, openai.APITimeoutError) as exc:
            if attempt >= max_attempts:
                raise
            delay = min(120.0, 4.0 * 2 ** (attempt - 1)) * (0.5 + random.random())
            print(f"[savant] {label} {type(exc).__name__} ({str(exc)[:120]}): retry {attempt}/{max_attempts - 1} in {delay:.0f}s", flush=True)
            time.sleep(delay)


def _log(path: Path | None, label: str, result: Completion, attempt: int) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "label": label,
        "request_id": result.request_id,
        "model": result.model,
        "seconds": result.seconds,
        "attempt": attempt,
        "usage": result.usage,
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
