"""Phase 0 spike: plan, doctor and one run through NeMo Fabric's Deep Agents adapter."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from nemo_fabric import (
    Fabric,
    FabricConfig,
    HarnessConfig,
    MetadataConfig,
    ModelConfig,
    RunRequest,
    RuntimeConfig,
)

MODEL = os.environ.get("FIELDOPS_CHAT_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
ROOT = Path(__file__).resolve().parent


def build_config() -> FabricConfig:
    config = FabricConfig(
        metadata=MetadataConfig(name="fieldops-spike"),
        harness=HarnessConfig(adapter_id="nvidia.fabric.langchain.deepagents"),
        models={
            "default": ModelConfig(
                provider="nvidia",
                model=MODEL,
                base_url="https://integrate.api.nvidia.com/v1",
                api_key_env="NVIDIA_API_KEY",
            )
        },
        runtime=RuntimeConfig(artifacts=str(ROOT / "artifacts" / "runs"), max_turns=25),
    )
    config.add_mcp_server(
        "fieldops", transport="streamable-http", url="http://127.0.0.1:8765/mcp", exposure="harness_native"
    )
    relay_dir = ROOT / "artifacts" / "relay"
    if os.environ.get("SPIKE_NO_RELAY"):
        return config
    config.enable_relay(
        project="fieldops-spike",
        output_dir=str(relay_dir),
        observability={
            "atif": {"enabled": True, "agent_name": "fieldops-spike", "output_directory": str(relay_dir)},
            "enable_full_payloads": True,
        },
    )
    return config


def start_stub_server() -> subprocess.Popen[bytes]:
    proc = subprocess.Popen(  # noqa: S603 - fixed argv, our own script
        [sys.executable, str(ROOT / "stub_mcp_server.py")], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL
    )
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", 8765)) == 0:
                return proc
        time.sleep(0.2)
    proc.kill()
    raise RuntimeError("stub MCP server did not start on 127.0.0.1:8765")


async def main() -> int:
    if not os.environ.get("NVIDIA_API_KEY"):
        print("NVIDIA_API_KEY is not set", file=sys.stderr)
        return 2
    # Fabric starts the adapter host from VIRTUAL_ENV (or ADAPTER_PYTHON); see docs/STACK_NOTES.md.
    os.environ.setdefault("VIRTUAL_ENV", sys.prefix)
    server = start_stub_server()
    try:
        return await run_once()
    finally:
        server.terminate()


async def run_once() -> int:
    fabric = Fabric()
    config = build_config()
    plan = fabric.plan(config, base_dir=ROOT)
    print("PLAN:", type(plan).__name__)
    report = await fabric.doctor(config, base_dir=ROOT)
    checks = report.to_mapping().get("checks", [])
    print("DOCTOR:", ", ".join(f"{c.get('name')}={c.get('status')}" for c in checks))
    result = await fabric.run(
        config,
        base_dir=ROOT,
        request=RunRequest(
            input=(
                "What is the current vibration on compressor C-104, and is it above its alarm threshold? "
                "Use your tools."
            )
        ),
    )
    data = result.to_mapping()
    (ROOT / "artifacts").mkdir(exist_ok=True)
    (ROOT / "artifacts" / "last_result.json").write_text(json.dumps(data, indent=2, default=str))
    print("STATUS:", data.get("status"), "| usage:", data.get("usage"))
    output = data.get("output") or {}
    messages = output.get("messages", [])
    tools_used = [tc["name"] for m in messages for tc in (m.get("tool_calls") or [])]
    final = next((m.get("content") for m in reversed(messages) if m.get("role") == "ai" and m.get("content")), "")
    print("TOOLS CALLED:", tools_used)
    print("ANSWER:", final)
    if not tools_used:
        print("spike failed: the agent did not call a tool", file=sys.stderr)
        return 1
    return 0 if data.get("status") in ("succeeded", "completed", "success") else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
