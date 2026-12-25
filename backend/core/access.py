"""Demo access: an access code exchanged for a signed session token, rate limits, a daily cap, security headers.

Off locally (FIELDOPS_REQUIRE_ACCESS_CODE unset). On AWS the code and the signing key come from Secrets
Manager as FIELDOPS_ACCESS_CODE and FIELDOPS_SESSION_KEY; neither is ever logged or returned.

A token is `<base64url payload>.<base64url HMAC-SHA256>`; the payload carries a session id, the roles the
holder may switch between, and an expiry. The role a request acts as still comes from X-FieldOps-Role and
must be one of the token's roles; approval stays a planner-only endpoint.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from core.tracing import log

TOKEN_TTL_S = 8 * 3600
OPEN_PATHS = {"/api/health", "/api/session", "/api/session/status"}
SESSION_ATTEMPTS = (10, 600.0)  # access-code attempts per IP per 10 minutes
RUNS_PER_IP = (60, 600.0)  # agent runs per IP per 10 minutes (per session is in core.serving)

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": CSP,
}


def recorded_only(domain: str) -> bool:
    """Whether this deployment shows only recorded runs of a domain (REPLAY_ONLY lists the domain IDs)."""
    return domain in [d.strip() for d in os.environ.get("REPLAY_ONLY", "").split(",")]


def refuse_changes(domain: str) -> Callable[[Request], None]:
    """A dependency for a domain's routes: on a recorded-only deployment, they can be read and nothing else."""

    def check(request: Request) -> None:
        if request.method not in ("GET", "HEAD") and recorded_only(domain):
            log(logging.INFO, "refused on a recorded-only deployment", domain=domain)
            raise HTTPException(403, "This copy shows recorded runs only. Nothing can be started or decided here.")

    return check


def required() -> bool:
    return os.environ.get("FIELDOPS_REQUIRE_ACCESS_CODE", "") == "1"


def _key() -> bytes:
    key = os.environ.get("FIELDOPS_SESSION_KEY", "")
    if required() and len(key) < 32:
        raise HTTPException(503, "demo is not configured yet")
    return key.encode() or b"local-dev-only-not-a-secret"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue(roles: list[str]) -> str:
    payload = {"sid": secrets.token_hex(8), "roles": roles, "exp": int(time.time()) + TOKEN_TTL_S}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return f"{body}.{_b64(hmac.new(_key(), body.encode(), hashlib.sha256).digest())}"


def verify(token: str) -> dict[str, Any] | None:
    try:
        body, sig = token.split(".", 1)
        good = hmac.new(_key(), body.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(good, _unb64(sig)):
            return None
        payload: dict[str, Any] = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    return payload if payload.get("exp", 0) > time.time() else None


def client_ip(request: Request) -> str:
    """The visitor's address, for the limits. Never a value the visitor could have written.

    Each proxy adds the address it was called from to the end of X-Forwarded-For, and whatever the visitor sent stays
    in front. So only the last FIELDOPS_TRUSTED_PROXIES entries are ours: on AWS that is 2, CloudFront adding the
    visitor and the load balancer adding CloudFront. With 0, the default, the header is ignored.
    """
    peer = request.client.host if request.client else "unknown"
    hops = int(os.environ.get("FIELDOPS_TRUSTED_PROXIES", "0"))
    chain = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",")]
    found = chain[-hops] if 0 < hops <= len(chain) else peer
    try:
        ip = ipaddress.ip_address(found)
    except ValueError:
        return peer
    # One IPv6 customer usually holds a whole /64, so a single address would be a limit they can walk around.
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)


class Window:
    """Sliding-window counter per key."""

    def __init__(self, limit: int, seconds: float) -> None:
        self.limit, self.seconds = limit, seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.seconds:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


session_attempts = Window(*SESSION_ATTEMPTS)
runs_per_ip = Window(*RUNS_PER_IP)


class DailyCap:
    """Total agent runs per UTC day across everyone (FIELDOPS_DAILY_RUN_CAP, 0 = no cap)."""

    def __init__(self) -> None:
        self._day, self._count = "", 0
        self._lock = threading.Lock()

    def take(self) -> bool:
        cap = int(os.environ.get("FIELDOPS_DAILY_RUN_CAP", "0"))
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        with self._lock:
            if today != self._day:
                self._day, self._count = today, 0
            if cap and self._count >= cap:
                return False
            self._count += 1
            return True

    def used(self) -> int:
        return self._count


daily_cap = DailyCap()


def check_code(code: str, request: Request, roles: list[str]) -> str:
    """Exchange the access code for a token, with a per-IP attempt limit."""
    if not session_attempts.hit(client_ip(request)):
        raise HTTPException(429, "too many attempts; try again in a few minutes")
    expected = os.environ.get("FIELDOPS_ACCESS_CODE", "")
    if required() and (not expected or not hmac.compare_digest(code.encode(), expected.encode())):
        raise HTTPException(401, "that access code is not right")
    return issue(roles)


class AccessMiddleware(BaseHTTPMiddleware):
    """Security headers on every response; when required, a valid token on every /api call but the open ones."""

    def __init__(self, app: ASGIApp, default_role: str) -> None:
        super().__init__(app)
        self.default_role = default_role

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if required() and path.startswith("/api/") and path not in OPEN_PATHS:
            auth = request.headers.get("authorization", "")
            payload = verify(auth[7:]) if auth.lower().startswith("bearer ") else None
            if payload is None:
                return self._headers(JSONResponse({"detail": "access code required"}, status_code=401))
            wanted = (request.headers.get("x-fieldops-role") or self.default_role).lower()
            if wanted not in payload.get("roles", []):
                return self._headers(JSONResponse({"detail": "role not allowed for this session"}, status_code=403))
            request.state.session_id = payload["sid"]
        return self._headers(await call_next(request))

    @staticmethod
    def _headers(response: Response) -> Response:
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response
