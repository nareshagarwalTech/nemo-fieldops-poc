import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Button, Card, Chip, Empty, Page, PageHeader } from "../../../shell/components/ui";
import { getJson, postJson } from "../../../shell/lib/api";
import { cn } from "../../../shell/lib/utils";

interface TableInfo {
  name: string;
  description: string;
  columns: string[];
  rows: number;
  source: string;
}
interface QueryResult {
  columns: string[];
  rows: unknown[][];
  truncated: boolean;
  ms: number;
}

const EXAMPLES: Array<[string, string]> = [
  ["Highest vibration per asset", "SELECT asset_id, round(max(vibration), 2) AS max_vibration\nFROM telemetry\nGROUP BY asset_id\nORDER BY max_vibration DESC"],
  ["Alerts with their planted fault", "SELECT a.alert_id, a.asset_id, a.message, l.true_failure_mode\nFROM alerts a\nLEFT JOIN anomaly_labels l ON l.asset_id = a.asset_id AND l.signal = a.signal\nORDER BY a.alert_id"],
  ["Work orders by failure mode", "SELECT failure_mode, count(*) AS work_orders\nFROM work_orders\nGROUP BY failure_mode\nORDER BY work_orders DESC"],
  ["Drafts waiting for a planner", "SELECT wo_id, asset_id, title, opened, run_id\nFROM work_orders\nWHERE status = 'awaiting_approval'\nORDER BY wo_id DESC"],
  ["C-104 vibration, last 3 days", "SELECT t.timestamp, t.vibration, l.alarm, l.trip\nFROM telemetry t\nJOIN telemetry_limits l ON l.asset_id = t.asset_id AND l.signal_limit = 'vibration'\nWHERE t.asset_id = 'C-104'\nORDER BY t.timestamp DESC\nLIMIT 72"],
  ["Parts low on stock", "SELECT part_no, description, equipment_class, stock, lead_time_days\nFROM parts\nWHERE stock <= 2\nORDER BY stock, lead_time_days DESC"],
];

const preview = (t: string) => `SELECT *\nFROM ${t}\nLIMIT 200`;

function Cell({ v }: { v: unknown }) {
  if (v === null || v === undefined) return <span className="text-muted-foreground">null</span>;
  const s = String(v);
  return s.length > 160 ? <span title={s}>{s.slice(0, 160)}…</span> : <>{s}</>;
}

export function Data() {
  const [params] = useSearchParams();
  const linked = params.get("sql");
  const [tables, setTables] = useState<TableInfo[] | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [sql, setSql] = useState("");
  const [result, setResult] = useState<QueryResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = useCallback(async (q: string) => {
    setBusy(true);
    setError(null);
    try {
      setResult(await postJson<QueryResult>("/api/data/query", { sql: q }, "technician"));
    } catch (e) {
      setResult(null);
      setError(String(e instanceof Error ? e.message : e).replace(/^400: /, ""));
    } finally {
      setBusy(false);
    }
  }, []);

  const open = useCallback((name: string) => {
    setActive(name);
    const q = preview(name);
    setSql(q);
    void run(q);
  }, [run]);

  useEffect(() => {
    getJson<TableInfo[]>("/api/data/tables")
      .then((t) => {
        setTables(t);
        if (linked) {
          setSql(linked);
          void run(linked);
        } else if (t[0]) open(t[0].name);
      })
      .catch((e: unknown) => setError(String(e)));
  }, [open, run, linked]);

  const info = tables?.find((t) => t.name === active);

  return (
    <Page>
      <PageHeader title="Data">Everything the agent can read, open for you to check. All of it is synthetic.</PageHeader>
      <div className="grid gap-4 xl:grid-cols-[18rem_1fr]">
      <Card title="Datasets" right={<HelpTip id="chip.data-readonly"><Chip tone="green">read-only</Chip></HelpTip>}>
        {!tables && !error && <Empty>Loading…</Empty>}
        <ul className="space-y-1" data-testid="data-tables">
          {tables?.map((t) => (
            <li key={t.name}>
              <button
                onClick={() => open(t.name)}
                className={cn("w-full rounded px-2 py-1 text-left hover:bg-accent", active === t.name && "bg-muted font-semibold")}
              >
                <span className="font-mono text-sm">{t.name}</span>
                <span className="float-right text-sm text-muted-foreground">{t.rows.toLocaleString()}</span>
                <span className="block text-xs text-muted-foreground">{t.source}</span>
              </button>
            </li>
          ))}
        </ul>
      </Card>

      <div className="min-w-0 space-y-4">
        {info && (
          <Card title={<span className="font-mono">{info.name}</span>} right={<span className="text-sm text-muted-foreground">{info.rows.toLocaleString()} rows</span>}>
            <p className="text-sm">{info.description}</p>
            <p className="mt-1 font-mono text-xs text-muted-foreground">{info.columns.join(" · ")}</p>
          </Card>
        )}

        <Card title="Query" right={<span className="text-xs text-muted-foreground">SQLite · SELECT only · first 1,000 rows · 2 s limit</span>}>
          <textarea
            value={sql}
            onChange={(e) => setSql(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void run(sql);
            }}
            spellCheck={false}
            rows={6}
            aria-label="SQL query"
            data-testid="data-sql"
            className="w-full rounded-md border p-2 font-mono text-sm"
          />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Button onClick={() => void run(sql)} disabled={busy} data-testid="data-run">{busy ? "Running…" : "Run (⌘↵)"}</Button>
            <span className="text-sm text-muted-foreground">Examples:</span>
            {EXAMPLES.map(([label, q]) => (
              <button key={label} className="rounded-md border px-2 py-0.5 text-sm hover:bg-accent" onClick={() => { setSql(q); setActive(null); void run(q); }}>
                {label}
              </button>
            ))}
          </div>
        </Card>

        {error && <p className="rounded-md border border-destructive/30 bg-destructive-soft p-2 text-sm text-destructive" role="alert">{error}</p>}

        {result && (
          <Card
            title="Results"
            right={<span className="text-sm text-muted-foreground">{result.rows.length.toLocaleString()} rows{result.truncated ? " (first 1,000)" : ""} · {result.ms} ms</span>}
          >
            {result.rows.length === 0 ? (
              <Empty>No rows.</Empty>
            ) : (
              <div className="max-h-[60vh] overflow-auto">
                <table className="w-full border-collapse text-sm" data-testid="data-results">
                  <thead className="sticky top-0 bg-muted">
                    <tr>{result.columns.map((c) => <th key={c} className="border-b px-2 py-1 text-left font-mono font-semibold">{c}</th>)}</tr>
                  </thead>
                  <tbody>
                    {result.rows.map((r, i) => (
                      <tr key={i} className="odd:bg-card even:bg-muted/50">
                        {r.map((v, j) => <td key={j} className="whitespace-nowrap border-b px-2 py-1 align-top"><Cell v={v} /></td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        )}
      </div>
    </div>
    </Page>
  );
}
