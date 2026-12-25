"""The Scale controls: where they exist, who may use them, and that only a worker can be killed."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from packs.supplychain import scale


def pod(name: str, ready: bool = True) -> dict[str, Any]:
    state = {"phase": "Running", "conditions": [{"type": "Ready", "status": str(ready)}]}
    return {"metadata": {"name": name}, "status": state}


def cluster(calls: list[httpx.Request]) -> scale.Cluster:
    def answer(r: httpx.Request) -> httpx.Response:
        calls.append(r)
        return httpx.Response(200, json={"items": [pod("worker-1"), pod("worker-2", False)]})

    return scale.Cluster(httpx.Client(base_url="https://k", transport=httpx.MockTransport(answer)), "desk")


def test_only_a_worker_can_be_killed() -> None:
    calls: list[httpx.Request] = []
    c = cluster(calls)
    with pytest.raises(KeyError):
        c.kill("postgres-0")
    assert [r.method for r in calls] == ["GET"] and calls[0].url.params["labelSelector"] == "app=worker"
    c.kill("worker-1")
    assert calls[-1].method == "DELETE" and calls[-1].url.path == "/api/v1/namespaces/desk/pods/worker-1"


def test_the_controls_need_a_local_cluster_and_the_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import app

    client, sent = TestClient(app), []
    admin = {"X-FieldOps-Role": "platform_admin"}
    monkeypatch.delenv("DESK_SCALE", raising=False)
    assert client.get("/api/supplychain/scale").json() == {"live": False}
    assert client.post("/api/supplychain/scale/load", json={"factor": 10}, headers=admin).status_code == 404

    class Fake:
        def send(self, *args: Any) -> dict[str, Any]:
            sent.append(args)
            return {}

    monkeypatch.setenv("DESK_SCALE", "local")
    monkeypatch.setattr(scale, "service", lambda: Fake())
    for who in ("analyst", "operations_manager", "finance_lead"):
        r = client.post("/api/supplychain/scale/load", json={"factor": 10}, headers={"X-FieldOps-Role": who})
        assert r.status_code == 403
        assert client.post("/api/supplychain/scale/workers/w/kill", headers={"X-FieldOps-Role": who}).status_code == 403
    assert client.post("/api/supplychain/scale/load", json={"factor": 7}, headers=admin).status_code == 422
    assert client.post("/api/supplychain/scale/load", json={"factor": 10}, headers=admin).status_code == 200
    assert sent == [(10, 60, None)]


def test_the_admin_role_cannot_approve() -> None:
    from packs.supplychain import load

    assert "platform_admin" not in load().approver_roles
