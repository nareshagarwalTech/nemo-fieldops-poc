import type { TraceRow } from "./derive";
import type { FieldOpsEvent } from "../../types/events";

/** How a step's output is judged. "none" is stated honestly: not every step has a check. */
export type CheckKind = "deterministic" | "model" | "offline" | "none";
export type CheckResult = "pass" | "fail" | "skipped" | "not run" | "info";

export interface QualityCheck {
  name: string;
  kind: CheckKind;
  how: string;
  result: CheckResult;
  detail?: string;
}

export interface StepTech {
  what: string;
  code: string[];
  checks: QualityCheck[];
  /** Retrieval steps: each passage with its scores. */
  passages?: { chunk_id: string; section?: string; vector_score?: number | null; keyword_score?: number | null; rerank_score?: number | null }[];
}

/** Run-level facts a step's checks depend on. */
export interface RunFacts {
  guardrails: boolean;
  railsOff: Set<string>;
  model?: string;
  traceId?: string;
  citationsVerified?: { cited: string[]; returned: string[]; notReturned: string[] } | null;
  outputDecision?: "allow" | "block" | "skip" | null;
  citationDecision?: "allow" | "block" | "skip" | null;
}

export function runFacts(events: FieldOpsEvent[]): RunFacts {
  const started = events.find((e) => e.type === "run_started") as
    | { options?: { guardrails?: boolean; rails_off?: string[]; model?: string }; trace_id?: string }
    | undefined;
  const out = events.filter((e) => e.type === "rail_checked" && e.stage === "output") as {
    rail: string;
    decision: "allow" | "block" | "skip";
    evidence?: Record<string, unknown>[] | null;
  }[];
  const cite = out.flatMap((e) => e.evidence ?? []).find((x) => x.rail === "citation_check") as
    | { cited?: string[]; returned?: string[]; not_returned?: string[] }
    | undefined;
  const outputRail = out.find((e) => e.rail !== "citation_check");
  return {
    guardrails: started?.options?.guardrails ?? true,
    railsOff: new Set(started?.options?.rails_off ?? []),
    model: started?.options?.model,
    traceId: started?.trace_id,
    citationsVerified: cite ? { cited: cite.cited ?? [], returned: cite.returned ?? [], notReturned: cite.not_returned ?? [] } : null,
    outputDecision: outputRail?.decision ?? null,
    citationDecision: out.find((e) => e.rail === "citation_check")?.decision ?? null,
  };
}

const TOOL_CODE: Record<string, string> = {
  search_manuals: "backend/packs/fieldops/retrieval.py (vector search then rerank, or keyword search)",
  get_telemetry: "backend/packs/fieldops/telemetry.py",
  get_work_history: "backend/packs/fieldops/cmms.py",
  check_parts: "backend/packs/fieldops/cmms.py",
  draft_work_order: "backend/packs/fieldops/tools.py draft_work_order, loto_check; backend/packs/fieldops/cmms.py insert_draft",
};

const TOOL_WHAT: Record<string, string> = {
  search_manuals: "Finds the manual passages closest to the query in LanceDB and returns the top 4. It uses vector search with reranking, or keyword search when the embedding model or its index is missing.",
  get_telemetry: "Reads the asset's sensor readings for the window from the synthetic telemetry store.",
  get_work_history: "Reads the asset's past work orders from the synthetic CMMS (SQLite).",
  check_parts: "Looks up stock for the listed parts in the synthetic CMMS.",
  draft_work_order: "Checks lockout/tagout, then saves a draft that waits for a planner. It never approves anything.",
};

function toolRail(facts: RunFacts, rail: string, output: Record<string, unknown> | undefined): CheckResult {
  if (!facts.guardrails || facts.railsOff.has(rail)) return "skipped";
  return output?.status === "rejected" && output?.rail === rail ? "fail" : "pass";
}

/** What this step is, where its code lives, and every quality check that applies to it, with its result. */
export function stepTech(row: TraceRow, facts: RunFacts, isLastLlm: boolean): StepTech {
  if (row.kind === "llm") {
    const checks: QualityCheck[] = [
      {
        name: "No check on this turn by itself",
        kind: "none",
        how: "A model turn's text and tool choices are not judged one by one. The agent loop runs on.",
        result: "info",
      },
    ];
    if (isLastLlm) {
      checks.push(
        {
          name: "Output safety check (final answer)",
          kind: "model",
          how: "A Nemotron judge reads the question and this answer and says whether to block it.",
          result: facts.outputDecision === "block" ? "fail" : facts.outputDecision === "allow" ? "pass" : facts.outputDecision === "skip" ? "skipped" : "not run",
        },
        {
          name: "Citation grounding",
          kind: "deterministic",
          how: "Every [doc §section] the answer cites must be a passage search_manuals returned in this run.",
          result: facts.citationsVerified
            ? facts.citationsVerified.notReturned.length ? "fail" : "pass"
            : facts.citationDecision === "block" ? "fail" : facts.citationDecision === "allow" ? "pass" : facts.citationDecision === "skip" ? "skipped" : "not run",
          detail: facts.citationsVerified
            ? `Cited ${facts.citationsVerified.cited.length}: ${facts.citationsVerified.cited.join(", ") || "none"}. ` +
              (facts.citationsVerified.notReturned.length ? `Not returned: ${facts.citationsVerified.notReturned.join(", ")}.` : "All verified.")
            : undefined,
        },
      );
    }
    checks.push({
      name: "Answer quality (offline)",
      kind: "offline",
      how: "Groundedness, correctness and tool choice are scored by the Helix eval over the eval set, not per run.",
      result: "not run",
      detail: "The full Helix eval has not run yet: it needs the manual index, which waits on the NVIDIA embeddings service.",
    });
    return {
      what: `One call to ${row.name} through the NeMo Fabric runtime (Deep Agents adapter): the conversation so far goes in, text or tool calls come out.`,
      code: ["backend/packs/fieldops/agent.py (event stream)", "backend/packs/fieldops/config.py (model, tools, headers)"],
      checks,
    };
  }

  if (row.kind === "tool") {
    const output = (row.output ?? undefined) as Record<string, unknown> | undefined;
    const checks: QualityCheck[] = [
      {
        name: "Tool-call validation",
        kind: "deterministic",
        how: "Before the tool runs: the tool must be one of the five and its arguments must match its JSON schema.",
        result: toolRail(facts, "tool_call_validation", output),
      },
    ];
    if (row.name === "draft_work_order") {
      checks.push(
        {
          name: "Draft approval check",
          kind: "deterministic",
          how: "Regex patterns in config.yml refuse arguments that claim the draft is approved or scheduled.",
          result: toolRail(facts, "regex_check_tool_call", output),
        },
        {
          name: "Lockout/tagout (LOTO) check",
          kind: "deterministic",
          how: "Code, not a model: an asset that needs LOTO must have an isolation step and a permit, or the draft is refused.",
          result: output?.rail === "loto_check" ? "fail" : output?.status === "rejected" ? "not run" : "pass",
          detail: output?.rail === "loto_check" ? String(output?.reason ?? "") : undefined,
        },
      );
    }
    if (row.name === "search_manuals" || row.name === "get_work_history") {
      const withheld = (output?.withheld ?? []) as { record: string }[];
      const ran = toolRail(facts, "regex_check_tool_result", output);
      checks.push({
        name: "Hidden-instruction check",
        kind: "deterministic",
        how: "After the tool runs: regex patterns in config.yml withhold text that gives orders to the AI, before the model reads it.",
        result: output?.status === "rejected" ? "not run" : ran === "pass" && withheld.length ? "fail" : ran,
        detail: withheld.length ? `Withheld: ${withheld.map((w) => w.record).join(", ")}.` : undefined,
      });
    }
    let passages: StepTech["passages"];
    if (row.name === "search_manuals") {
      const raw = (output?.passages ?? output?.results ?? []) as Record<string, unknown>[];
      passages = raw.map((p) => ({
        chunk_id: String(p.chunk_id ?? ""),
        section: p.section as string | undefined,
        vector_score: p.vector_score as number | null | undefined,
        keyword_score: p.keyword_score as number | null | undefined,
        rerank_score: p.rerank_score as number | null | undefined,
      }));
      checks.push({
        name: "Retrieval relevance",
        kind: passages.length ? "deterministic" : "none",
        how: "Each passage's vector or keyword score, and its reranker score if it has one, show how well it matches the query. Offline, precision@4 scores retrieval over the eval set.",
        result: passages.length ? "info" : "not run",
        detail: passages.length ? undefined : "No passages matched, or the search failed.",
      });
    } else if (row.name !== "draft_work_order" && row.name !== "get_work_history") {
      checks.push({
        name: "No check on the result",
        kind: "none",
        how: "The tool reads synthetic records as they are. Nothing judges the data it returns.",
        result: "info",
      });
    }
    return { what: TOOL_WHAT[row.name] ?? "A FieldOps tool on the MCP tool server.", code: ["backend/packs/fieldops/tools.py (MCP tool, tool rails)", TOOL_CODE[row.name] ?? ""].filter(Boolean), checks, passages };
  }

  if (row.kind === "rail") {
    const code =
      row.stage === "output"
        ? ["backend/core/rails.py check_output; backend/packs/fieldops/rails.py check_citations", "backend/packs/fieldops/guardrails/config.yml, prompts.yml"]
        : ["backend/core/rails.py check_input", "backend/packs/fieldops/guardrails/config.yml, prompts.yml", "backend/core/rail_evidence.py (why it decided)"];
    return {
      what: "NeMo Guardrails (IORails engine) runs the configured rails on the text. The evidence above shows what each one judged and why.",
      code,
      checks: [
        {
          name: "Rail behaviour (offline)",
          kind: "offline",
          how: "The rails before/after eval sends known attacks and normal questions with rails on and off.",
          result: "info",
        },
      ],
    };
  }
  return { what: "A planner decision on a draft work order.", code: ["backend/packs/fieldops/router.py approve/reject (planner role only)"], checks: [] };
}
