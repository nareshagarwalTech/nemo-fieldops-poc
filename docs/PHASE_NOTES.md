# Phase notes

One section per phase: what was built, what was confirmed, open issues, how to run.

## Bootstrap (2026-12-20)
- All prerequisites already on the Mac (arm64); no Homebrew installs needed.
- Spec copied to docs/MASTER_PROMPT.md; CLAUDE.md written from section 2.
- Private repo nareshagarwalTech/nemo-fieldops-poc created and pushed.

## Phase 0: foundations and stack spike (2026-12-20)
**Built:** backend uv project with exact pins (`backend/pyproject.toml`, `uv.lock`);
Makefile (`setup`, `spike`, `test`, `lint`, `fmt`, `hooks`); pre-commit (ruff, ruff
format, mypy, gitleaks, basic hygiene; eslint and prettier come with the frontend);
`backend/spike/` with a one-tool MCP server and a hello agent; pinned model IDs in
`backend/agent/models.py`; monorepo folders.

**Confirmed:** see docs/STACK_NOTES.md. Fabric + Deep Agents + Nemotron call the MCP
tool over streamable HTTP and Relay writes an ATIF trajectory.

**Changed from the spec:** Fabric 0.7.1, not 0.8.0 (Helix needs <0.8). MCP SDK 1.30.0,
not 2.x (adapter incompatibility). Chat model `nemotron-3.5-super-vl-120b-a12b` (spec
candidate not offered). `fabric.run` takes `request=` by keyword.

**Open issues:**
1. Hosted Nemotron embedding and reranking endpoints are DEGRADED or timing out, and all
   older rerankers are end of life. Phase 1 needs embeddings. Re-check first thing on
   day 2; if still down, choose a fallback with Naresh.
2. Jailbreak detection model endpoint not yet confirmed (Phase 4).
3. Trace-context propagation into the adapter host process is not proven (Phase 3).

**How to run:**
```
make setup
make spike        # needs NVIDIA_API_KEY in the shell
make test         # unit tests; add `-m live` via pytest for the live spike test
```
