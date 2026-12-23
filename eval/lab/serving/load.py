"""Bake-off D's load generator: recorded Exception Desk prompts against any OpenAI-compatible server.

    python3 load.py --name vllm --url http://127.0.0.1:8000/v1 --prompts prompts.jsonl.gz --out results/

Runs on the GPU machine beside the server, so the network is not measured. Needs only Python and httpx. Each request
starts with a line of its own unless --shared-prefix is given: without it, the server's prefix cache would answer from
memory after the first pass and flatter the numbers.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import os
import statistics
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx


def quantile(values: list[float], q: float) -> float | None:
    s = sorted(values)
    return round(s[min(len(s) - 1, round(q * (len(s) - 1)))], 3) if s else None


class Gpu:
    """Samples GPU use and memory once a second while a step runs. Quiet where there is no GPU."""

    def __enter__(self) -> Gpu:
        self.rows: list[tuple[float, float]] = []
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.stop.set()
        self.thread.join()

    def _run(self) -> None:
        ask = ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"]
        while not self.stop.wait(1):
            try:
                out = subprocess.run(ask, capture_output=True, text=True, timeout=5, check=True).stdout  # noqa: S603
            except (OSError, subprocess.SubprocessError):
                return
            use, mem = out.splitlines()[0].split(",")
            self.rows.append((float(use), float(mem)))

    def figures(self) -> dict[str, float | None]:
        return {
            "gpu_percent_mean": round(statistics.fmean(r[0] for r in self.rows), 1) if self.rows else None,
            "gpu_memory_mib_max": max(r[1] for r in self.rows) if self.rows else None,
        }


def prepare(body: dict[str, Any], model: str, shared: bool) -> dict[str, Any]:
    messages = json.loads(json.dumps(body["messages"]))
    if not shared:
        messages[0]["content"] = f"Request {uuid.uuid4().hex}.\n{messages[0]['content']}"
    return body | {"model": model, "messages": messages, "stream": True, "stream_options": {"include_usage": True}}


async def one(client: httpx.AsyncClient, body: dict[str, Any]) -> dict[str, Any]:
    started, first, usage = time.perf_counter(), None, {}
    try:
        async with client.stream("POST", "/chat/completions", json=body) as r:
            if r.status_code != 200:
                return {"error": f"HTTP {r.status_code}: {(await r.aread())[:200]!r}"}
            async for line in r.aiter_lines():
                if not line.startswith("data:") or line.endswith("[DONE]"):
                    continue
                part = json.loads(line[5:])
                delta = (part.get("choices") or [{}])[0].get("delta") or {}
                said = any(delta.get(k) for k in ("content", "reasoning", "reasoning_content", "tool_calls"))
                if first is None and said:
                    first = time.perf_counter() - started
                usage = part.get("usage") or usage
    except httpx.HTTPError as exc:
        return {"error": type(exc).__name__}
    total = time.perf_counter() - started
    return {
        "first": first,
        "total": total,
        "input": usage.get("prompt_tokens", 0),
        "output": usage.get("completion_tokens", 0),
    }


async def step(client: httpx.AsyncClient, bodies: list[dict[str, Any]], concurrency: int, count: int) -> dict[str, Any]:
    todo = iter([bodies[i % len(bodies)] for i in range(count)])
    got: list[dict[str, Any]] = []

    async def lane() -> None:
        for body in todo:
            got.append(await one(client, body))

    with Gpu() as gpu:
        started = time.perf_counter()
        await asyncio.gather(*(lane() for _ in range(concurrency)))
        took = time.perf_counter() - started
    ok = [g for g in got if "error" not in g]
    firsts = [g["first"] for g in ok if g["first"] is not None]
    totals = [g["total"] for g in ok]
    pace = [(g["output"] - 1) / (g["total"] - g["first"]) for g in ok if g["first"] and g["output"] > 8]
    return {
        "concurrency": concurrency,
        "requests": len(got),
        "errors": len(got) - len(ok),
        "first_error": next((g["error"] for g in got if "error" in g), None),
        "seconds": round(took, 2),
        "requests_per_second": round(len(ok) / took, 3),
        "input_tokens_per_second": round(sum(g["input"] for g in ok) / took, 1),
        "output_tokens_per_second": round(sum(g["output"] for g in ok) / took, 1),
        "first_token_seconds": {"p50": quantile(firsts, 0.5), "p95": quantile(firsts, 0.95)},
        "total_seconds": {"p50": quantile(totals, 0.5), "p95": quantile(totals, 0.95)},
        "tokens_per_second_each": quantile(pace, 0.5),
    } | gpu.figures()  # fmt: skip


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="nim, vllm or hosted")
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", default="nvidia/nemotron-3.5-lightning-30b-a3b")
    ap.add_argument("--prompts", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--concurrency", default="1,2,4,8,16,32")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--per-lane", type=int, default=6, help="requests for each unit of concurrency, at least 24 a step")
    ap.add_argument("--shared-prefix", action="store_true")
    ap.add_argument("--key-variable", default="", help="environment variable with the server's key, if it needs one")
    args = ap.parse_args()
    with gzip.open(args.prompts, "rt", encoding="utf-8") as f:
        recorded = [json.loads(line) for line in f]
    key = os.environ.get(args.key_variable, "") if args.key_variable else ""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    rows = []
    limits = httpx.Limits(max_connections=128)
    async with httpx.AsyncClient(base_url=args.url, headers=headers, timeout=300, limits=limits) as client:
        for run in range(1, args.runs + 1):
            for c in map(int, args.concurrency.split(",")):
                bodies = [prepare(b, args.model, args.shared_prefix) for b in recorded]
                rows.append({"run": run} | await step(client, bodies, c, max(24, c * args.per_lane)))
                print(json.dumps(rows[-1]), flush=True)
    args.out.mkdir(parents=True, exist_ok=True)
    suffix = "-shared" if args.shared_prefix else ""
    out = {
        "server": args.name,
        "model": args.model,
        "shared_prefix": args.shared_prefix,
        "prompts": len(recorded),
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rows": rows,
    }
    (args.out / f"{args.name}{suffix}.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
