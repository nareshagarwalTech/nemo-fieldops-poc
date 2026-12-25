"""The replay model answers only what was recorded, and says so when it was not."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from core.chat import ChatClient, ChatError, RequestRate
from core.replay_model import Recordings, create, request_key

ANSWER = {
    "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 1},
    "model": "m",
    "id": "changes-every-time",
}
SAY = [{"role": "user", "content": "hi"}]


def client(app: object) -> ChatClient:
    return ChatClient("http://replay/v1", "NO_KEY", httpx.ASGITransport(app), RequestRate(0), attempts=1)  # type: ignore[arg-type]


async def test_records_then_replays_the_same_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY", "test-value")
    sent: list[httpx.Request] = []

    def nvidia(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json=ANSWER)

    kept = Recordings(tmp_path / "r.jsonl.gz")
    upstream = httpx.AsyncClient(transport=httpx.MockTransport(nvidia))
    assert (await client(create("record", kept, http=upstream)).complete("m", SAY)).text == "hello"
    assert sent[0].url.host == "integrate.api.nvidia.com"
    kept.save()

    again = Recordings(tmp_path / "r.jsonl.gz")
    assert "test-value" not in str(again.rows)
    app = create("replay", again, speed=1000)
    assert (await client(app).complete("m", SAY)).text == "hello"
    assert len(sent) == 1


async def test_an_unrecorded_request_fails_loudly(tmp_path: Path) -> None:
    app = create("replay", Recordings(tmp_path / "none.gz"))
    with pytest.raises(ChatError, match="no recording for this request"):
        await client(app).complete("m", SAY)
    assert app.state.counts == {"answered": 0, "unrecorded": 1}


def test_the_key_covers_what_changes_an_answer() -> None:
    base = {"model": "m", "messages": SAY, "temperature": 0}
    assert request_key(base) == request_key(base | {"stream": False, "user": "x"})
    assert request_key(base) != request_key(base | {"tools": [{"type": "function"}]})
    assert request_key(base) != request_key(base | {"messages": [{"role": "user", "content": "hi!"}]})
