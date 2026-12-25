"""Every route is closed without a session, and no secret of any service reaches a log line, a span or an event."""

from __future__ import annotations

import io
import json
import logging
import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from core import access, tracing
from tests.test_access import _token, locked  # noqa: F401 - a fixture

FAKE_DATABRICKS = "dapi" + "0a" * 16  # made up here, so no token-shaped text is in the repository
ANALYST = {"X-FieldOps-Role": "analyst"}


def _all(routes: object) -> list[APIRoute]:
    """Newer FastAPI keeps an included router as one entry, so look inside each one."""
    found: list[APIRoute] = []
    for r in routes:  # type: ignore[attr-defined]
        if isinstance(r, APIRoute):
            found.append(r)
        elif inner := getattr(r, "routes", None):
            found += _all(inner)
    return found


def _calls(client: TestClient) -> list[tuple[str, str]]:
    paths = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    return [
        (method.upper(), re.sub(r"\{[^}]*\}", "x", path))
        for path, item in paths.items()
        for method in item
        if path not in access.OPEN_PATHS
    ]


def test_every_route_needs_a_session(locked: TestClient) -> None:  # noqa: F811
    calls = _calls(locked)
    assert len(calls) > 40
    assert any("/scale/workers/" in p for _, p in calls) and any(p == "/api/decisions" for _, p in calls)
    still_open = [(m, p) for m, p in calls if locked.request(m, p, json={}).status_code != 401]
    assert still_open == []


def test_only_open_paths_are_missing_from_the_check(locked: TestClient) -> None:  # noqa: F811
    listed = {p for p in locked.app.openapi()["paths"]}  # type: ignore[attr-defined]
    hidden = {r.path for r in _all(locked.app.routes) if r.path.startswith("/api") and r.path not in listed}  # type: ignore[attr-defined]
    assert hidden == set()


def test_an_analyst_cannot_touch_the_cluster(locked: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Who may approve is tested in test_desk_approvals.py."""
    monkeypatch.setenv("DESK_SCALE", "local")
    auth = {"Authorization": f"Bearer {_token(locked)}"} | ANALYST
    for path in ("load", "stop", "workers/x/kill"):
        assert locked.post(f"/api/supplychain/scale/{path}", headers=auth, json={}).status_code in (403, 422), path
    good = {"factor": 1, "seconds": 5}
    assert locked.post("/api/supplychain/scale/load", headers=auth, json=good).status_code == 403


@pytest.mark.parametrize(
    "secret, text",
    [
        ("nvapi-TESTKEY0123456789abcdefSECRET", "key nvapi-TESTKEY0123456789abcdefSECRET"),
        ("s3cretpassw0rd", "could not reach postgresql://desk:s3cretpassw0rd@postgres:5432/desk"),
        ("k" * 40, "session key " + "k" * 40),
        (FAKE_DATABRICKS, f"token {FAKE_DATABRICKS}"),
        ("abc.def-ghi_jkl012", "Authorization: Bearer abc.def-ghi_jkl012"),
    ],
)
def test_no_secret_of_a_service_is_logged(secret: str, text: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIELDOPS_SESSION_KEY", "k" * 40)
    tracing.setup("test")
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.setFormatter(tracing.JsonFormatter("test"))
    logger = logging.getLogger("fieldops")
    logger.addHandler(handler)
    try:
        tracing.log(logging.ERROR, text, detail={"error": text})
    finally:
        logger.removeHandler(handler)
    assert "error" in out.getvalue() and secret not in out.getvalue()
    assert secret not in str(tracing._attr({"error": text}))


def test_no_secret_is_in_the_repository_settings() -> None:
    k8s = Path(__file__).resolve().parents[2] / "deploy" / "k8s"
    for file in k8s.glob("*.yaml"):
        for line in file.read_text().splitlines():
            assert not re.search(r"(password|key|token)\S*:\s*['\"]?[A-Za-z0-9+/_-]{16,}['\"]?\s*$", line, re.I), (
                file.name,
                json.dumps(line),
            )
