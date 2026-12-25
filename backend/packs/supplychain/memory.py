"""Long-term memory: resolved cases with their outcome and the person's decision. Hints for the reviewer, no more."""

from __future__ import annotations

from typing import Any

from core import store
from packs.supplychain.tools import DOMAIN

SHOWN = 3


def remember(state: dict[str, Any]) -> None:
    x, p = state["exception"], state["proposal"]
    decision = state.get("decision") or {}
    body = {
        "customer_id": x.get("customer_id"),
        "sku": (x.get("facts") or {}).get("sku") or (x.get("facts") or {}).get("claimed_sku"),
        "action": p["action"],
        "root_cause": p.get("root_cause", ""),
        "outcome": state["outcome"],
        "decision_reason": decision.get("reason", ""),
    }
    store.for_domain(DOMAIN).remember_case(x["exception_id"], DOMAIN, x["tenant_id"], x["kind"], x["as_of"], body)


def similar(x: dict[str, Any]) -> list[dict[str, Any]]:
    """The same tenant and kind only, same customer or product first, then the newest. Never a later case."""
    past = store.for_domain(DOMAIN).past_cases(DOMAIN, x["tenant_id"], x["kind"], x["as_of"])
    facts = x.get("facts") or {}
    sku = facts.get("sku") or facts.get("claimed_sku")

    def closeness(c: dict[str, Any]) -> int:
        return int(c["customer_id"] == x.get("customer_id") is not None) + int(c["sku"] == sku is not None)

    return sorted((c for c in past if c["case_id"] != x["exception_id"]), key=closeness, reverse=True)[:SHOWN]
