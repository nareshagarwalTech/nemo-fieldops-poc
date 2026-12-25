"""Container entry point: each domain's MCP tool server on 127.0.0.1 in a thread, then the API on 0.0.0.0.

One process keeps the deployment to a single container; the tool servers are still separate MCP
servers reached over streamable HTTP, exactly as in local development.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

import uvicorn


def start(app: Any, name: str, port: int) -> None:
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True, name=name).start()
    for _ in range(100):
        if server.started:
            return
        time.sleep(0.1)
    raise SystemExit(f"{name} did not start")


def main() -> None:
    from packs.fieldops.tools import server as fieldops_tools
    from packs.supplychain.tools import server as desk_tools

    # Tracing is set up once, by app.main on import ("fieldops-api"); tool spans share that provider.
    for prefix, server, default in (("FIELDOPS", fieldops_tools, "8765"), ("DESK", desk_tools, "8767")):
        if os.environ.get(f"{prefix}_MCP_URL"):
            continue  # this deployment runs that tool server as its own service
        port = int(os.environ.get(f"{prefix}_MCP_PORT", default))
        os.environ[f"{prefix}_MCP_URL"] = f"http://127.0.0.1:{port}/mcp"
        start(server.streamable_http_app(), f"{prefix.lower()}-mcp-tools", port)
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",  # noqa: S104 - container port; the task accepts traffic only from the ALB
        port=int(os.environ.get("PORT", "8080")),
        proxy_headers=False,  # core.access reads X-Forwarded-For itself and trusts only our own proxies' entries
        timeout_keep_alive=75,
    )


if __name__ == "__main__":
    main()
