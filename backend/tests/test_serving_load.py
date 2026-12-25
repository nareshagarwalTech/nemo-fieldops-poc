"""Bake-off D's load generator, against a small streaming server, so the paid session does not debug it."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import httpx

SOURCE = Path(__file__).resolve().parents[2] / "eval" / "lab" / "serving" / "load.py"
spec = importlib.util.spec_from_file_location("serving_load", SOURCE)
assert spec and spec.loader
load = importlib.util.module_from_spec(spec)
spec.loader.exec_module(load)
BODY = {"model": "x", "messages": [{"role": "system", "content": "Be brief."}], "max_tokens": 20}


def stream(request: httpx.Request) -> httpx.Response:
    seen.append(json.loads(request.content))
    parts: list[dict[str, Any]] = [{"choices": [{"delta": {"content": "hi"}}]} for _ in range(10)]
    parts.append({"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 10}})
    return httpx.Response(200, text="".join(f"data: {json.dumps(p)}\n\n" for p in parts) + "data: [DONE]\n\n")


seen: list[dict[str, Any]] = []


async def test_a_step_counts_tokens_and_first_token_time() -> None:
    client = httpx.AsyncClient(base_url="http://server/v1", transport=httpx.MockTransport(stream))
    bodies = [load.prepare(BODY, "m", shared=False) for _ in range(3)]
    row = await load.step(client, bodies, 2, 6)
    assert (row["requests"], row["errors"], row["concurrency"]) == (6, 0, 2)
    assert row["output_tokens_per_second"] > 0 and row["first_token_seconds"]["p95"] is not None
    assert all(b["stream"] and b["model"] == "m" for b in seen)
    assert len({b["messages"][0]["content"] for b in seen}) == 3  # no two prompts share a prefix


async def test_failures_are_counted_not_hidden() -> None:
    refuse = httpx.MockTransport(lambda _: httpx.Response(503, text="loading"))
    row = await load.step(httpx.AsyncClient(base_url="http://server/v1", transport=refuse), [BODY], 1, 2)
    assert row["errors"] == 2 and "503" in row["first_error"]
