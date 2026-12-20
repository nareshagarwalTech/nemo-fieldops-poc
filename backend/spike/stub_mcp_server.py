"""Phase 0 spike: a one-tool MCP server over streamable HTTP (synthetic data)."""

from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP

server = FastMCP(name="fieldops-spike", host="127.0.0.1", port=int(os.environ.get("SPIKE_MCP_PORT", "8765")))


@server.tool(description="Return the latest synthetic vibration reading (mm/s RMS) for an asset ID such as C-104.")
def get_telemetry(asset_id: str) -> dict:
    readings = {"C-104": 7.9, "P-207": 2.1}
    return {"asset_id": asset_id, "vibration_mm_s": readings.get(asset_id), "alarm_threshold_mm_s": 7.1}


if __name__ == "__main__":
    server.run("streamable-http")
