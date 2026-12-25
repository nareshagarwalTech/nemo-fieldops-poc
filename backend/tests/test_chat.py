"""The chat client: retries, budgets, broken tool arguments and the JSON repair try. No network."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from core import chat
from core.chat import Budget, BudgetExceededError, ChatClient, ChatError, ask_json, find_json


def reply(content: str | None = "hi", calls: list[dict[str, Any]] | None = None) -> httpx.Response:
    message = {"role": "assistant", "content": content, "tool_calls": calls}
    usage = {"prompt_tokens": 10, "completion_tokens": 5}
    return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}], "usage": usage})


def client(*answers: httpx.Response, monkeypatch: pytest.MonkeyPatch) -> tuple[ChatClient, list[dict[str, Any]]]:
    seen: list[dict[str, Any]] = []
    left = list(answers)

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return left.pop(0)

    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(chat.asyncio, "sleep", no_sleep)
    return ChatClient("http://model.test/v1", transport=httpx.MockTransport(handle)), seen


async def test_a_busy_endpoint_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    c, seen = client(httpx.Response(429), httpx.Response(503), reply(), monkeypatch=monkeypatch)
    budget = Budget(5, 1000, 60)
    got = await c.complete("m", [{"role": "user", "content": "x"}], budget=budget)
    assert got.text == "hi" and len(seen) == 3
    assert (budget.used_calls, budget.used_tokens) == (1, 15)


async def test_a_refusal_is_not_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    c, seen = client(httpx.Response(404, text="no such model"), monkeypatch=monkeypatch)
    with pytest.raises(ChatError, match="404"):
        await c.complete("m", [])
    assert len(seen) == 1


@pytest.mark.parametrize(
    "budget", [Budget(1, 999, 60, used_calls=1), Budget(9, 10, 60, used_tokens=10), Budget(9, 9, 0)]
)
async def test_a_spent_budget_stops_before_the_call(budget: Budget, monkeypatch: pytest.MonkeyPatch) -> None:
    c, seen = client(monkeypatch=monkeypatch)
    with pytest.raises(BudgetExceededError):
        await c.complete("m", [], budget=budget)
    assert seen == []


async def test_broken_tool_arguments_are_marked_and_not_sent_back(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = [{"id": "a", "function": {"name": "t", "arguments": '{"x": 1'}}]
    c, _ = client(reply(None, calls), monkeypatch=monkeypatch)
    got = await c.complete("m", [])
    assert got.tool_calls[0].arguments is None
    assert got.as_message()["tool_calls"][0]["function"]["arguments"] == "{}"


async def test_json_gets_one_repair_try(monkeypatch: pytest.MonkeyPatch) -> None:
    def check(v: dict[str, Any]) -> dict[str, Any]:
        if "kind" not in v:
            raise ValueError("kind is missing")
        return v

    c, seen = client(reply("{}"), reply('```json\n{"kind": "late"}\n```'), monkeypatch=monkeypatch)
    assert await ask_json(c, "m", [], check) == {"kind": "late"}
    assert "kind is missing" in seen[1]["messages"][-1]["content"]
    c, _ = client(reply("no"), reply("still no"), monkeypatch=monkeypatch)
    assert await ask_json(c, "m", [], check) is None


def test_json_is_found_among_words() -> None:
    assert find_json('Here {not json} it is: {"a": {"b": 1}} done') == {"a": {"b": 1}}
    assert find_json("nothing") is None


def test_thinking_is_removed_even_when_it_was_cut_off() -> None:
    assert chat.strip_thinking("<think>x</think> answer") == "answer"
    assert chat.strip_thinking("answer <think>cut") == "answer"


def test_missing_closing_brackets_are_added_and_nothing_else_is_repaired() -> None:
    whole = '{"action": "a}", "claims": [{"ids": ["x"]}]}'
    assert find_json(whole[:-1]) == json.loads(whole)
    assert find_json("```json\n" + whole[:-1] + "\n```") == json.loads(whole)
    assert find_json('{"amount": 12') is None
    assert find_json('{"text": "cut off in the mid') is None
