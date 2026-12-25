"""The tool gateway: who may call what, how much, and the audit row every call leaves."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from core import access
from core.gateway import Caller, Gateway, Policy, issue_run_token
from core.store import SqliteStore
from packs.supplychain.policy import CREDIT_LIMIT

POLICY = Path(__file__).resolve().parents[1] / "packs" / "supplychain" / "gateway_policy.yaml"


@pytest.fixture
def store(tmp_path: Path) -> SqliteStore:
    return SqliteStore(tmp_path / "runs.sqlite")


@pytest.fixture
def gateway(store: SqliteStore) -> Gateway:
    return Gateway("supplychain", Policy.load(POLICY), lambda: store)


def token(role: str, **kwargs: Any) -> str:
    return issue_run_token(Caller("harrowfen", role, "run-1", "2026-10-01T00:00:00+00:00"), **kwargs)


def ok(_: Caller) -> dict[str, Any]:
    return {"status": "ok"}


def never(_: Caller) -> dict[str, Any]:
    raise AssertionError("the tool ran although the call was refused")


def test_an_allowed_call_runs_as_the_token_says_and_is_audited(gateway: Gateway, store: SqliteStore) -> None:
    seen: list[Caller] = []

    def run(caller: Caller) -> dict[str, Any]:
        seen.append(caller)
        return {"rows": []}

    assert gateway.call(token("data_analyst"), "query_data", {"name": "payments"}, run) == {"rows": []}
    assert seen == [Caller("harrowfen", "data_analyst", "run-1", "2026-10-01T00:00:00+00:00")]
    (row,) = store.list_tool_calls("run-1")
    assert (row["decision"], row["tool"], row["tenant"]) == ("allowed", "query_data", "harrowfen")
    assert len(row["args_hash"]) == 64 and "payments" not in str(row)


@pytest.mark.parametrize(
    ("role", "tool", "args", "rule"),
    [
        ("data_analyst", "draft_credit_memo", {"credit_amount": 10}, "role_tools"),
        ("nobody", "query_data", {}, "role_tools"),
        ("drafter", "approve_action", {}, "role_tools"),
        ("drafter", "draft_credit_memo", {"credit_amount": CREDIT_LIMIT + 0.01}, "argument_limit"),
        ("drafter", "draft_credit_memo", {"credit_amount": float("nan")}, "argument_limit"),
        ("drafter", "draft_credit_memo", {"credit_amount": "9000"}, "argument_limit"),
    ],
)
def test_policy_refusals_name_the_rule(
    gateway: Gateway, store: SqliteStore, role: str, tool: str, args: dict[str, Any], rule: str
) -> None:
    out = gateway.call(token(role), tool, args, never)
    assert out["status"] == "rejected" and out["rail"] == f"gateway.{rule}"
    (row,) = store.list_tool_calls("run-1")
    assert (row["decision"], row["rule"]) == ("denied", rule)


def test_the_credit_limit_itself_is_allowed(gateway: Gateway) -> None:
    assert gateway.call(token("drafter"), "draft_credit_memo", {"credit_amount": CREDIT_LIMIT}, ok) == {"status": "ok"}


def test_a_write_tool_needs_a_valid_run_token(gateway: Gateway, store: SqliteStore) -> None:
    good = token("drafter")
    body, sig = good.split(".")
    forged = token("data_analyst").split(".")[0] + "." + sig
    bad = [None, "", "junk", body, forged, token("drafter", ttl_s=-1), access.issue(["planner"])]
    for t in bad:
        out = gateway.call(t, "draft_credit_memo", {"credit_amount": 1}, never)
        assert out["rail"] == "gateway.authentication", t
    assert {r["decision"] for r in store.list_tool_calls()} == {"denied"}


def test_a_tenant_is_held_to_its_rate_without_touching_the_other(store: SqliteStore) -> None:
    policy = Policy("t", {"data_analyst": frozenset({"query_data"})}, calls_per_minute=2)
    gw = Gateway("supplychain", policy, lambda: store)
    outs = [gw.call(token("data_analyst"), "query_data", {}, ok) for _ in range(3)]
    assert [o["status"] for o in outs] == ["ok", "ok", "rejected"] and outs[2]["rail"] == "gateway.tenant_rate"
    other = issue_run_token(Caller("pellbrook", "data_analyst", "run-2"))
    assert gw.call(other, "query_data", {}, ok)["status"] == "ok"


def test_concurrent_calls_are_capped_and_the_slot_is_given_back(store: SqliteStore) -> None:
    policy = Policy("t", {"data_analyst": frozenset({"query_data"})}, concurrent_calls=1)
    gw = Gateway("supplychain", policy, lambda: store)
    inside, release = threading.Event(), threading.Event()

    def slow(_: Caller) -> dict[str, Any]:
        inside.set()
        release.wait(5)
        raise RuntimeError("the tool failed")

    def first() -> None:
        with pytest.raises(RuntimeError):
            gw.call(token("data_analyst"), "query_data", {}, slow)

    t = threading.Thread(target=first)
    t.start()
    assert inside.wait(5)
    assert gw.call(token("data_analyst"), "query_data", {}, never)["rail"] == "gateway.tenant_concurrency"
    release.set()
    t.join()
    assert gw.call(token("data_analyst"), "query_data", {}, ok)["status"] == "ok"
    assert sorted(r["decision"] for r in store.list_tool_calls()) == ["allowed", "denied", "error"]


def test_no_role_may_call_anything_that_approves_or_applies() -> None:
    tools = set().union(*Policy.load(POLICY).roles.values())
    assert not [t for t in tools if any(w in t for w in ("approve", "apply", "execute", "release"))]
