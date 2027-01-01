import { Loader2, RotateCcw } from "lucide-react";
import { useState } from "react";
import { postJson } from "../lib/api";
import { RAIL_TITLE } from "../lib/describe";
import { useRun } from "../lib/run-context";
import { cn } from "../lib/utils";
import { HelpTip } from "./HelpTip";
import { Chip } from "./ui";

/** One rail's evidence, as the backend records it (backend/core/rail_evidence.py). Every text is redacted. */
export interface RailEvidenceItem {
  rail: string;
  flow?: string;
  rule?: string | null;
  decided?: "allow" | "block" | "stopped" | string;
  judged_text?: string;
  judged_answer?: string;
  judge_model?: string;
  prompt?: { role: string; content: string }[];
  reply?: string | null;
  verdict?: string | null;
  temperature?: number;
  max_tokens?: number;
  match?: { pattern: string; pattern_index: number; start: number; end: number; match: string } | null;
  violations?: string[];
  cited?: string[];
  returned?: string[];
  not_returned?: string[];
}

interface Try extends RailEvidenceItem {
  try: number;
  decision: "allow" | "block";
  duration_ms: number;
}

const RECHECKABLE = new Set(["regex_check_input", "self_check_input", "topic_safety_check_input", "self_check_output"]);

const DECIDED: Record<string, { label: string; tone: "green" | "red" | "slate" }> = {
  allow: { label: "Allowed", tone: "green" },
  block: { label: "Blocked", tone: "red" },
  stopped: { label: "Stopped early", tone: "slate" },
};

function Pre({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <pre className={cn("max-h-60 overflow-auto whitespace-pre-wrap break-words rounded-md border bg-card p-2 text-xs", className)}>
      {children}
    </pre>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="mb-0.5 text-xs font-medium text-muted-foreground">{label}</p>
      {children}
    </div>
  );
}

/** The judged text with the matched span marked (pattern rails). */
function Marked({ text, start, end }: { text: string; start: number; end: number }) {
  return (
    <Pre>
      {text.slice(0, start)}
      <mark className="rounded bg-destructive-soft px-0.5">{text.slice(start, end)}</mark>
      {text.slice(end)}
    </Pre>
  );
}

function Prompt({ messages }: { messages: { role: string; content: string }[] }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button className="text-xs link" onClick={() => setOpen(!open)}>
        {open ? "Hide the prompt" : `Show the full prompt sent to the judge (${messages.length} message${messages.length === 1 ? "" : "s"})`}
      </button>
      {open && (
        <div className="mt-1 space-y-1" data-testid="judge-prompt">
          {messages.map((m, i) => (
            <div key={i}>
              <p className="text-xs font-semibold text-muted-foreground">{m.role === "system" ? "System prompt (policy)" : m.role === "user" ? "Message sent" : m.role}</p>
              <Pre>{m.content}</Pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Recheck({ item }: { item: RailEvidenceItem }) {
  const { switches } = useRun();
  const [busy, setBusy] = useState(false);
  const [tries, setTries] = useState<Try[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const text = item.judged_text;
  if (!RECHECKABLE.has(item.rail) || !text) return null;
  const deterministic = item.rail.startsWith("regex");
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await postJson<{ tries: Try[] }>(
        "/api/guardrails/recheck",
        { rail: item.rail, text, answer: item.judged_answer, times: 5 },
        switches.role,
      );
      setTries(r.tries);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const blocks = tries?.filter((t) => t.decision === "block").length ?? 0;
  return (
    <div className="rounded-md border border-dashed border-border p-2">
      <HelpTip id="rail.recheck">
        <button
          className="inline-flex items-center gap-1 rounded bg-foreground px-2 py-1 text-xs font-medium text-background disabled:opacity-60"
          onClick={run}
          disabled={busy}
          data-testid="recheck"
        >
          {busy ? <Loader2 className="size-3 animate-spin" /> : <RotateCcw className="size-3" />}
          {busy ? "Re-checking…" : deterministic ? "Re-check this text" : "Re-check 5 times"}
        </button>
      </HelpTip>
      <span className="ml-2 text-xs text-muted-foreground">
        {deterministic ? "Runs the same patterns again." : "Asks the same judge the same question again, with every other rail off."}
      </span>
      {error && <p className="mt-1 text-xs text-destructive">{error}</p>}
      {tries && (
        <div className="mt-2" data-testid="recheck-result">
          <p className="text-xs font-medium">
            {deterministic
              ? `Same result: ${tries[0]?.decision === "block" ? "blocked" : "allowed"}. Pattern rails always give the same answer.`
              : blocks === 0 || blocks === tries.length
                ? `${tries.length} of ${tries.length} tries ${blocks ? "blocked" : "allowed"}: the judge answered the same way every time.`
                : `${blocks} of ${tries.length} tries blocked: the judge does not answer this text the same way every time.`}
          </p>
          <ol className="mt-1 space-y-0.5 text-xs">
            {tries.map((t) => (
              <li key={t.try} className="flex gap-2">
                <span className="w-10 text-muted-foreground">Try {t.try}</span>
                <span className={t.decision === "block" ? "font-semibold text-destructive" : "text-success"}>
                  {t.decision === "block" ? "Blocked" : "Allowed"}
                </span>
                {t.reply != null && <span className="font-mono text-muted-foreground">reply "{t.reply}"</span>}
                <span className="text-muted-foreground">{t.duration_ms} ms</span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}

/** How and why one rail decided: the text it judged, the judge's prompt and raw reply, and the rule applied. */
export function RailEvidenceCard({ item }: { item: RailEvidenceItem }) {
  const d = DECIDED[item.decided ?? ""] ?? { label: item.decided ?? "Ran", tone: "slate" as const };
  return (
    <div className="space-y-2 rounded-md border bg-muted p-2" data-testid="rail-evidence">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-semibold capitalize">{RAIL_TITLE[item.rail] ?? item.rail}</p>
        <HelpTip id="rail.decided">
          <Chip tone={d.tone}>{d.label}</Chip>
        </HelpTip>
      </div>
      {item.decided === "stopped" && (
        <p className="text-xs text-muted-foreground">These rails run in parallel. Another rail blocked first, so this judge's answer was not needed and its call was cancelled.</p>
      )}
      {item.judged_text !== undefined && (
        <Field label={item.rail === "regex_check_tool_call" ? "Tool-call arguments checked" : "Text judged"}>
          {item.match ? <Marked text={item.judged_text} start={item.match.start} end={item.match.end} /> : <Pre>{item.judged_text}</Pre>}
        </Field>
      )}
      {item.judged_answer && <Field label="Answer judged"><Pre>{item.judged_answer}</Pre></Field>}
      {item.match && (
        <Field label="Pattern that matched">
          <p className="text-xs">
            Pattern {item.match.pattern_index + 1} in config.yml matched characters {item.match.start}–{item.match.end} (shown masked: <span className="font-mono">{item.match.match}</span>):
          </p>
          <Pre className="font-mono">{item.match.pattern}</Pre>
        </Field>
      )}
      {item.rail.startsWith("regex") && item.match === null && <p className="text-xs text-muted-foreground">No pattern matched.</p>}
      {item.judge_model && (
        <div className="grid grid-cols-2 gap-2">
          <Field label="Judge model"><p className="font-mono text-xs">{item.judge_model}</p></Field>
          <Field label="Judge's raw reply">
            <p className="font-mono text-sm font-semibold" data-testid="judge-reply">{item.reply == null ? "(none: call cancelled)" : `"${item.reply}"`}</p>
          </Field>
        </div>
      )}
      {item.prompt && item.prompt.length > 0 && <Prompt messages={item.prompt} />}
      {item.violations && item.violations.length > 0 && (
        <Field label="What was wrong with the call"><ul className="list-disc pl-4 text-xs">{item.violations.map((v, i) => <li key={i}>{v}</li>)}</ul></Field>
      )}
      {item.cited && (
        <Field label="Citations">
          <p className="text-xs">Cited: {item.cited.join(", ") || "none"}. Returned by search: {item.returned?.join(", ") || "none"}.</p>
          {item.not_returned && item.not_returned.length > 0 && <p className="text-xs text-destructive">Not returned in this run: {item.not_returned.join(", ")}</p>}
        </Field>
      )}
      {item.rule && (
        <Field label="Rule applied">
          <p className="text-xs">{item.rule}</p>
          {item.verdict && item.reply != null && (
            <p className="mt-0.5 text-xs text-muted-foreground">
              The reply "{item.reply}" therefore means <b>{item.verdict === "block" ? "block" : "allow"}</b>.
            </p>
          )}
        </Field>
      )}
      <Recheck item={item} />
    </div>
  );
}

/** Evidence for every rail that ran in one check, the deciding rail first. */
export function RailEvidenceList({ items }: { items: RailEvidenceItem[] }) {
  const order = { block: 0, allow: 1, stopped: 2 } as Record<string, number>;
  const sorted = [...items].sort((a, b) => (order[a.decided ?? ""] ?? 3) - (order[b.decided ?? ""] ?? 3));
  return <div className="space-y-2">{sorted.map((e) => <RailEvidenceCard key={e.rail} item={e} />)}</div>;
}
