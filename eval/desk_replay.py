"""Replay the 90 seeded days through the real event log and check the result against the hidden answers.

Needs `make desk-up`. Runs the detector and the lake writer beside the replay, then builds the local mirror.

    backend/.venv/bin/python eval/desk_replay.py --speed 1     # one simulated day a second, about 90 seconds
Writes eval/results/desk_replay.json. Exits 1 if any exception is missing or extra, or anything was dead-lettered.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

import httpx  # noqa: E402

from core.bus import Consumer, KafkaConsumer, KafkaPublisher, recreate_topics, wait_for  # noqa: E402
from core.tracing import setup, span  # noqa: E402
from packs.supplychain import events as ev  # noqa: E402
from packs.supplychain.detector import Detector, detect_batch  # noqa: E402
from packs.supplychain.lake.planes import build_mirror  # noqa: E402
from packs.supplychain.lake.writer import write_batch  # noqa: E402
from packs.supplychain.paths import answers_path, desk_dir  # noqa: E402
from packs.supplychain.replay import load_events, replay  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--speed", type=float, default=1.0, help="1 = one simulated day a second")
    ap.add_argument("--kafka", default=os.environ.get("DESK_KAFKA", "127.0.0.1:19092"))
    ap.add_argument("--erp", default=os.environ.get("DESK_ERP_URL", "http://127.0.0.1:8790"))
    args = ap.parse_args()
    setup("exceptiondesk-replay")
    data, work = desk_dir(), REPO / "artifacts" / "desk"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    events = load_events(data / "events.jsonl")
    recreate_topics(args.kafka, ev.ALL_TOPICS)
    erp = httpx.Client(base_url=args.erp, timeout=30)
    erp.post("/reset").raise_for_status()

    run = uuid.uuid4().hex[:8]
    detector = Detector(json.loads((data / "reference.json").read_text()), work / "detector.sqlite")
    done = {"detector": 0, "lake": 0}
    failed: list[BaseException] = []
    stop = threading.Event()

    def loop(name: str, consumer: Consumer, step) -> None:  # noqa: ANN001
        try:
            while not stop.is_set():
                done[name] += step(consumer)
        except BaseException as exc:
            failed.append(exc)
        finally:
            consumer.close()

    out = KafkaPublisher(args.kafka)
    threads = [
        threading.Thread(
            target=loop,
            args=("detector", KafkaConsumer(args.kafka, f"detector-{run}", ev.SOURCE_TOPICS),
                  lambda c: detect_batch(c, out, detector)),
        ),
        threading.Thread(
            target=loop,
            args=("lake", KafkaConsumer(args.kafka, f"lake-{run}", ev.SOURCE_TOPICS),
                  lambda c: write_batch(c, work / "lake")),
        ),
    ]  # fmt: skip
    for t in threads:
        t.start()
    started = time.monotonic()
    try:
        with span("desk.replay", speed=args.speed, events=len(events)):
            sent = replay(events, erp, KafkaPublisher(args.kafka), args.speed)
        wait_for(lambda: bool(failed) or min(done.values()) >= sent, 60, "the detector and lake writer to catch up")
    finally:
        stop.set()
        for t in threads:
            t.join(timeout=20)
    if failed:
        raise failed[0]
    seconds = round(time.monotonic() - started, 1)

    found = [ev.DetectedException.model_validate_json(v) for v in read_all(args.kafka, ev.EXCEPTIONS, run)]
    dead = len(read_all(args.kafka, ev.DEAD_LETTER, run))
    expected = {c["exception_id"] for c in json.loads(answers_path().read_text())["cases"]}
    ids = [x.exception_id for x in found]
    bad = build_mirror(work / "lake", data / "reference.json", work / "mirror.duckdb")
    result = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "speed": args.speed,
        "seconds": seconds,
        "events_sent": sent,
        "exceptions_expected": len(expected),
        "exceptions_found": len(set(ids)),
        "missing": sorted(expected - set(ids)),
        "extra": sorted(set(ids) - expected),
        "repeated": len(ids) - len(set(ids)),
        "dead_letters": dead,
        "failed_expectations": {k: v for k, v in bad.items() if v},
        "expectations_checked": len(bad),
    }
    (REPO / "eval" / "results" / "desk_replay.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return int(bool(result["missing"] or result["extra"] or dead or result["failed_expectations"]))


def read_all(servers: str, topic: str, run: str) -> list[bytes]:
    consumer = KafkaConsumer(servers, f"check-{run}", [topic])
    out: list[bytes] = []
    quiet = 0
    while quiet < 6:  # joining a group takes a few seconds, so an empty first poll proves nothing
        batch = consumer.poll(timeout=1.0)
        quiet = 0 if batch else quiet + 1
        out += [m.value for m in batch]
    consumer.close()
    return out


if __name__ == "__main__":
    sys.exit(main())
