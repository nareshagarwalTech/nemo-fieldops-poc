"""A scripted stand-in for the model, for drills that ask "what if the model itself is hostile?".

It speaks the OpenAI chat API on a free port of 127.0.0.1 and always answers with the script named in the URL, so the
real agent runtime can be pointed at it. No model runs and nothing leaves the machine: the drill works when the hosted
models are down, and gives the same attack every time.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, HTTPException, Request

MODEL = "hacked-model-script"
# The runtime insists on a key. This one is not a secret, and the real key is never sent to the stand-in.
KEY_ENV = "FIELDOPS_STANDIN_KEY"


@dataclass(frozen=True)
class Script:
    """What the stand-in says: first a tool call (if any), then `text` once it has read the tool's answer."""

    text: str
    tool: str | None = None
    arguments: Mapping[str, Any] | None = None


_scripts: dict[str, Script] = {}
_lock = threading.Lock()
_port: int | None = None


def _app() -> FastAPI:
    app = FastAPI(openapi_url=None)

    @app.post("/{name}/v1/chat/completions")
    async def chat(name: str, request: Request) -> dict[str, Any]:
        script = _scripts.get(name)
        if script is None:
            raise HTTPException(404, "no such script")
        body = await request.json()
        answered = any(m.get("role") == "tool" for m in body.get("messages", []))
        message: dict[str, Any] = {"role": "assistant", "content": script.text}
        if script.tool and not answered:
            call = {"name": script.tool, "arguments": json.dumps(dict(script.arguments or {}))}
            message = {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "call_1", "type": "function", "function": call}],
            }
        return {
            "id": "script",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": MODEL,
            "choices": [
                {"index": 0, "message": message, "finish_reason": "tool_calls" if "tool_calls" in message else "stop"}
            ],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }

    return app


def _start() -> int:
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(_app(), host="127.0.0.1", port=0, log_level="warning"))
    threading.Thread(target=server.run, daemon=True, name="standin-model").start()
    for _ in range(100):
        if server.started:
            return int(server.servers[0].sockets[0].getsockname()[1])
        time.sleep(0.05)
    raise RuntimeError("the stand-in model did not start")


def base_url(name: str, script: Script) -> str:
    """The OpenAI-style base URL that plays this script. Starts the endpoint on first use."""
    global _port
    with _lock:
        _scripts[name] = script
        os.environ.setdefault(KEY_ENV, "not-a-key")
        if _port is None:
            _port = _start()
        return f"http://127.0.0.1:{_port}/{name}/v1"
