import { useState } from "react";

export interface Series { name: string; color: string; values: (number | null)[] }
export interface Mark { t: number; label: string }

const W = 560, H = 150, L = 44, R = 10, T = 16, B = 22;

/** Lines over time on one axis, with a crosshair that reads every series at once. `t` is seconds from the start. */
export function TimeChart({ title, unit = "", t, series, marks = [], testId }: { title: string; unit?: string; t: number[]; series: Series[]; marks?: Mark[]; testId?: string }) {
  const [at, setAt] = useState<number | null>(null);
  const top = niceTop(Math.max(1, ...series.flatMap((s) => s.values.map((v) => v ?? 0))));
  const t0 = t[0] ?? 0;
  const span = Math.max(1, (t[t.length - 1] ?? 1) - t0);
  const x = (s: number) => L + ((s - t0) / span) * (W - L - R);
  const y = (v: number) => T + (1 - v / top) * (H - T - B);
  const path = (values: (number | null)[]) => {
    let pen = false;
    return values.map((v, i) => {
      if (v === null) { pen = false; return ""; }
      const d = `${pen ? "L" : "M"}${x(t[i]!).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
      return d;
    }).join("");
  };
  const show = (v: number | null | undefined) => (v == null ? "–" : `${v.toLocaleString()}${unit}`);
  return (
    <figure data-testid={testId}>
      <figcaption className="flex items-baseline justify-between gap-2 text-sm font-semibold text-foreground">
        {title}
        {series.length > 1 && (
          <span className="flex gap-3 text-xs font-normal text-muted-foreground">
            {series.map((s) => <span key={s.name} className="inline-flex items-center gap-1"><span className="h-0.5 w-4" style={{ background: s.color }} />{s.name}</span>)}
          </span>
        )}
      </figcaption>
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`${title} over time`} onPointerLeave={() => setAt(null)}
          onPointerMove={(e) => {
            const box = e.currentTarget.getBoundingClientRect();
            const s = t0 + ((((e.clientX - box.left) / box.width) * W - L) / (W - L - R)) * span;
            let best = 0;
            t.forEach((v, i) => { if (Math.abs(v - s) < Math.abs(t[best]! - s)) best = i; });
            setAt(t.length ? best : null);
          }}>
          {[0, top / 2, top].map((v) => (
            <g key={v}>
              <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--border)" />
              <text x={L - 6} y={y(v) + 4} textAnchor="end" className="fill-muted-foreground text-xs">{v.toLocaleString()}</text>
            </g>
          ))}
          {[0, 0.5, 1].map((f) => <text key={f} x={x(t0 + f * span)} y={H - 6} textAnchor={f === 0 ? "start" : f === 1 ? "end" : "middle"} className="fill-muted-foreground text-xs">{Math.round(t0 + f * span)} s</text>)}
          {marks.map((m, i) => m.t >= t0 - 5 && m.t <= t0 + span && (
            <g key={`${m.t}${m.label}`}>
              <line x1={x(m.t)} x2={x(m.t)} y1={T} y2={H - B} stroke="var(--input)" strokeDasharray="3 3" />
              <text x={x(m.t) + 3} y={T - 4} className="fill-muted-foreground text-xs">{i + 1}</text>
            </g>
          ))}
          {series.map((s) => <path key={s.name} d={path(s.values)} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" />)}
          {at !== null && <line x1={x(t[at]!)} x2={x(t[at]!)} y1={T} y2={H - B} stroke="var(--muted-foreground)" />}
          {at !== null && series.map((s) => s.values[at] != null && <circle key={s.name} cx={x(t[at]!)} cy={y(s.values[at])} r="4" fill={s.color} stroke="var(--background)" strokeWidth="2" />)}
        </svg>
        {at !== null && (
          <div className="pointer-events-none absolute top-4 rounded-md bg-foreground px-2 py-1 text-xs text-background" style={x(t[at]!) > W / 2 ? { right: `${100 - (x(t[at]!) / W) * 100 + 2}%` } : { left: `${(x(t[at]!) / W) * 100 + 2}%` }}>
            <p className="text-muted-foreground">{Math.round(t[at]!)} s</p>
            {series.map((s) => <p key={s.name}>{series.length > 1 && `${s.name}: `}{show(s.values[at])}</p>)}
          </div>
        )}
      </div>
    </figure>
  );
}

export function niceTop(v: number): number {
  const p = 10 ** Math.floor(Math.log10(v));
  return ([1, 2, 4, 5, 10].find((m) => m * p >= v) ?? 10) * p;
}
