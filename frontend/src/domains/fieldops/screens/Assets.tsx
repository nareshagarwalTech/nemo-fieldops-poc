import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Card, Chip, Empty, Page, PageHeader, Select } from "../../../shell/components/ui";
import { getJson } from "../../../shell/lib/api";
import { cn } from "../../../shell/lib/utils";
import { byYear, failureModes, partsText, repairs, type Repair } from "../assets";
import { SignalChart, useTelemetry } from "../components/Telemetry";

interface Asset {
  asset_id: string;
  name: string;
  label: string;
  model: string;
  site: string;
  installed: string;
  criticality: string;
}

const SIGNALS = ["vibration", "temperature", "pressure", "flow"];
const WINDOWS = [[72, "3 days"], [168, "7 days"], [720, "30 days"]] as const;
const human = (s: string) => s.replaceAll("_", " ");
const Loading = () => <div className="h-24 animate-pulse rounded-lg bg-secondary-hover/70" />;

export function Assets() {
  const { id } = useParams();
  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    getJson<Asset[]>("/api/assets").then(setAssets, (e: Error) => setError(e.message));
  }, []);
  const asset = id ? assets?.find((a) => a.asset_id === id) : assets?.[0];
  return (
    <Page>
      <PageHeader title="Assets">The machines, their sensor readings against the limits, and what was repaired before.</PageHeader>
      <div className="grid items-start gap-4 lg:grid-cols-[24rem_minmax(0,1fr)]">
      <Card title="Asset register">
        {error && <Empty>Assets unavailable: {error}</Empty>}
        {!assets && !error && <Loading />}
        <ul className="space-y-1" data-testid="asset-list">
          {assets?.map((a) => (
            <li key={a.asset_id}>
              <Link
                to={`/equipment/${a.asset_id}`}
                aria-current={a === asset ? "true" : undefined}
                className={cn("block rounded-lg border px-3 py-2 text-sm", a === asset ? "border-primary/40 bg-accent" : "border-transparent hover:bg-accent")}
              >
                <span className="font-medium">{a.name}</span>
                <span className="block text-muted-foreground">{a.label} · {a.site}</span>
              </Link>
            </li>
          ))}
        </ul>
      </Card>
      {asset && <Detail key={asset.asset_id} asset={asset} />}
      {assets && !asset && <Card title="Asset"><Empty>There is no asset called {id}.</Empty></Card>}
    </div>
    </Page>
  );
}

function Detail({ asset }: { asset: Asset }) {
  const [hours, setHours] = useState<number>(720);
  const { data, error } = useTelemetry(asset.asset_id, hours);
  return (
    <div className="min-w-0 space-y-4" data-testid="asset-detail">
      <Card
        title={asset.name}
        right={<HelpTip id="asset.criticality"><Chip tone={asset.criticality === "A" ? "amber" : "slate"}>criticality {asset.criticality}</Chip></HelpTip>}
      >
        <p className="text-sm">{asset.label}, model {asset.model}, at {asset.site}. Installed {asset.installed}.</p>
      </Card>
      {data?.error ? (
        <Card title="Telemetry"><div data-testid="no-telemetry"><Empty>This asset has no sensors, so there is nothing to chart.</Empty></div></Card>
      ) : (
        <>
          <HelpTip id="asset.window">
            <Select value={hours} onChange={(e) => setHours(Number(e.target.value))} aria-label="Time window" data-testid="asset-window">
              {WINDOWS.map(([h, label]) => <option key={h} value={h}>Last {label}</option>)}
            </Select>
          </HelpTip>
          <div className="grid gap-4 xl:grid-cols-2">
            {SIGNALS.map((s) => <SignalChart key={s} assetId={asset.asset_id} signal={s} data={data} error={error} />)}
          </div>
        </>
      )}
      <History assetId={asset.asset_id} />
    </div>
  );
}

function History({ assetId }: { assetId: string }) {
  const [rows, setRows] = useState<Repair[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState("");
  useEffect(() => {
    getJson<Repair[]>(`/api/work-orders?asset_id=${encodeURIComponent(assetId)}&limit=500`).then(setRows, (e: Error) => setError(e.message));
  }, [assetId]);
  const done = repairs(rows ?? []);
  const shown = done.filter((r) => !mode || r.failure_mode === mode);
  return (
    <Card
      title="Repair history"
      right={
        <HelpTip id="asset.failure-mode">
          <Select value={mode} onChange={(e) => setMode(e.target.value)} aria-label="Failure mode" data-testid="asset-mode">
            <option value="">All finished work ({done.length})</option>
            {failureModes(done).map((f) => <option key={f.mode} value={f.mode}>{human(f.mode)} ({f.count})</option>)}
          </Select>
        </HelpTip>
      }
    >
      {error && <Empty>Repair history unavailable: {error}</Empty>}
      {!rows && !error && <Loading />}
      {rows && done.length === 0 && <Empty>No finished repairs on record.</Empty>}
      <div data-testid="asset-history">
        {byYear(shown).map((g) => (
          <section key={g.year}>
            <h3 className="mt-3 font-semibold">{g.year}</h3>
            <ol className="ml-1 border-l-2 border-border">
              {g.rows.map((r) => (
                <li key={r.wo_id} className="relative py-1.5 pl-4 text-sm" data-testid="repair">
                  <span className="absolute -left-[5px] top-3.5 h-2 w-2 rounded-full bg-lime" aria-hidden />
                  <p>
                    <span className="font-mono text-muted-foreground">{r.opened?.slice(0, 10)}</span>{" "}
                    <Link to={`/work-orders/${r.wo_id}`} className="font-medium link">{r.title}</Link>
                  </p>
                  <p className="text-muted-foreground">
                    {[r.type, r.failure_mode && human(r.failure_mode), r.labour_hours != null && `${r.labour_hours} labour hours`, r.parts_used.length > 0 && `parts ${partsText(r.parts_used)}`].filter(Boolean).join(" · ")}
                  </p>
                  {r.technician_notes && <p>{r.technician_notes}</p>}
                </li>
              ))}
            </ol>
          </section>
        ))}
      </div>
      {rows && rows.length > done.length && (
        <p className="mt-3 text-sm text-muted-foreground">
          {rows.length - done.length} more are drafts or not finished yet. See <Link to="/work-orders" className="link">Work orders</Link>.
        </p>
      )}
    </Card>
  );
}
