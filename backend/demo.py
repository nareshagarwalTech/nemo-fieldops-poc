"""FieldOps demo CLI. Calls the same HTTP API as the UI.

  python demo.py ask "Why is C-104 vibration rising?" [--no-rerank] [--model ID]
  python demo.py alert C-104            # asset ID or alert ID (ALT-1001); investigates and drafts a work order
  python demo.py approve WO-24176 [--reject] [--reason "..."]
  python demo.py replay <run_id>
  python demo.py smoke

FIELDOPS_API sets the API base URL (default http://127.0.0.1:8077).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap
from typing import Any

import httpx

API = os.environ.get("FIELDOPS_API", "http://127.0.0.1:8077")
TIMEOUT = httpx.Timeout(10.0, read=300.0)


def _short(value: Any, width: int = 110) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= width else text[: width - 3] + "..."


def show(event: dict[str, Any]) -> None:
    t = event["type"]
    if t == "run_started":
        print(f"run {event['run_id']}  trace {event.get('trace_id') or '-'}  options {event['options']}")
    elif t == "step_started" and event["kind"] == "tool":
        print(f"  -> {event['name']}({_short(event.get('input') or {}, 80)})")
    elif t == "step_finished" and event["kind"] == "tool":
        flag = " ERROR" if event.get("is_error") else ""
        print(f"  <- {event['name']} {event.get('duration_ms')} ms{flag}: {_short(event.get('output'), 90)}")
    elif t == "step_finished":
        print(f"  .. model turn {event.get('duration_ms')} ms")
    elif t == "heartbeat":
        print(f"  .. working ({event['elapsed_ms'] // 1000} s)")
    elif t == "final_answer":
        print("\n" + "\n".join(textwrap.fill(line, 100) if line else "" for line in event["text"].splitlines()))
        wo = event.get("work_order")
        print(f"\ntools: {', '.join(event['tools_called'])}")
        print(f"citations: {', '.join(event['citations']) or 'none'}")
        if wo:
            print(
                f"work order: {wo.get('wo_id', '-')} status {wo.get('status')}"
                + (f" ({wo.get('reason')})" if wo.get("reason") else "")
            )
        print(f"duration {event['duration_ms'] / 1000:.1f} s  usage {event.get('usage')}")
    elif t == "blocked":
        print(f"\nBLOCKED by {event['rail']} at {event['stage']}: {event['reason']}")
    elif t == "error":
        print(f"\nERROR: {event['message']}", file=sys.stderr)


def stream(path: str, body: dict[str, Any]) -> dict[str, Any] | None:
    last = None
    with httpx.Client(base_url=API, timeout=TIMEOUT) as client, client.stream("POST", path, json=body) as r:
        if r.status_code != 200:
            r.read()
            sys.exit(f"{r.status_code}: {r.text}")
        for line in r.iter_lines():
            if line.startswith("data: "):
                last = json.loads(line[6:])
                show(last)
    return last


def _options(args: argparse.Namespace) -> dict[str, Any]:
    opts: dict[str, Any] = {"rerank": not args.no_rerank, "guardrails": not args.no_guardrails}
    if args.model:
        opts["model"] = args.model
    return opts


def cmd_ask(args: argparse.Namespace) -> int:
    last = stream("/api/ask", {"question": args.question, "options": _options(args)})
    return 0 if last and last["type"] == "final_answer" else 1


def cmd_alert(args: argparse.Namespace) -> int:
    alerts = httpx.get(f"{API}/api/alerts", timeout=TIMEOUT).json()
    key = args.target.upper()
    match = [a for a in alerts if a["alert_id"].upper() == key] or [
        a for a in alerts if a["asset_id"].upper() == key and a["status"] == "open"
    ]
    if not match:
        sys.exit(f"no open alert for {args.target}")
    alert = match[0]
    print(f"{alert['alert_id']} {alert['asset_id']} [{alert['severity']}] {alert['message']}\n")
    last = stream(
        f"/api/alerts/{alert['alert_id']}/investigate", {"options": _options(args), "draft": not args.no_draft}
    )
    return 0 if last and last["type"] == "final_answer" else 1


def cmd_approve(args: argparse.Namespace) -> int:
    action = "reject" if args.reject else "approve"
    r = httpx.post(
        f"{API}/api/work-orders/{args.wo_id}/{action}",
        headers={"X-FieldOps-Role": args.role},
        json={"actor": args.actor, "reason": args.reason},
        timeout=TIMEOUT,
    )
    print(r.status_code, r.json())
    return 0 if r.status_code == 200 else 1


def cmd_replay(args: argparse.Namespace) -> int:
    r = httpx.get(f"{API}/api/runs/{args.run_id}", timeout=TIMEOUT)
    if r.status_code != 200:
        sys.exit(f"{r.status_code}: {r.text}")
    for event in r.json()["events"]:
        show(event)
    return 0


def cmd_smoke(args: argparse.Namespace) -> int:
    health = httpx.get(f"{API}/api/health", timeout=TIMEOUT).json()
    print("health", health)
    print("alerts", len(httpx.get(f"{API}/api/alerts", timeout=TIMEOUT).json()))
    print("assets", len(httpx.get(f"{API}/api/assets", timeout=TIMEOUT).json()))
    queue = httpx.get(f"{API}/api/work-orders?status=awaiting_approval", timeout=TIMEOUT).json()
    print("awaiting approval", [w["wo_id"] for w in queue])
    denied = httpx.post(
        f"{API}/api/work-orders/WO-00000/approve", headers={"X-FieldOps-Role": "technician"}, timeout=TIMEOUT
    )
    print("technician approve ->", denied.status_code)
    ok = health["status"] == "ok" and denied.status_code == 403
    if args.live:
        last = stream(
            "/api/ask", {"question": "What is the latest vibration reading on P-207?", "options": {"rerank": False}}
        )
        ok = ok and last is not None and last["type"] == "final_answer"
    print("SMOKE", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("ask", "alert"):
        s = sub.add_parser(name)
        s.add_argument("question" if name == "ask" else "target")
        s.add_argument("--no-rerank", action="store_true")
        s.add_argument("--no-guardrails", action="store_true")
        s.add_argument("--model")
        if name == "alert":
            s.add_argument("--no-draft", action="store_true")
    s = sub.add_parser("approve")
    s.add_argument("wo_id")
    s.add_argument("--reject", action="store_true")
    s.add_argument("--reason", default="")
    s.add_argument("--actor", default="planner-demo")
    s.add_argument("--role", default="planner")
    sub.add_parser("replay").add_argument("run_id")
    sub.add_parser("smoke").add_argument("--live", action="store_true")
    args = p.parse_args()
    return {"ask": cmd_ask, "alert": cmd_alert, "approve": cmd_approve, "replay": cmd_replay, "smoke": cmd_smoke}[
        args.cmd
    ](args)


if __name__ == "__main__":
    raise SystemExit(main())
