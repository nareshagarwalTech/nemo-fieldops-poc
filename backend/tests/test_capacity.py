"""The capacity tables come from committed results, and an input nobody measured gives no answer."""

from __future__ import annotations

import sys
from typing import Any

import pytest

from core.paths import REPO

sys.path.insert(0, str(REPO / "eval"))
import capacity  # noqa: E402

M: dict[str, Any] = {
    "calls_per_case": 16.0,
    "input_tokens": 40_000,
    "output_tokens": 3_000,
    "cases_per_worker_minute": 10.0,
    "output_tokens_per_gpu_second": None,
}


def test_the_plan_is_plain_arithmetic_with_room_to_spare() -> None:
    p = capacity.plan(600, M)
    assert p["workers"] == 2  # 10 a minute over 7 a worker
    assert p["requests_per_minute"] == 160 and p["times_the_free_key"] == 4
    assert p["output_tokens_per_minute"] == 30_000


def test_gpus_are_worked_out_only_from_a_measurement() -> None:
    assert capacity.plan(600, M)["gpus"] is None
    assert capacity.plan(600, M | {"output_tokens_per_gpu_second": 500.0})["gpus"] == 2


@pytest.mark.skipif(not (capacity.RESULTS / "scale" / "limit.json").exists(), reason="the limit experiment has not run")
def test_the_document_holds_the_tables_the_results_give() -> None:
    held = capacity.DOC.read_text(encoding="utf-8").split(capacity.START)[1].split(capacity.END)[0].strip()
    assert held == capacity.text(capacity.inputs()), "run make capacity"
