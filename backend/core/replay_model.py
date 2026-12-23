"""An OpenAI-compatible endpoint that answers from recorded traffic, for load tests and demos without a model.

`record` passes each request on to NVIDIA's hosted endpoint and keeps the answer and how long it took. `replay` gives
the first answer that was recorded for exactly the same request, after waiting as long as one of its recorded calls
took. A request that was never recorded gets an error that says so: this service never makes up an answer.

    python -m core.replay_model record --port 8791
    python -m core.replay_model replay --port 8791
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import random
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from core import metrics
from core.models import NIM_BASE_URL
from core.paths import REPO
from core.tracing import extract_context, setup, span

RECORDINGS = Path(os.environ.get("REPLAY_RECORDINGS", REPO / "data" / "recordings" / "desk_model.jsonl.gz"))
# Everything that can change an answer. `stream` and client-only fields are left out.
KEYED = ("model", "messages", "tools", "tool_choice", "temperature", "max_tokens", "chat_template_kwargs")


def request_key(body: dict[str, Any]) -> str:
    said = {k: body[k] for k in KEYED if body.get(k) is not None}
    return hashlib.sha256(json.dumps(said, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class Recordings:
    """One JSON line for each different request: its key, the first answer, and the time of every call (ms)."""

    def __init__(self, path: Path) -> None:
        self.path, self.lock = path, threading.Lock()
        self.rows: dict[str, dict[str, Any]] = {}
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as f:
                self.rows = {r["key"]: r for r in map(json.loads, f)}

    def add(self, body: dict[str, Any], answer: dict[str, Any], ms: int) -> None:
        key = request_key(body)
        kept = {k: answer[k] for k in ("choices", "usage", "model") if k in answer}
        with self.lock:
            row = self.rows.setdefault(key, {"key": key, "model": body.get("model"), "answer": kept, "ms": []})
            row["ms"].append(ms)

    def save(self) -> None:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            part = self.path.with_suffix(".part")
            with open(part, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
                for key in sorted(self.rows):
                    f.write((json.dumps(self.rows[key], sort_keys=True) + "\n").encode())
            part.replace(self.path)


def error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": {"message": message, "type": "replay_model"}}, status)


def create(mode: str, recordings: Recordings, speed: float = 1.0, http: httpx.AsyncClient | None = None) -> FastAPI:
    """`speed` 2 waits half the recorded time. Results measured at any speed but 1 must say so."""
    app = FastAPI(title="replay model", docs_url=None, redoc_url=None)
    metrics.add_to(app)
    app.state.counts = counts = {"answered": 0, "unrecorded": 0}
    upstream = http or httpx.AsyncClient(timeout=120)

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"mode": mode, "speed": speed, "recorded_requests": len(recordings.rows)} | counts

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> Response:
        body = await request.json()
        if body.get("stream"):
            return error(400, "this endpoint does not stream")
        with span("replay_model.chat", parent=extract_context(dict(request.headers)), mode=mode, model=body["model"]):
            return await (_record(body) if mode == "record" else _replay(body))

    async def _record(body: dict[str, Any]) -> Response:
        started = time.monotonic()
        # The key is read here and sent to NVIDIA only; clients of this service never hold it.
        headers = {"Authorization": f"Bearer {os.environ.get('NVIDIA_API_KEY', '')}"}
        r = await upstream.post(f"{NIM_BASE_URL}/chat/completions", json=body, headers=headers)
        if r.status_code == 200:
            recordings.add(body, r.json(), int((time.monotonic() - started) * 1000))
            counts["answered"] += 1
            if counts["answered"] % 20 == 0:
                await asyncio.to_thread(recordings.save)
        kept = {k: v for k, v in r.headers.items() if k.lower() in ("retry-after", "content-type")}
        return Response(r.content, r.status_code, kept)

    async def _replay(body: dict[str, Any]) -> Response:
        if keep := os.environ.get("REPLAY_KEEP_BODIES"):  # collects a prompt mix for the serving bake-off
            with recordings.lock, open(keep, "a", encoding="utf-8") as f:
                f.write(json.dumps(body) + "\n")
        row = recordings.rows.get(request_key(body))
        if row is None:
            counts["unrecorded"] += 1
            last = str((body.get("messages") or [{}])[-1].get("content"))[:200]
            return error(422, f"no recording for this request to {body['model']}; its last message starts: {last}")
        await asyncio.sleep(random.choice(row["ms"]) / 1000 / speed)  # noqa: S311 - picks a sample, not a secret
        counts["answered"] += 1
        return JSONResponse(row["answer"])

    return app


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("record", "replay"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8791)
    args = ap.parse_args()
    setup("replay-model")
    recordings = Recordings(RECORDINGS)
    app = create(args.mode, recordings, float(os.environ.get("REPLAY_SPEED", "1")))
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    if args.mode == "record":
        recordings.save()


if __name__ == "__main__":
    main()
