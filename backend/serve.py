"""Container entry point: the MCP tool server on 127.0.0.1 in a thread, then the API on 0.0.0.0.

One process keeps the Fargate task to a single container; the tool server is still a separate MCP
server reached over streamable HTTP, exactly as in local development.
"""

from __future__ import annotations

import os
import threading
import time

import uvicorn


def main() -> None:
    from packs.fieldops.tools import server

    # Tracing is set up once, by app.main on import ("fieldops-api"); tool spans share that provider.
    host, port = "127.0.0.1", int(os.environ.get("FIELDOPS_MCP_PORT", "8765"))
    os.environ.setdefault("FIELDOPS_MCP_URL", f"http://{host}:{port}/mcp")
    tools = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), host=host, port=port, log_level="warning"))
    threading.Thread(target=tools.run, daemon=True, name="mcp-tools").start()
    for _ in range(100):
        if tools.started:
            break
        time.sleep(0.1)
    else:
        raise SystemExit("MCP tool server did not start")
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",  # noqa: S104 - container port; the task accepts traffic only from the ALB
        port=int(os.environ.get("PORT", "8080")),
        proxy_headers=True,
        forwarded_allow_ips="*",
        timeout_keep_alive=75,
    )


if __name__ == "__main__":
    main()
