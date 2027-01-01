import { useState } from "react";
import type { TraceRow } from "../lib/derive";
import type { LlmInput, LlmMessage, LlmOutput } from "../lib/describe";
import { cn } from "../lib/utils";
import { RailEvidenceList } from "./RailEvidence";
import type { RunFacts } from "../lib/step-tech";
import { TechDetails, TechToggle, useTechMode } from "./TechDetails";

const ROLE: Record<string, string> = {
  system: "System prompt",
  human: "User",
  ai: "Model",
  tool: "Tool result",
};

function Json({ value }: { value: unknown }) {
  return (
    <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words rounded bg-foreground p-2 text-xs text-background">
      {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
    </pre>
  );
}

function Message({ m }: { m: LlmMessage }) {
  const [full, setFull] = useState(!(m.role === "system" || (m.role === "tool" && m.content.length > 600)));
  const long = m.content.length > 600;
  return (
    <div className="rounded-md border bg-card p-2">
      <p className="mb-1 text-xs font-medium text-muted-foreground">
        {ROLE[m.role] ?? m.role}
        {m.tool && <span className="ml-1 font-mono normal-case">{m.tool}</span>}
      </p>
      {m.content && (
        <pre className={cn("whitespace-pre-wrap break-words text-xs", !full && "max-h-24 overflow-hidden")}>{m.content}</pre>
      )}
      {long && (
        <button className="mt-1 text-xs link" onClick={() => setFull(!full)}>
          {full ? "Show less" : "Show all"}
        </button>
      )}
      {m.tool_calls?.map((c, i) => (
        <p key={i} className="mt-1 font-mono text-xs">
          → {c.name}({JSON.stringify(c.args)})
        </p>
      ))}
    </div>
  );
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="mb-1 text-xs font-semibold text-muted-foreground">{label}</p>
      {children}
    </div>
  );
}

/** What went into a step and what came out, readable for model calls, tool calls and rail checks. */
export function StepDetail({ row, facts, isLastLlm = false }: { row: TraceRow; facts?: RunFacts; isLastLlm?: boolean }) {
  const [tech] = useTechMode();
  const body = <StepBody row={row} />;
  return (
    <div className="space-y-2">
      <div className="flex justify-end"><TechToggle /></div>
      {body}
      {tech && facts && <TechDetails row={row} facts={facts} isLastLlm={isLastLlm} />}
    </div>
  );
}

function StepBody({ row }: { row: TraceRow }) {
  if (row.kind === "llm") {
    const input = row.input as LlmInput | undefined;
    const output = row.output as LlmOutput | undefined;
    return (
      <div className="space-y-2 rounded bg-muted p-2" data-testid="step-detail">
        <Section label={input ? `Input: ${input.new_messages.length} new of ${input.message_count} messages sent` : "Input"}>
          {input ? (
            <div className="space-y-1">
              {input.new_messages.map((m, i) => <Message key={i} m={m} />)}
              {input.tools_offered && <p className="text-xs text-muted-foreground">Tools offered: {input.tools_offered.join(", ")}</p>}
            </div>
          ) : <p className="text-xs text-muted-foreground">Not recorded for this run (recorded before this view existed).</p>}
        </Section>
        <Section label="Output">
          {row.status === "running" ? <p className="text-xs text-muted-foreground">Waiting for the model…</p> : output ? (
            <Message m={{ role: "ai", content: output.text, tool_calls: output.tool_calls }} />
          ) : <p className="text-xs text-muted-foreground">Not recorded for this run.</p>}
        </Section>
      </div>
    );
  }
  if (row.kind === "rail" && row.status !== "skipped") {
    return (
      <div className="space-y-2 rounded bg-muted p-2" data-testid="step-detail">
        <Section label="How and why the rails decided">
          {row.evidence && row.evidence.length > 0 ? (
            <RailEvidenceList items={row.evidence} />
          ) : (
            <p className="text-xs text-muted-foreground">
              {row.detail ? `${row.detail} ` : ""}The judge's prompt and reply were not recorded for this run (it ran before this view existed). Run it again to see them.
            </p>
          )}
        </Section>
      </div>
    );
  }
  return (
    <div className="space-y-2 rounded bg-muted p-2" data-testid="step-detail">
      <Section label={row.kind === "tool" ? "Input (arguments)" : "Input"}>
        {row.input !== undefined ? <Json value={row.input} /> : <p className="text-xs text-muted-foreground">None.</p>}
      </Section>
      <Section label={row.kind === "tool" ? "Output (result)" : "Output"}>
        {row.status === "running" ? <p className="text-xs text-muted-foreground">Running…</p> : row.output !== undefined ? <Json value={row.output} /> : <p className="text-xs text-muted-foreground">None.</p>}
      </Section>
    </div>
  );
}
