"""Post-deploy smoke test against the live URL. Needs no access code: it checks the doors, not the rooms.

backend/.venv/bin/python scripts/smoke_live.py https://dxxxx.cloudfront.net
"""

from __future__ import annotations

import sys

import httpx


def main(url: str) -> int:
    base = url.rstrip("/")
    checks: list[tuple[str, bool]] = []
    with httpx.Client(timeout=20, follow_redirects=True) as c:
        health = c.get(f"{base}/api/health")
        checks.append(("health 200", health.status_code == 200 and health.json().get("status") == "ok"))
        parts = health.json().get("checks", {})
        found = parts.get("index_chunks") if parts.get("manual_search") == "vector" else parts.get("keyword_passages")
        checks.append((f"manual search works ({parts.get('manual_search')})", isinstance(found, int) and found > 0))
        checks.append(("access code required", c.get(f"{base}/api/session/status").json().get("required") is True))
        checks.append(("API closed without a token", c.get(f"{base}/api/alerts").status_code == 401))
        checks.append(("wrong code refused", c.post(f"{base}/api/session", json={"code": "wrong"}).status_code == 401))
        page = c.get(f"{base}/")
        checks.append(("UI served", page.status_code == 200 and "FieldOps Copilot" in page.text))
        checks.append(("security headers", page.headers.get("x-content-type-options") == "nosniff"))
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
