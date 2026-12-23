"""A scripted model for the exception team. It answers each role from the seeded world, so tests need no network."""

from __future__ import annotations

import json
from typing import Any

from core.chat import Budget, Reply, ToolCall
from tests.desk import Desk
from tests.test_desk_lake import solve

ACTION_KEYS = ("mode", "source_dc", "freight_cost", "credit_amount", "disputed_amount", "correct_price", "allocation")


class FakeChat:
    """`spoil(role, turn, reply)` may change what a role says; it returns the new text, a list of calls, or None."""

    def __init__(self, desk: Desk, case: dict[str, Any], spoil: Any = None) -> None:
        self.desk, self.case, self.spoil = desk, case, spoil
        self.asked: list[str] = []
        self.seen: list[list[dict[str, Any]]] = []

    async def complete(
        self, model: str, messages: Any, tools: Any = (), *, budget: Budget | None = None, **_: Any
    ) -> Reply:
        if budget:
            budget.check()
        system = messages[0]["content"]
        role = next(
            r
            for r, mark in {
                "triage": "You are triage",
                "planner": "You are the planner",
                "reviewer": "You are the reviewer",
                "drafter": "You are the drafter",
                "data_analyst": "You are the data analyst",
                "policy_researcher": "You are the policy researcher",
                "logistics": "You are the logistics",
            }.items()
            if mark in system
        )
        self.asked.append(role)
        self.seen.append([dict(m) for m in messages])
        said: Any = getattr(self, f"_{role}")(messages)
        if self.spoil is not None:
            changed = self.spoil(role, self.asked.count(role), said)
            said = said if changed is None else changed
        calls = said if isinstance(said, list) else []
        text = "" if calls else said if isinstance(said, str) else json.dumps(said)
        if budget:
            budget.add(100)
        usage = {"input_tokens": 80, "output_tokens": 20, "total_tokens": 100}
        made = tuple(ToolCall(f"c{i}", n, a, json.dumps(a)) for i, (n, a) in enumerate(calls))
        return Reply(text, made, usage, model, 5)

    async def aclose(self) -> None:
        return None

    def _triage(self, _: Any) -> Any:
        return {"kind": self.case["type"], "confidence": 0.9, "reason": "the facts say so"}

    def _planner(self, _: Any) -> Any:
        work = "logistics" if self.case["type"] == "late_shipment" else "data_analyst"
        return {"goal": "g", "tasks": [{"specialist": s, "task": "look"} for s in (work, "policy_researcher")]}

    def _order(self, messages: Any) -> str:
        return str(json.loads(messages[1]["content"].split("Case: ")[1].split("\n")[0])["order_id"])

    def _data_analyst(self, messages: Any) -> Any:
        if messages[-1]["role"] == "tool":
            return self._findings(messages)
        kind = self.case["type"]
        if kind == "allocation_shortfall":
            dc, sku, week = self.case["key"].split("|")
            return [("split_stock", {"dc_id": dc, "sku": sku, "week_start": week})]
        order = {"order_id": self._order(messages)}
        names = ["order_lines"]
        if kind == "short_pay":
            names += ["shipment_lines", "proof_of_delivery", "invoices_and_credits", "payments"]
        return [("query_data", {"name": n, "params": order}) for n in names]

    def _logistics(self, messages: Any) -> Any:
        if messages[-1]["role"] == "tool":
            return self._findings(messages)
        return [("compare_rescue_options", {"order_id": self._order(messages)})]

    def _policy_researcher(self, messages: Any) -> Any:
        if messages[-1]["role"] == "tool":
            return self._findings(messages)
        return [("search_documents", {"query": f"playbook {self.case['type'].replace('_', ' ')}"})]

    def _findings(self, messages: Any) -> Any:
        from core.gateway import evidence_ids

        ids = sorted(set().union(*(evidence_ids(json.loads(m["content"])) for m in messages if m["role"] == "tool")))
        return {"findings": [{"text": "what the tools returned", "evidence_ids": ids}], "open_questions": []}

    def _reviewer(self, messages: Any) -> Any:
        found = json.loads(messages[1]["content"].split("Findings:\n")[1].split("\n")[0])
        action, numbers, _ = solve(self.desk, self.case)
        numbers = {k: v for k, v in numbers.items() if k in ACTION_KEYS}
        if self.case["type"] == "price_mismatch" and numbers:
            numbers["line_no"] = int(self.case["key"].split("#")[1])
        claims = [{"text": f["text"], "evidence_ids": f["evidence_ids"]} for f in found if f["evidence_ids"]]
        return {"action": action, "numbers": numbers, "summary": "Do this.", "root_cause": "x", "claims": claims}

    def _drafter(self, messages: Any) -> Any:
        job = json.loads(messages[1]["content"])
        return [(job["tool"], job["arguments"] | {"reason": "It follows the playbook."})]
