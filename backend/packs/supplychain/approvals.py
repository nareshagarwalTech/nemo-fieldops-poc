"""Who has to approve a drafted action, and sending an approved one to the ERP. No model reaches this code.

An action has one approval record. A credit memo above the second-approver limit has two: the operations manager's, and
then one that only the finance lead may decide, who must be another person.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import threading
from collections.abc import Callable
from typing import Any

import httpx

from core import store
from core.bus import Consumer, KafkaConsumer, KafkaPublisher, MemoryBus, Publisher
from core.tracing import inject_headers, span
from packs.supplychain import events as ev
from packs.supplychain.policy import CREDIT_LIMIT, CREDIT_SECOND_APPROVER
from packs.supplychain.tools import DOMAIN, SECOND_ROLE

CONFIRM_SECONDS = float(os.environ.get("DESK_CONFIRM_SECONDS", "15"))


class NotApprovedError(RuntimeError):
    """The action has no complete approval, so it must not reach the ERP."""


def needs_second(row: dict[str, Any]) -> bool:
    return row["action"] == "draft_credit_memo" and float(row["payload"]["credit_amount"]) > CREDIT_SECOND_APPROVER


def standing(action_id: str) -> dict[str, Any] | None:
    """The approval with its overall status: pending, awaiting_second, approved or rejected."""
    db = store.for_domain(DOMAIN)
    first = db.get_approval(action_id)
    if first is None or first["domain"] != DOMAIN:
        return None
    steps = [first]
    if needs_second(first) and first["status"] == "approved":
        second = db.request_approval(
            f"{action_id}-2",
            first["run_id"],
            first["action"],
            first["payload"],
            (SECOND_ROLE,),
            DOMAIN,
            first["tenant"],
        )
        steps.append(second)
    last = steps[-1]
    waiting = len(steps) == 2 and last["status"] == "pending"
    return first | {
        "status": "awaiting_second" if waiting else last["status"],
        "roles": last["roles"],
        "needs_second_approver": needs_second(first),
        **{k: last[k] or first[k] for k in ("actor", "role", "reason")},
        "steps": [{k: s[k] for k in ("actor", "role", "status", "reason", "decided_at", "roles")} for s in steps],
    }


def decide(action_id: str, decision: str, actor: str, role: str, reason: str = "") -> dict[str, Any]:
    """Record one person's decision on whichever step is waiting. Raises what the store raises, and PermissionError
    when the second approver is the first one again."""
    now = standing(action_id)
    if now is None:
        raise KeyError(action_id)
    waiting_id = action_id
    if now["status"] == "awaiting_second":
        waiting_id = f"{action_id}-2"
        if actor.strip().lower() == str(now["steps"][0]["actor"]).strip().lower():
            raise PermissionError("the second approver must be another person")
    elif now["status"] != "pending":
        raise store.AlreadyDecidedError(action_id)
    with span("desk.decision", action_id=action_id, decision=decision, role=role):
        store.for_domain(DOMAIN).decide_approval(waiting_id, decision, actor, role, reason)
    after = standing(action_id)
    assert after is not None
    return after


def approved_action(action_id: str) -> ev.ApprovedAction:
    """Build the ERP request from the stored approval alone. Checks the roles and the money limit once more."""
    row = standing(action_id)
    if row is None or row["status"] != "approved":
        raise NotApprovedError(f"{action_id} is {row['status'] if row else 'unknown'}, not approved")
    for step in row["steps"]:
        if step["status"] != "approved" or step["role"] not in step["roles"]:
            raise NotApprovedError(f"{action_id} was not approved by the right role")
    if row["action"] == "draft_credit_memo" and not float(row["payload"]["credit_amount"]) <= CREDIT_LIMIT:
        raise NotApprovedError(f"{action_id} is above the credit limit")
    return ev.ApprovedAction(
        action_id=action_id,
        tenant_id=row["tenant"],
        action=row["action"].removeprefix("draft_"),
        payload=row["payload"],
        approved_by=[ev.Approver(actor=s["actor"], role=s["role"]) for s in row["steps"]],
    )


class ErpLink:
    """Sends approved actions to the ERP and listens for its confirmation events."""

    def __init__(
        self, http: httpx.AsyncClient, publisher: Publisher, listen: Callable[[], Consumer], embedded: Any = None
    ) -> None:
        self.http, self.publisher, self.embedded = http, publisher, embedded
        self._listen = listen  # connects when somebody first waits for a confirmation
        self._consumer: Consumer | None = None
        self.seen: dict[str, dict[str, Any]] = {}
        self.lock = threading.Lock()

    async def apply(self, approval: dict[str, Any]) -> dict[str, Any]:
        action = await asyncio.to_thread(approved_action, approval["approval_id"])  # read again, never trusted
        body = action.model_dump(mode="json")
        with span("desk.apply", action_id=action.action_id, action=action.action):
            self.publisher.publish(ev.ACTIONS, action.tenant_id, json.dumps(body).encode())
            await asyncio.to_thread(self.publisher.flush)
            r = await self.http.post("/actions", json=body, headers=inject_headers())
        if r.status_code != 200:
            raise RuntimeError(f"the ERP refused the action: HTTP {r.status_code} {r.text[:200]}")
        return dict(r.json())

    async def confirmation(self, action_id: str) -> dict[str, Any] | None:
        give_up = asyncio.get_running_loop().time() + CONFIRM_SECONDS
        while True:
            await asyncio.to_thread(self._read)
            if action_id in self.seen:
                return self.seen[action_id]
            if asyncio.get_running_loop().time() > give_up:
                return None
            await asyncio.sleep(0.1)

    def _read(self) -> None:
        with self.lock:
            if self.embedded is not None:
                self.embedded.publish_outbox(self.publisher)
            self._consumer = self._consumer or self._listen()
            for m in self._consumer.poll(timeout=0.2):
                e = ev.Event.model_validate_json(m.value)
                self.seen[e.payload["action_id"]] = e.model_dump(mode="json")
            self._consumer.commit()


def embedded_link(path: str = ":memory:") -> ErpLink:
    """The mock ERP inside this process, for a single container: the same API and outbox, without a network."""
    from packs.supplychain.erp import Erp, create_erp

    bus, erp = MemoryBus(), Erp(path)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(create_erp(erp, None)), base_url="http://erp.local")
    return ErpLink(http, bus, lambda: bus.consumer("desk", (ev.CONFIRMATIONS,)), erp)


def link_from_env() -> ErpLink:
    if not (url := os.environ.get("DESK_ERP_URL")):
        return embedded_link(os.environ.get("DESK_ERP_DB", ":memory:"))
    servers = os.environ["DESK_KAFKA"]
    # Every process hears every confirmation: with one shared group, the one that waits might not be the one told.
    group = f"desk-confirmations-{socket.gethostname()}-{os.getpid()}"
    return ErpLink(
        httpx.AsyncClient(base_url=url, timeout=20),
        KafkaPublisher(servers),
        lambda: KafkaConsumer(servers, group, (ev.CONFIRMATIONS,)),
    )
