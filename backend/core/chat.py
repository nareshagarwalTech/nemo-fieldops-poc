"""One small client for OpenAI-compatible chat endpoints: hosted NIM, a self-hosted NIM or vLLM, or the replay model.

Agents that are not run by Fabric use this. It owns what every model call needs: a span, retries when the endpoint is
busy, a shared request rate, and a budget for the whole run. The key comes from the environment and is never logged.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from core.models import NIM_BASE_URL
from core.tracing import set_attributes, span

Message = dict[str, Any]
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class ChatError(RuntimeError):
    """The endpoint refused the request or stayed unavailable after the retries."""


class BudgetExceededError(RuntimeError):
    """The run used all the model calls, tokens or time it was given."""


@dataclass
class Budget:
    """Limits for one run. `used_*` can start above zero, so a run that resumes keeps what it already spent."""

    max_calls: int
    max_tokens: int
    max_seconds: float
    used_calls: int = 0
    used_tokens: int = 0
    used_seconds: float = 0.0
    started: float = field(default_factory=time.monotonic)

    def elapsed(self) -> float:
        return self.used_seconds + time.monotonic() - self.started

    def check(self) -> None:
        for name, used, limit in (
            ("model calls", self.used_calls, self.max_calls),
            ("tokens", self.used_tokens, self.max_tokens),
            ("seconds", int(self.elapsed()), int(self.max_seconds)),
        ):
            if used >= limit:
                raise BudgetExceededError(f"run budget spent: {used} of {limit} {name}")

    def add(self, tokens: int) -> None:
        self.used_calls += 1
        self.used_tokens += tokens


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None  # None when the model wrote something that is not a JSON object
    raw: str


@dataclass(frozen=True)
class Reply:
    text: str
    tool_calls: tuple[ToolCall, ...]
    usage: dict[str, int]
    model: str
    latency_ms: int
    finish_reason: str = ""

    def as_message(self) -> Message:
        """The assistant turn to put back in the conversation."""
        out: Message = {"role": "assistant", "content": self.text or None}
        if self.tool_calls:
            out["tool_calls"] = [
                {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.raw}}
                for c in self.tool_calls
            ]
        return out


class RequestRate:
    """At most `per_minute` requests in any minute, shared by every run in the process. 0 means no limit."""

    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self._sent: deque[float] = deque()

    async def wait(self) -> float:
        started = time.monotonic()
        while self.per_minute:
            now = time.monotonic()
            while self._sent and now - self._sent[0] >= 60:
                self._sent.popleft()
            if len(self._sent) < self.per_minute:
                self._sent.append(now)
                break
            await asyncio.sleep(max(0.05, 60 - (now - self._sent[0])))
        return time.monotonic() - started


_rates: dict[str, RequestRate] = {}


def shared_rate(base_url: str) -> RequestRate:
    """One limit per endpoint for the whole process, because the endpoint counts requests per key, not per run."""
    if base_url not in _rates:
        _rates[base_url] = RequestRate(int(os.environ.get("NIM_REQUESTS_PER_MINUTE", "0")))
    return _rates[base_url]


class ChatClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key_env: str = "NVIDIA_API_KEY",
        transport: httpx.AsyncBaseTransport | None = None,
        rate: RequestRate | None = None,
        timeout: float = 90.0,
        attempts: int = 5,
    ) -> None:
        self.base_url = (base_url or NIM_BASE_URL).rstrip("/")
        self.api_key_env = api_key_env
        self.rate = rate or shared_rate(self.base_url)
        self.attempts = attempts
        self.http = httpx.AsyncClient(timeout=timeout, transport=transport)

    async def complete(
        self,
        model: str,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]] = (),
        *,
        budget: Budget | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.0,
        thinking: bool = False,
        headers: dict[str, str] | None = None,
    ) -> Reply:
        if budget:
            budget.check()
        body: dict[str, Any] = {
            "model": model,
            "messages": list(messages),
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if model.startswith("nvidia/nemotron"):
            body["chat_template_kwargs"] = {"enable_thinking": thinking}
        if tools:
            body |= {"tools": list(tools), "tool_choice": "auto"}
        with span("llm.chat", model=model, messages=len(messages), tools=len(tools)) as s:
            waited = await self.rate.wait()
            data, latency_ms, tries = await self._post(body, headers or {}, budget)
            reply = parse_reply(data, model, latency_ms)
            if budget:
                budget.add(reply.usage["total_tokens"])
            set_attributes(
                s, latency_ms=latency_ms, tries=tries, rate_wait_ms=int(waited * 1000), output=reply.text, **reply.usage
            )
            return reply

    async def _post(
        self, body: dict[str, Any], headers: dict[str, str], budget: Budget | None
    ) -> tuple[dict[str, Any], int, int]:
        key = os.environ.get(self.api_key_env, "")
        headers = {"Authorization": f"Bearer {key}"} | headers if key else headers
        problem = ""
        for attempt in range(1, self.attempts + 1):
            started = time.monotonic()
            pause = min(30.0, 2.0**attempt) * random.uniform(0.6, 1.0)  # noqa: S311 - jitter, not a secret
            try:
                r = await self.http.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
            except httpx.HTTPError as exc:
                problem = type(exc).__name__
            else:
                if r.status_code == 200:
                    return dict(r.json()), int((time.monotonic() - started) * 1000), attempt
                problem = f"HTTP {r.status_code}: {r.text[:200]}"
                if r.status_code not in RETRY_STATUS:
                    raise ChatError(f"{body['model']} refused the request: {problem}")
                if (after := r.headers.get("retry-after", "")).isdigit():
                    pause = min(60.0, float(after))
            if attempt < self.attempts:
                await asyncio.sleep(pause)
                if budget:
                    budget.check()
        raise ChatError(f"{body['model']} unavailable after {self.attempts} tries: {problem}")

    async def aclose(self) -> None:
        await self.http.aclose()


def parse_reply(data: dict[str, Any], model: str, latency_ms: int) -> Reply:
    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    calls = []
    for i, c in enumerate(msg.get("tool_calls") or []):
        raw = c["function"].get("arguments") or "{}"
        raw = raw if isinstance(raw, str) else json.dumps(raw)
        try:
            args = json.loads(raw)
        except ValueError:
            args = None
        # The raw text goes back to the endpoint, which rejects a conversation holding broken JSON.
        ok = isinstance(args, dict)
        name, call_id = c["function"]["name"], c.get("id") or f"call-{i}"
        calls.append(ToolCall(call_id, name, args if ok else None, raw if ok else "{}"))
    u = data.get("usage") or {}
    inp, out = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
    return Reply(
        text=strip_thinking(msg.get("content") or ""),
        tool_calls=tuple(calls),
        usage={"input_tokens": inp, "output_tokens": out, "total_tokens": inp + out},
        model=model,
        latency_ms=latency_ms,
        finish_reason=str(choice.get("finish_reason") or ""),
    )


def strip_thinking(text: str) -> str:
    return re.sub(r"<think>.*?(</think>|\Z)", "", text, flags=re.S).strip()


def find_json(text: str) -> dict[str, Any] | None:
    """The first JSON object in a reply, with or without a code fence or words around it.

    A model may stop one or two brackets early, so an object that only lacks its closing brackets is closed. Nothing
    else is repaired, and the caller still validates every field.
    """
    decoder = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        rest = text[m.start() :]
        for candidate in (rest, _closed(rest)):
            if candidate is None:
                continue
            try:
                value, _ = decoder.raw_decode(candidate)
            except ValueError:
                continue
            if isinstance(value, dict):
                return value
    return None


def _closed(text: str) -> str | None:
    """The text with its missing closing brackets added, or None when it ends inside a value."""
    text = text.rstrip().removesuffix("```").rstrip()
    if not text.endswith(("}", "]")):
        return None
    waiting: list[str] = []
    in_string = escaped = False
    for c in text:
        if in_string:
            in_string = escaped or c != '"'
            escaped = c == "\\" and not escaped
        elif c == '"':
            in_string = True
        elif c in "{[":
            waiting.append("}" if c == "{" else "]")
        elif c in "}]" and (not waiting or waiting.pop() != c):
            return None
    return None if in_string else text + "".join(reversed(waiting))


async def ask_json(
    client: ChatClient,
    model: str,
    messages: list[Message],
    check: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    on_reply: Callable[[Reply], None] | None = None,
    **kwargs: Any,
) -> dict[str, Any] | None:
    """Ask for a JSON object and validate it with `check` (which raises ValueError). One repair try, then None."""
    talk = list(messages)
    for _ in range(2):
        reply = await client.complete(model, talk, **kwargs)
        if on_reply:
            on_reply(reply)
        found = find_json(reply.text)
        try:
            if found is None:
                raise ValueError("the reply holds no JSON object")
            return check(found)
        except (ValueError, KeyError, TypeError) as exc:
            talk += [
                reply.as_message() if reply.text else {"role": "assistant", "content": "(empty)"},
                {"role": "user", "content": f"That was not valid: {str(exc)[:300]}. Reply with only the JSON object."},
            ]
    return None
