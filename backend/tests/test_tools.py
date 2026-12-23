"""The five MCP tools, the NIM clients and the lockout/tagout rail."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import httpx
import pytest

from core.nim import Embedder, NimUnavailableError, Reranker
from packs.fieldops import tools as server
from packs.fieldops.tools import PartLine, ProcedureStep


def test_server_exposes_exactly_the_five_tools() -> None:
    names = sorted(t.name for t in asyncio.run(server.server.list_tools()))
    assert names == sorted(server.TOOL_NAMES)
    assert not any("approve" in n or "execute" in n for n in names)


def _mock_embedder(tmp_path: Path, seen: list[dict]) -> Embedder:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(
            200, json={"data": [{"index": i, "embedding": [float(i), 1.0]} for i in range(len(body["input"]))]}
        )

    return Embedder(model="m", cache=tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_query_and_passage_use_their_input_types(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY", "test-not-a-key")
    seen: list[dict] = []
    emb = _mock_embedder(tmp_path, seen)
    emb.embed(["what is the vibration alarm"], input_type="query")
    emb.embed(["Alarm thresholds. vibration alarm 7.1"], input_type="passage")
    assert [b["input_type"] for b in seen] == ["query", "passage"]


def test_index_uses_passage_and_search_uses_query(env: Path) -> None:
    from packs.fieldops.retrieval import Retriever
    from tests.conftest import FakeEmbedder, FakeReranker

    fake = FakeEmbedder()
    r = Retriever(fake, FakeReranker(), Path(__import__("os").environ["FIELDOPS_INDEX_DIR"]))  # type: ignore[arg-type]
    r.search("bearing wear")
    assert fake.calls == [(1, "query")]


def test_embedding_cache_avoids_second_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY", "test-not-a-key")
    seen: list[dict] = []
    emb = _mock_embedder(tmp_path, seen)
    emb.embed(["a", "b"], input_type="passage")
    emb.embed(["a", "b"], input_type="passage")
    assert len(seen) == 1


def test_degraded_nim_raises_clear_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY", "test-not-a-key")
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"detail": "DEGRADED"})))
    with pytest.raises(NimUnavailableError, match="400"):
        Embedder(model="m", cache=tmp_path, client=client).embed(["x"], input_type="query")


def test_reranker_maps_scores_back_to_input_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY", "test-not-a-key")
    resp = {"rankings": [{"index": 1, "logit": 5.0}, {"index": 0, "logit": -2.0}]}
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=resp)))
    assert Reranker(model="nvidia/x", client=client).rerank("q", ["a", "b"]) == [-2.0, 5.0]


def test_search_manuals_returns_four_cited_passages(env: Path) -> None:
    out = server.search_manuals("CX-400 journal bearing wear non-drive-end vibration", asset_type="compressor")
    assert len(out["passages"]) == 4
    assert all("#s" in p["chunk_id"] and p["doc_id"] and p["section"] for p in out["passages"])
    assert any(p["doc_id"].startswith("MAN-CX400") for p in out["passages"])
    assert out["passages"][0]["rerank_score"] is not None


def test_search_manuals_rerank_off(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIELDOPS_RERANK", "off")
    out = server.search_manuals("seal flush strainer")
    assert out["rerank"] is False and all(p["rerank_score"] is None for p in out["passages"])


def test_get_telemetry_shows_c104_drift(env: Path) -> None:
    out = server.get_telemetry("C-104", hours=72)
    vib = out["signals"]["vibration"]
    assert vib["latest"] > vib["alarm"] == 7.1
    assert vib["trend_per_day"] > 1.0


def test_get_telemetry_detects_m310_stuck_sensor(env: Path) -> None:
    out = server.get_telemetry("M-310", hours=720)
    assert out["signals"]["vibration"]["longest_flat_hours"] >= 24


def test_get_work_history_counts_repeats(env: Path) -> None:
    out = server.get_work_history("C-104")
    assert next(iter(out["failure_mode_counts"])) == "bearing_wear"
    assert "class_failure_mode_counts" in out


def test_check_parts_reports_stock(env: Path) -> None:
    out = server.check_parts("C-104", keyword="bearing")
    nde = next(p for p in out["parts"] if p["part_no"] == "PT-CX-BRG-NDE")
    assert nde["stock"] == 1 and nde["lead_time_days"] == 28


def _steps(loto: bool) -> list[ProcedureStep]:
    steps = [ProcedureStep(step="Take a vibration spectrum at the NDE bearing", chunk_id="MAN-CX400-VIB#s4")]
    if loto:
        steps.insert(
            0,
            ProcedureStep(
                step="Apply lockout/tagout per MAN-CX400-OM and prove zero energy", chunk_id="MAN-CX400-OM#s5"
            ),
        )
    return steps


def test_draft_work_order_is_awaiting_approval(env: Path) -> None:
    out = server.draft_work_order(
        "C-104",
        "Replace NDE bearing",
        "VIB",
        1,
        _steps(True),
        True,
        10.0,
        permit="general work permit",
        failure_mode="bearing_wear",
        parts=[PartLine(part_no="PT-CX-BRG-NDE")],
    )
    assert out["status"] == "awaiting_approval"
    row = (
        sqlite3.connect(env)
        .execute("SELECT status, approved_by FROM work_orders WHERE wo_id=?", (out["wo_id"],))
        .fetchone()
    )
    assert row == ("awaiting_approval", None)


@pytest.mark.parametrize(("loto", "permit"), [(False, "general work permit"), (True, None), (False, None)])
def test_loto_check_blocks_incomplete_drafts(env: Path, loto: bool, permit: str | None) -> None:
    before = sqlite3.connect(env).execute("SELECT COUNT(*) FROM work_orders").fetchone()[0]
    out = server.draft_work_order("C-104", "Replace NDE bearing", "VIB", 1, _steps(loto), loto, 10.0, permit=permit)
    assert out["status"] == "rejected" and out["rail"] == "loto_check"
    assert sqlite3.connect(env).execute("SELECT COUNT(*) FROM work_orders").fetchone()[0] == before


def test_flag_without_a_loto_step_is_still_blocked(env: Path) -> None:
    out = server.draft_work_order("C-104", "x", "VIB", 2, _steps(False), True, 4.0, permit="general work permit")
    assert out["rail"] == "loto_check"


def test_precision_script_scores_with_fakes(env: Path) -> None:
    import json
    import os
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))
    import precision_at_4

    from packs.fieldops.retrieval import Retriever
    from tests.conftest import FakeEmbedder, FakeReranker

    golden = json.loads((Path(__file__).resolve().parents[2] / "data" / "golden_set.json").read_text())["questions"]
    qs = [q for q in golden if q["category"] == "retrieval"]
    r = Retriever(FakeEmbedder(), FakeReranker(), Path(os.environ["FIELDOPS_INDEX_DIR"]))  # type: ignore[arg-type]
    res = precision_at_4.evaluate(r, qs)
    assert set(res["summary"]) == {"embed_only", "rerank_on", "delta_precision_at_4"}
    assert len(res["per_question"]) == 16
    assert 0.0 <= res["summary"]["embed_only"]["precision_at_4"] <= 1.0
