import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getJson } from "../../../shell/lib/api";
import { Card, Empty } from "../../../shell/components/ui";

interface Signal {
  unit: string;
  latest: number;
  alarm?: number;
  trip?: number;
  alarm_high?: number;
  alarm_low?: number;
  trend_per_day: number;
}
export interface Telemetry {
  asset_id: string;
  signals: Record<string, Signal>;
  series: Array<Record<string, number | string>>;
  anomalies: Array<{ anomaly_id: string; signal: string; start: string; end: string; type: string }>;
  /** Set instead of signals when the asset has no sensors. */
  error?: string;
}

export function useTelemetry(assetId: string, hours: number): { data: Telemetry | null; error: string | null } {
  const [data, setData] = useState<Telemetry | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let current = true;
    setData(null);
    setError(null);
    getJson<Telemetry>(`/api/assets/${encodeURIComponent(assetId)}/telemetry?hours=${hours}`).then(
      (d) => current && setData(d),
      (e: Error) => current && setError(e.message),
    );
    return () => {
      current = false;
    };
  }, [assetId, hours]);
  return { data, error };
}

export function TelemetryChart({ assetId, signal = "vibration" }: { assetId: string; signal?: string }) {
  const { data, error } = useTelemetry(assetId, 168);
  return <SignalChart assetId={assetId} signal={signal} data={data} error={error} />;
}

/** One signal against its limits, with labelled anomaly windows as bands. */
export function SignalChart({ assetId, signal, data, error }: { assetId: string; signal: string; data: Telemetry | null; error: string | null }) {
  const problem = error ?? data?.error ?? null;
  const s = data?.signals?.[signal];
  const high = s?.alarm ?? s?.alarm_high;
  const low = s?.alarm_low;
  // One label per day. Automatic ticks can land twice on the same day.
  const days = [...new Map((data?.series ?? []).map((r) => String(r.timestamp)).reverse().map((t) => [t.slice(0, 10), t])).values()].reverse();
  const first = String(data?.series[0]?.timestamp ?? "");
  return (
    <Card title={`${assetId} ${signal}${s ? ` (${s.unit})` : ""}`} right={s && <span className="text-sm">now {s.latest}, {s.trend_per_day > 0 ? "+" : ""}{s.trend_per_day}/day</span>}>
      <div className="h-48" data-testid="telemetry-chart">
        {problem && <Empty>Telemetry unavailable: {problem}</Empty>}
        {!data && !problem && <div className="h-full animate-pulse rounded-lg bg-secondary-hover/70" />}
        {data && !problem && (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data.series} margin={{ left: 0, right: 8, top: 8, bottom: 0 }}>
              <CartesianGrid stroke="var(--border)" />
              <XAxis dataKey="timestamp" ticks={days} tickFormatter={(t: string) => t.slice(5, 10)} minTickGap={12} />
              <YAxis
                width={52}
                domain={[low != null ? (min: number) => Math.floor(Math.min(min, low * 0.95)) : "auto", (max: number) => Math.max(max, (s?.trip ?? high ?? max) * 1.05)]}
                tickFormatter={(v: number) => String(Math.round(v * 10) / 10)}
              />
              <Tooltip />
              {data.anomalies
                .filter((a) => a.signal === signal && Date.parse(a.end) >= Date.parse(first))
                .map((a) => (
                  <ReferenceArea key={a.anomaly_id} x1={nearest(data.series, a.start)} x2={nearest(data.series, a.end)} fill="var(--warning-soft)" fillOpacity={0.4} />
                ))}
              {high != null && <ReferenceLine y={high} stroke="var(--warning)" strokeDasharray="4 3" label={{ value: low != null ? "high alarm" : "alarm", position: "insideTopLeft" }} />}
              {low != null && <ReferenceLine y={low} stroke="var(--warning)" strokeDasharray="4 3" label={{ value: "low alarm", position: "insideBottomLeft" }} />}
              {s?.trip != null && <ReferenceLine y={s.trip} stroke="var(--destructive)" strokeDasharray="4 3" label={{ value: "trip", position: "insideTopLeft" }} />}
              <Line type="monotone" dataKey={signal} stroke="var(--lime)" dot={false} strokeWidth={2} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
    </Card>
  );
}

function nearest(series: Array<Record<string, number | string>>, iso: string): string | undefined {
  const target = Date.parse(iso);
  let best: string | undefined;
  let bestGap = Infinity;
  for (const row of series) {
    const t = String(row.timestamp);
    const gap = Math.abs(Date.parse(t) - target);
    if (gap < bestGap) {
      bestGap = gap;
      best = t;
    }
  }
  return best;
}
