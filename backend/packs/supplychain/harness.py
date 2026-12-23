"""One agent on NeMo Fabric's Deep Agents harness works the whole case: variant 3 of the orchestration bake-off.

The harness owns the loop. The agent gets every reading tool and one long instruction, and decides its own steps. The
proposal it returns goes through the same code checks as the graph's, once more after a correction, and code makes the
draft from the checked numbers. From the draft on, everything is shared with the other two variants.

There is no planner, no specialists in parallel and no model for the small step: those are the pattern, not an
oversight. Fabric 0.7.1 has adapters for Deep Agents, Pi and Helix's analyst, and none that runs a LangGraph graph.
"""

from __future__ import annotations

import os
import sys
from typing import Any

from nemo_fabric import (
    Fabric,
    FabricConfig,
    HarnessConfig,
    InstructionConfig,
    InstructionsConfig,
    MetadataConfig,
    ModelConfig,
    RunRequest,
    RuntimeConfig,
    ToolsConfig,
)
from opentelemetry import trace

from core.chat import find_json
from core.fabric_events import final_text, map_record
from core.paths import ARTIFACTS
from packs.supplychain import checks, prompts
from packs.supplychain.graph import Desk, _Step, action_arguments

STAMPED = ("type", "run_id", "trace_id", "ts")  # make_event adds these
TOOLS = ("query_data", "split_stock", "search_documents", "compare_rescue_options")
INSTRUCTIONS = (
    prompts.REVIEWER.replace(
        "You are the reviewer. From the team's findings, decide what the desk should propose.",
        "You work one exception alone, from the facts to a proposal. First gather the evidence with your tools: the "
        "facts of the case, the playbook for its kind, and the customer's contract clause.\n"
        + "\n".join(prompts.HINTS.values())
        + "\nUse at most 25 tool calls. Then decide what the desk should propose.",
    )
    .replace("copied exactly from the findings", "copied exactly from the evidence_id or chunk_id of a tool result")
    .replace("When a result worked out by code is given", "When split_stock or compare_rescue_options worked it out")
)


def config(model: str, base_url: str, key_env: str, url: str, headers: dict[str, str]) -> FabricConfig:
    relay = ARTIFACTS / "relay"
    out = FabricConfig(
        metadata=MetadataConfig(name="exceptiondesk-solo"),
        harness=HarnessConfig(adapter_id="nvidia.fabric.langchain.deepagents"),
        models={"default": ModelConfig(provider="nvidia", model=model, base_url=base_url, api_key_env=key_env)},
        instructions=InstructionsConfig(system=InstructionConfig(content=INSTRUCTIONS, mode="replace")),
        runtime=RuntimeConfig(artifacts=str(ARTIFACTS / "runs"), max_turns=30),
        tools=ToolsConfig(enabled=list(TOOLS)),
    )
    # Fabric refuses a blank header value.
    sent = {k: v for k, v in headers.items() if v.strip()}
    out.add_mcp_server("desk", transport="streamable-http", url=url, custom_headers=sent, exposure="harness_native")
    seen = {"enabled": True, "agent_name": "exceptiondesk-solo", "output_directory": str(relay)}
    out.enable_relay(
        project="exceptiondesk", output_dir=relay, observability={"atif": seen, "enable_full_payloads": True}
    )
    return out


class Solo:
    """One Fabric runtime for one case."""

    def __init__(self, desk: Desk, configure: Any) -> None:
        self.desk, self.configure = desk, configure
        self.runtime: Any = None

    async def propose(self, state: dict[str, Any]) -> None:
        d = self.desk
        out = await d.node("solo", self._work)(state)  # type: ignore[arg-type]
        state |= out
        if state["proposal"]["action"] in checks.NO_DRAFT:
            state |= await d.node("close", d.close)(state)  # type: ignore[arg-type]
        else:
            state |= await d.node("draft", self._draft)(state)  # type: ignore[arg-type]

    async def _work(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        os.environ.setdefault("VIRTUAL_ENV", sys.prefix)  # the adapter host starts from the project's venv
        self.runtime = await Fabric().start_runtime(self.configure(state), base_dir=ARTIFACTS, streaming=True)
        x, said = state["exception"], self.desk._case(state)
        proposal: dict[str, Any] = {}
        problems: list[str] = []
        for turn in (1, 2):
            text = await self._ask(state["run_id"], said, step)
            proposal = find_json(text) or {}
            allowed = (*checks.DRAFTS[x["kind"]], *checks.NO_DRAFT)
            if proposal.get("action") not in allowed:
                problems = [f"Reply with only the JSON object. Its action must be one of {', '.join(allowed)}."]
            else:
                shown = self.desk.s.shown(state["run_id"])
                claims = [
                    {"text": str(c.get("text")), "evidence_ids": [str(e) for e in c.get("evidence_ids") or []]}
                    for c in proposal.get("claims") or []
                ]
                kept, dropped = checks.split_claims(claims, shown)
                proposal |= {"claims": kept, "dropped_claims": dropped, "numbers": dict(proposal.get("numbers") or {})}
                problems = checks.review(x, proposal, shown, self.desk.s.ask(state))
            if not problems:
                break
            if turn == 1:
                said = "Your proposal failed these checks. Look again, then reply with the corrected JSON:\n- "
                said += "\n- ".join(problems)
        else:
            proposal = proposal | {"action": "escalate", "numbers": {}, "forced": True}
        keep = {k: proposal.get(k) or "" for k in ("action", "summary", "root_cause")}
        rest = {k: proposal.get(k) or [] for k in ("claims", "dropped_claims")}
        done = keep | rest | {"numbers": proposal["numbers"], "forced": bool(proposal.get("forced"))}
        return {"proposal": done, "problems": problems, "round": turn}

    async def _ask(self, run_id: str, text: str, step: _Step) -> str:
        assert self.runtime is not None
        stream = self.runtime.invoke_stream(request=RunRequest(input=text, context={"run_id": run_id}))
        steps: dict[str, dict[str, Any]] = {}
        parent = trace.set_span_in_context(trace.get_current_span())
        seen = [0]
        async for rec in stream:
            for ev in map_record(rec, run_id, steps, [], [], parent, seen):
                if ev["type"] == "step_finished" and ev["kind"] == "llm" and (used := ev.get("tokens")):
                    step.usage["tokens"] += used["total_tokens"]
                    step.usage["input_tokens"] += used["input_tokens"]
                    step.usage["output_tokens"] += used["output_tokens"]
                    step.usage["model_calls"] += 1
                if ev["type"] != "token":
                    step.emit(ev["type"], **{k: v for k, v in ev.items() if k not in STAMPED})
        return final_text((await stream.result()).to_mapping())

    async def _draft(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        p = state["proposal"]
        async with self.desk.s.tools(state, "drafter") as tools:
            out = await step.tool(
                tools, p["action"], action_arguments(state["exception"], p) | {"reason": p["summary"]}
            )
        if out.get("status") != "awaiting_approval":
            raise RuntimeError(f"the draft was refused: {out.get('reason')}")
        return {"draft": out}

    async def stop(self) -> None:
        if self.runtime is not None:
            await self.runtime.stop()


__all__ = ["Solo", "config"]
