"""What the Scale screen shows, the load dial, and the button that kills one worker.

Only a local demo cluster turns this on (DESK_SCALE=local). The kill goes to the Kubernetes API with this pod's own
service account, whose role can list and delete pods in one namespace and nothing else; the code deletes only a pod that
carries the worker label.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import httpx

from core.bus import KafkaPublisher, group_lag
from core.paths import REPO
from core.tracing import log, span
from packs.supplychain import events as ev
from packs.supplychain import work
from packs.supplychain.loadgen import ONE_X_PER_MINUTE, Load
from packs.supplychain.worker import GROUP

ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
WORKER_LABEL = "app=worker"
FACTORS = (1, 10, 100)
WINDOW = 60.0
RESULTS = REPO / "eval" / "results" / "scale"


def on() -> bool:
    return os.environ.get("DESK_SCALE") == "local"


def percentile(values: list[float], q: float) -> float | None:
    s = sorted(values)
    return round(s[min(len(s) - 1, round(q * (len(s) - 1)))], 1) if s else None


def figures(rows: list[dict[str, Any]], now: float) -> dict[str, Any]:
    """The tiles, from the cases finished in the last minute and the ones still open."""
    done = [r for r in rows if r["finished_at"] and r["finished_at"] > now - WINDOW and r["status"] != "dead"]
    waits = [r["finished_at"] - r["queued_at"] for r in done]
    return {
        "per_minute": len(done),
        "p50_seconds": percentile(waits, 0.5),
        "p95_seconds": percentile(waits, 0.95),
        "tokens_per_minute": sum(r["tokens"] for r in done),
        "running": sum(r["status"] == "running" for r in rows),
    }


def snapshot(lag: int | None, workers: list[dict[str, Any]], now: float | None = None) -> dict[str, Any]:
    now = now or time.time()
    rows, totals = work.rows(now - WINDOW), work.totals()
    tenants = sorted({r["tenant"] for r in rows})
    return {
        "at": round(now, 2),
        "lag": lag,
        "workers": sum(w["ready"] for w in workers),
        "pods": workers,
        "resumes": totals["resumes"],
        "dead": totals["by_status"].get("dead", 0),
        "finished": sum(totals["by_status"].get(s, 0) for s in ("proposed", "closed")),
        **figures(rows, now),
        "tenants": {t: figures([r for r in rows if r["tenant"] == t], now) for t in tenants},
    }


class Cluster:
    """The three calls this service makes to Kubernetes."""

    def __init__(self, http: httpx.Client | None = None, namespace: str | None = None) -> None:
        self.namespace = namespace or (ACCOUNT / "namespace").read_text().strip()
        self.http = http or httpx.Client(
            base_url="https://kubernetes.default.svc", verify=str(ACCOUNT / "ca.crt"), timeout=5
        )

    def _headers(self) -> dict[str, str]:
        token = ACCOUNT / "token"  # read each time: Kubernetes replaces it while the pod runs
        return {"Authorization": f"Bearer {token.read_text()}"} if token.exists() else {}

    def workers(self) -> list[dict[str, Any]]:
        r = self.http.get(
            f"/api/v1/namespaces/{self.namespace}/pods", params={"labelSelector": WORKER_LABEL}, headers=self._headers()
        )
        r.raise_for_status()
        return [
            {
                "name": p["metadata"]["name"],
                "phase": "Stopping" if p["metadata"].get("deletionTimestamp") else p["status"].get("phase"),
                "ready": not p["metadata"].get("deletionTimestamp")
                and any(c["type"] == "Ready" and c["status"] == "True" for c in p["status"].get("conditions", [])),
            }
            for p in r.json()["items"]
        ]

    def kill(self, name: str) -> None:
        """Delete one worker with no time to tidy up, as a crash would."""
        if name not in {w["name"] for w in self.workers()}:
            raise KeyError(name)
        with span("scale.kill_worker", pod=name):
            r = self.http.request(
                "DELETE",
                f"/api/v1/namespaces/{self.namespace}/pods/{name}",
                params={"gracePeriodSeconds": 0},
                headers=self._headers(),
            )
            r.raise_for_status()


class Scale:
    def __init__(self) -> None:
        self.servers = os.environ["DESK_KAFKA"]
        self.cluster, self.publisher = Cluster(), KafkaPublisher(self.servers)
        self.load: Load | None = None

    def live(self) -> dict[str, Any]:
        with span("scale.live"):
            try:
                lag = group_lag(self.servers, GROUP, ev.EXCEPTIONS)
            except Exception as exc:  # a missing number is shown as missing
                log(30, "lag not read", error=str(exc)[:200])
                lag = None
            return snapshot(lag, self.cluster.workers()) | {"load": self.dial()}

    def dial(self) -> dict[str, Any] | None:
        now = self.load
        if now is None:
            return None
        return {
            "batch": now.batch,
            "per_minute": now.per_minute,
            "tenant": now.tenant,
            "sent": now.sent,
            "running": now.running,
        }

    def send(self, factor: int, seconds: float, tenant: str | None = None) -> dict[str, Any]:
        self.stop()
        self.load = Load(self.publisher, ONE_X_PER_MINUTE * factor, seconds, tenant)
        self.load.start()
        return self.dial() or {}

    def stop(self) -> None:
        if self.load:
            self.load.stop()


_scale: Scale | None = None


def service() -> Scale:
    global _scale
    _scale = _scale or Scale()
    return _scale
