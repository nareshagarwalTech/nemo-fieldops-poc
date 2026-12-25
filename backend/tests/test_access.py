"""Demo access: code -> token, protected routes, roles from the token, limits, headers, planner-only reset."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import access

CODE = "test-code-not-a-real-secret"


@pytest.fixture()
def locked(env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    monkeypatch.setenv("FIELDOPS_REQUIRE_ACCESS_CODE", "1")
    monkeypatch.setenv("FIELDOPS_ACCESS_CODE", CODE)
    monkeypatch.setenv("FIELDOPS_SESSION_KEY", "k" * 40)
    access.session_attempts.reset()
    access.runs_per_ip.reset()
    from app import main

    return TestClient(main.app)


def _token(c: TestClient) -> str:
    r = c.post("/api/session", json={"code": CODE})
    assert r.status_code == 200
    return str(r.json()["token"])


def test_without_code_api_is_closed(locked: TestClient) -> None:
    assert locked.get("/api/health").status_code == 200
    assert locked.get("/api/session/status").json() == {"required": True}
    assert locked.get("/api/alerts").status_code == 401
    assert locked.post("/api/session", json={"code": "wrong"}).status_code == 401
    assert locked.get("/api/alerts", headers={"Authorization": "Bearer forged.token"}).status_code == 401


def test_with_code_api_opens_and_roles_come_from_token(locked: TestClient) -> None:
    auth = {"Authorization": f"Bearer {_token(locked)}"}
    assert locked.get("/api/alerts", headers=auth).status_code == 200
    assert locked.get("/api/alerts", headers={**auth, "X-FieldOps-Role": "admin"}).status_code == 403


def test_tampered_or_expired_token_rejected(locked: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    token = _token(locked)
    body, sig = token.split(".")
    assert access.verify(body + "x." + sig) is None
    monkeypatch.setattr(access, "TOKEN_TTL_S", -1)
    assert access.verify(access.issue(["technician"])) is None


def test_code_attempts_are_limited(locked: TestClient) -> None:
    codes = [locked.post("/api/session", json={"code": "nope"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[-1] == 429


def _attempts(c: TestClient, forwarded: list[str]) -> list[int]:
    return [
        c.post("/api/session", json={"code": "nope"}, headers={"X-Forwarded-For": f}).status_code for f in forwarded
    ]


def test_a_forged_address_does_not_reset_the_attempt_limit(locked: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Behind CloudFront and the load balancer, what the visitor sent stays in front of the two real entries."""
    monkeypatch.setenv("FIELDOPS_TRUSTED_PROXIES", "2")
    forged = [f"10.0.0.{i}, 203.0.113.9, 130.176.0.1" for i in range(12)]
    assert _attempts(locked, forged) == [401] * 10 + [429] * 2
    assert _attempts(locked, ["203.0.113.10, 130.176.0.1"]) == [401], "another visitor is not locked out"


def test_without_trusted_proxies_the_header_is_ignored(locked: TestClient) -> None:
    assert _attempts(locked, [f"10.0.0.{i}" for i in range(12)]) == [401] * 10 + [429] * 2


def test_addresses_of_one_ipv6_network_share_the_limit(locked: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIELDOPS_TRUSTED_PROXIES", "2")
    assert _attempts(locked, [f"2001:db8:1:2::{i:x}, 130.176.0.1" for i in range(12)]) == [401] * 10 + [429] * 2


def test_security_headers_and_no_cors(locked: TestClient) -> None:
    r = locked.get("/api/health", headers={"Origin": "https://evil.example"})
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "access-control-allow-origin" not in r.headers


def test_daily_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    cap = access.DailyCap()
    monkeypatch.setenv("FIELDOPS_DAILY_RUN_CAP", "2")
    assert [cap.take() for _ in range(3)] == [True, True, False]


def test_reset_is_planner_only(env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    from app import main

    c = TestClient(main.app)
    assert c.post("/api/admin/reset-cmms", headers={"X-FieldOps-Role": "technician"}).status_code == 403
    r = c.post("/api/admin/reset-cmms", headers={"X-FieldOps-Role": "planner"})
    assert r.status_code == 200 and r.json()["work_orders"] >= 150
