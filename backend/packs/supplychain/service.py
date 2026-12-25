"""Runs one part of Exception Desk as its own process, as the local Kubernetes cluster does.

    python -m packs.supplychain.service tools | erp | detector | lake-writer | events

`tools`, `erp`, `detector` and `lake-writer` run until they are stopped. `events` replays the seeded days into the ERP
and the other source topics once, then ends.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import threading
from collections.abc import Callable
from pathlib import Path

import httpx
import uvicorn
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from core import metrics
from core.bus import Consumer, KafkaConsumer, KafkaPublisher, ensure_topics
from core.tracing import log, setup
from packs.supplychain import events as ev
from packs.supplychain.paths import desk_dir


def state_dir() -> Path:
    path = Path(os.environ.get("DESK_STATE_DIR", "/state"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def consume(name: str, step: Callable[[Consumer], int]) -> None:
    """Read the source topics until told to stop. An error ends the process, and the cluster starts it again: offsets
    are committed only after the work, so nothing is lost."""
    setup(f"exceptiondesk-{name}")
    metrics.serve(int(os.environ.get("METRICS_PORT", "9100")))
    servers, stop = os.environ["DESK_KAFKA"], threading.Event()
    ensure_topics(servers, ev.PARTITIONS)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    consumer = KafkaConsumer(servers, f"desk-{name}", ev.SOURCE_TOPICS)
    try:
        while not stop.is_set():
            metrics.EVENTS.labels(name, "read").inc(step(consumer))
    finally:
        consumer.close()


def detector() -> None:
    from packs.supplychain.detector import Detector, detect_batch

    found = Detector(json.loads((desk_dir() / "reference.json").read_text()), state_dir() / "detector.sqlite")
    out = KafkaPublisher(os.environ["DESK_KAFKA"])
    consume("detector", lambda c: detect_batch(c, out, found))


def lake_writer() -> None:
    from packs.supplychain.lake.writer import write_batch

    consume("lake-writer", lambda c: write_batch(c, state_dir() / "lake"))


def tools() -> None:
    from packs.supplychain.tools import server

    setup("exceptiondesk-tools")

    @server.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> Response:
        return JSONResponse({"status": "ok"})

    @server.custom_route("/metrics", methods=["GET"])
    async def numbers(_: Request) -> Response:
        return metrics.page()

    server.run(transport="streamable-http")


def erp() -> None:
    from packs.supplychain.erp import from_env

    ensure_topics(os.environ["DESK_KAFKA"], ev.PARTITIONS)
    uvicorn.run(from_env(), host="0.0.0.0", port=8790, log_level="warning")  # noqa: S104 - a container port


def events() -> None:
    from packs.supplychain.replay import load_events, replay

    setup("exceptiondesk-replay")
    speed = float(os.environ.get("EVENTS_SPEED", "10"))
    with httpx.Client(base_url=os.environ["DESK_ERP_URL"], timeout=60) as http:
        replay(load_events(desk_dir() / "events.jsonl"), http, KafkaPublisher(os.environ["DESK_KAFKA"]), speed)
    log(20, "events replayed", speed=speed)


PARTS = {"tools": tools, "erp": erp, "detector": detector, "lake-writer": lake_writer, "events": events}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("part", choices=sorted(PARTS))
    PARTS[ap.parse_args().part]()
