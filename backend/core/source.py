"""Short pieces of this app's own code, for the Under the hood screen.

A visitor names an excerpt, never a file: the list below is all that can be read. Each piece is found by its first line
and the line that follows it, so it is always the code that is running and never a copy that has gone stale.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.paths import REPO

MOST_LINES = 45


@dataclass(frozen=True)
class Excerpt:
    file: str  # from the repository root
    start: str  # the first line begins with this, spaces included
    end: str  # the first later line that begins with this is where it stops
    shows: str


EXCERPTS = {
    "stream": Excerpt(
        "backend/core/serving.py",
        "            try:",
        "            finally:",
        "Each event is stored first and sent second, so a browser that leaves loses nothing.",
    ),
    "heartbeat": Excerpt(
        "backend/core/runner.py",
        "        while True:",
        "    finally:",
        "One wait does two jobs: it sends a heartbeat while the agent is quiet, and stops a run that takes too long.",
    ),
    "client_ip": Excerpt(
        "backend/core/access.py",
        "def client_ip",
        "class Window",
        "Only the entries our own proxies added are trusted, so a forged header does not reset a limit.",
    ),
    "session": Excerpt(
        "backend/core/access.py",
        "def issue",
        "def client_ip",
        "Signing and checking a session. The comparison takes the same time for a near miss and a wild guess.",
    ),
    "graph": Excerpt(
        "backend/packs/supplychain/graph.py",
        "    def build(self)",
        "class _Step",
        "The whole team is a graph: which agent runs next is code, and what it says is the model's.",
    ),
    "gateway": Excerpt(
        "backend/core/gateway.py",
        "    def call(",
        "    def _enter",
        "Every tool call goes through here: who, may they, how much. The audit row is written whatever happens.",
    ),
    "policy": Excerpt(
        "backend/packs/supplychain/gateway_policy.yaml",
        "version:",
        "per_tenant:",
        "Which agent may call which tool, as data with a version. No role can approve, because no such tool exists.",
    ),
    "rate": Excerpt(
        "backend/core/chat.py",
        "class RequestRate",
        "_rates:",
        "A sliding minute, shared by all runs in the process, because the model endpoint counts per key.",
    ),
    "retry": Excerpt(
        "backend/core/chat.py",
        "        for attempt in range",
        "    async def aclose",
        "Only errors that can pass are tried again, with growing pauses and some chance in them.",
    ),
    "search": Excerpt(
        "backend/packs/fieldops/retrieval.py",
        "            if method != \"keyword\":",
        "            top = ordered",
        "Three steps down: vector with reranking, vector alone, keyword. The answer says which one it was.",
    ),
    "rails": Excerpt(
        "backend/packs/fieldops/guardrails/config.yml",
        "  input:",
        "tracing:",
        "Which rail runs at which point. Input rails run side by side, so the slowest one sets the wait.",
    ),
    "decide": Excerpt(
        "backend/core/store.py",
        "        with span(\"db.query\", statement=\"UPDATE\", table=\"approvals\"",
        "class SqliteStore",
        "Two people press Approve at once: the database lets one of them win.",
    ),
    "approved": Excerpt(
        "backend/packs/supplychain/approvals.py",
        "def approved_action",
        "class ErpLink",
        "The request to the ERP is built from the stored approval alone, and its rules are checked once more.",
    ),
    "stores": Excerpt(
        "backend/core/store.py",
        "class PostgresStore",
        "_postgres",
        "The same SQL on SQLite and Postgres. A lock keeps replicas that start together from racing on the tables.",
    ),
    "progress": Excerpt(
        "backend/core/bus.py",
        "    def took",
        "class MemoryBus",
        "Cases finish out of order, and a commit means \"all before this\". So only the unbroken part is committed.",
    ),
    "fair": Excerpt(
        "backend/packs/supplychain/worker.py",
        "    def _next",
        "    def _again",
        "The next case comes from the customer with the fewest running, not from the longest queue.",
    ),
    "redact": Excerpt(
        "backend/core/tracing.py",
        "SECRET_PATTERNS",
        "PAYLOAD_KEYS",
        "What is cut from every log line and span before it leaves the process.",
    ),
    "scaling": Excerpt(
        "deploy/k8s/workers.yaml",
        "kind: ScaledObject",
        "---",
        "Workers follow the queue, not the processor: a worker that waits for a model looks idle.",
    ),
    "service": Excerpt(
        "infra/main.tf",
        "resource \"aws_ecs_service\"",
        "# ----",
        "One task at a time, on purpose: its database is a file inside the task.",
    ),
}  # fmt: skip


def read(name: str) -> dict[str, Any]:
    """One excerpt with its place in the file. KeyError for an unknown name, LookupError if the code has moved."""
    x = EXCERPTS[name]
    path = REPO / x.file
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    first = next((i for i, line in enumerate(lines) if line.startswith(x.start)), None)
    if first is None:
        raise LookupError(f"{name} is not in {x.file}")
    after = next((i for i in range(first + 1, len(lines)) if lines[i].startswith(x.end)), len(lines))
    code = lines[first:after]
    while code and (not code[-1].strip() or code[-1].startswith("@")):  # a blank line, or the next thing's decorator
        code.pop()
    indent = min(len(line) - len(line.lstrip()) for line in code if line.strip())
    return {
        "name": name,
        "file": x.file,
        "line": first + 1,
        "shows": x.shows,
        "code": "\n".join(line[indent:] for line in code),
    }
