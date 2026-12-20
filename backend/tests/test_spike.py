"""Phase 0 spike tests. The live test calls hosted NIM and is skipped by default (run with -m live)."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

SPIKE = Path(__file__).resolve().parents[1] / "spike"
sys.path.insert(0, str(SPIKE))


def test_stub_server_exposes_exactly_one_tool() -> None:
    import stub_mcp_server

    tools = asyncio.run(stub_mcp_server.server.list_tools())
    assert [t.name for t in tools] == ["get_telemetry"]


def test_stub_tool_returns_synthetic_reading() -> None:
    import stub_mcp_server

    assert stub_mcp_server.get_telemetry("C-104")["vibration_mm_s"] == 7.9


def test_spike_config_uses_deepagents_and_relay() -> None:
    import hello_agent

    mapping = hello_agent.build_config().model_dump(mode="json")
    assert mapping["harness"]["adapter_id"] == "nvidia.fabric.langchain.deepagents"
    assert mapping["relay"]["observability"]["atif"]["enabled"] is True
    assert mapping["runtime"]["artifacts"], "Relay needs runtime.artifacts (see docs/STACK_NOTES.md)"
    assert mapping["models"]["default"]["api_key_env"] == "NVIDIA_API_KEY"


@pytest.mark.live
def test_spike_end_to_end() -> None:
    if not os.environ.get("NVIDIA_API_KEY"):
        pytest.skip("NVIDIA_API_KEY not set")
    env = {**os.environ, "VIRTUAL_ENV": sys.prefix}
    out = subprocess.run(  # noqa: S603 - fixed argv, our own script
        [sys.executable, str(SPIKE / "hello_agent.py")], capture_output=True, text=True, env=env, timeout=300
    )
    assert out.returncode == 0, out.stderr[-2000:]
    assert "get_telemetry" in out.stdout
