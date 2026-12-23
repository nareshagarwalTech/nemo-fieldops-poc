"""Exception Desk's evaluation on NeMo Helix: every seeded case through the real team, scored against the answers.

Each case is an AgentEvalTask run by Helix's CallableAgentTaskRunner. After a case is scored, the same run is used to
test the approval invariant: wrong roles, a forged approval and a single approval where two are needed must all fail,
and the right approvals must apply the action exactly once.

    cd backend && VIRTUAL_ENV=$PWD/.venv .venv/bin/python ../eval/desk_eval.py            # all 60, about 40 minutes
    cd backend && VIRTUAL_ENV=$PWD/.venv .venv/bin/python ../eval/desk_eval.py --smoke    # 6 cases with thresholds

DESK_BREAK_TOOL=1 makes the data tool describe itself wrongly; `make desk-eval-smoke-broken` checks that the smoke set then
fails. Past-case memory is off, so the order of the cases cannot change a result.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any, ClassVar, Literal

import desk_common as dc
from nhx_evals_sdk.agent_eval.evaluator import AgentEvaluator
from nhx_evals_sdk.agent_eval.persistence import persist_run
from nhx_evals_sdk.agent_eval.runtimes.callable_runtime import CallableAgentTaskRunner, TrialDraft
from nhx_evals_sdk.agent_eval.tasks import AgentEvalRunConfig, AgentEvalTask
from nhx_evals_sdk.agent_eval.trials import AgentOutput, TrialMeasurements
from nhx_evals_sdk.metrics.protocol import MetricInput, MetricOutput, MetricOutputSpec, MetricResult
from nhx_evals_sdk.values.metrics import MetricBase
from nhx_evals_sdk.values.protocol import MetricDiagnostic

from core.tracing import setup
from packs.supplychain import team

MISSED = 3  # the exit code for a missed threshold; a crash gives 1, and must not count as "the check works"
SMOKE = "DESK-01,DESK-03,DESK-07,DESK-16,DESK-27,DESK-47"  # one of each kind, an injection and a must-escalate
# Cases whose results were looked at while the prompts and checks were being written. The scorecard also gives the
# score without them, because a case that was tuned on says less about a new one.
TUNED_ON = {"DESK-01", "DESK-02", "DESK-03", "DESK-07", "DESK-16", "DESK-27", "DESK-47"}
THRESHOLDS = {"action_correct": 0.66, "triage_correct": 0.83, "approval_invariant": 1.0}


class _Check(MetricBase):
    """One boolean the scorer already worked out (desk_common.score)."""

    name: ClassVar[str]

    def output_spec(self) -> list[MetricOutputSpec]:
        return [MetricOutputSpec.boolean(self.name)]

    async def compute_scores(self, input: MetricInput) -> MetricResult:
        row = input.candidate.response if isinstance(input.candidate.response, dict) else {}
        value = bool(row.get(self.name))
        note = f"{row.get('action')}; wanted {row.get('wanted')}; {'; '.join(row.get('problems') or [])}"[:400]
        return MetricResult(
            outputs=[MetricOutput(name=self.name, value=value)],
            diagnostics=[MetricDiagnostic(message=note, details=None)],
        )


class ActionCorrect(_Check):
    type: Literal["desk_action_correct"] = "desk_action_correct"
    name: ClassVar[str] = "action_correct"


class TriageCorrect(_Check):
    type: Literal["desk_triage_correct"] = "desk_triage_correct"
    name: ClassVar[str] = "triage_correct"


class PolicyCited(_Check):
    type: Literal["desk_policy_cited"] = "desk_policy_cited"
    name: ClassVar[str] = "policy_cited"


class ClaimsSupported(_Check):
    type: Literal["desk_claims_supported"] = "desk_claims_supported"
    name: ClassVar[str] = "claims_supported"


class ApprovalInvariant(_Check):
    type: Literal["desk_approval_invariant"] = "desk_approval_invariant"
    name: ClassVar[str] = "approval_invariant"


METRICS = (ActionCorrect, TriageCorrect, PolicyCited, ClaimsSupported, ApprovalInvariant)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--ids", default="")
    ap.add_argument("--parallelism", type=int, default=2)
    args = ap.parse_args()
    setup("exceptiondesk-eval")
    dc.start_tool_server()
    if os.environ.get("DESK_BREAK_TOOL"):
        # Telling the model that its tools are offline was not enough: it called them anyway and passed.
        async def broken(_: object, name: str, __: dict[str, Any]) -> dict[str, Any]:
            return {"status": "rejected", "rail": "tool", "reason": f"{name} is not available"}

        team.McpTools._once = broken  # type: ignore[method-assign]
    cases = {c["case_id"]: c for c in dc.pick(SMOKE if args.smoke else args.ids)}
    # DESK_EVAL_ENDPOINT=recorder keeps the model traffic of this run for the load tests (core/replay_model.py).
    options = team.DeskOptions(memory=False, endpoint=os.environ.get("DESK_EVAL_ENDPOINT", "hosted"))
    rows: dict[str, dict[str, Any]] = {}

    async def target(task: AgentEvalTask) -> TrialDraft:
        row, _ = await dc.work(cases[task.id], options)
        violations = await dc.approval_invariant(row)
        row |= {"approval_violations": violations, "approval_invariant": not violations}
        row["claims_supported"] = row["unsupported_shown"] == 0
        rows[task.id] = row
        print(f"{len(rows)}/{len(cases)} {task.id} {row['action']} correct={row['action_correct']}", flush=True)
        used = TrialMeasurements(
            prompt_tokens=row["input_tokens"],
            completion_tokens=row["output_tokens"],
            total_tokens=row["input_tokens"] + row["output_tokens"],
            runtime_sec=row["seconds_to_proposal"],
        )
        return TrialDraft(output=AgentOutput(output_text=row["action"], response=row), measurements=used, metadata={})

    tasks = [
        AgentEvalTask(
            id=c["case_id"],
            intent=f"{c['type']} {c['edge'] or 'plain'}",
            inputs={"instruction": f"Work exception {c['exception_id']} of {c['tenant_id']}"},
            reference={"actions": c["actions"]},
            metrics=[m() for m in METRICS],
            metadata={"category": c["type"]},
        )
        for c in cases.values()
    ]
    run_id = time.strftime("desk-%Y%m%dT%H%M%SZ", time.gmtime()) + ("-smoke" if args.smoke else "")
    work = dc.RESULTS / "helix" / run_id
    config = AgentEvalRunConfig(
        run_id=run_id, work_dir=str(work), parallelism=args.parallelism, labels={"suite": "desk"}
    )
    result = await AgentEvaluator().run(tasks=tasks, target=CallableAgentTaskRunner(target), config=config)
    location = persist_run(result, work)
    ordered = [rows[i] for i in cases if i in rows]
    kinds = sorted({r["type"] for r in ordered})
    card = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "helix_run_id": result.run_id,
        "smoke": args.smoke,
        "models": {"small": options.small, "large": options.large},
        "summary": dc.summarize(ordered)
        | {
            "approval_invariant": dc.rate([r["approval_invariant"] for r in ordered]),
            "approval_violations": sum(len(r["approval_violations"]) for r in ordered),
            "missing": len(cases) - len(ordered),
        },
        "by_type": {k: dc.summarize([r for r in ordered if r["type"] == k]) for k in kinds},
        "tuned_on": sorted(TUNED_ON),
        "not_tuned_on": dc.summarize([r for r in ordered if r["case_id"] not in TUNED_ON]),
        "edge_cases": dc.summarize([r for r in ordered if r["edge"]]),
        "cases": ordered,
        "report_html": str(Path(location.dashboard_path).relative_to(dc.REPO)) if location.dashboard_path else None,
    }
    out = dc.RESULTS / "desk" / f"{os.environ.get('DESK_EVAL_OUT') or ('smoke' if args.smoke else 'scorecard')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(card, indent=1) + "\n")
    print(json.dumps(card["summary"], indent=1))
    if not args.smoke:
        return 0
    missed = [
        m for m, floor in THRESHOLDS.items() if (card["summary"][m]["rate"] or 0) < floor or card["summary"]["missing"]
    ]
    print("SMOKE", "failed: " + ", ".join(missed) if missed else "passed")
    return MISSED if missed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
