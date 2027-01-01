import { cn } from "../lib/utils";

/** Tone for a value as a percent of its alarm limit. */
export const pctTone = (pct: number) => (pct >= 100 ? "red" : pct >= 85 ? "amber" : "green");
const STROKE = { red: "var(--destructive)", amber: "var(--orange)", green: "var(--success)" } as const;

/** Small line chart with an optional dashed limit line. Values only; no axes. */
export function Sparkline({ points, limit, tone = "green", className, label }: {
  points: number[];
  limit?: number;
  tone?: keyof typeof STROKE;
  className?: string;
  label: string;
}) {
  if (points.length < 2) return null;
  const w = 220;
  const h = 56;
  const lo = Math.min(...points, limit ?? Infinity);
  const hi = Math.max(...points, limit ?? -Infinity);
  const span = hi - lo || 1;
  const x = (i: number) => (i / (points.length - 1)) * w;
  const y = (v: number) => h - 4 - ((v - lo) / span) * (h - 8);
  const line = points.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const area = `${line} L${w},${h} L0,${h} Z`;
  const id = `g-${label.replace(/\W/g, "")}`;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={cn("h-14 w-full", className)} role="img" aria-label={label} preserveAspectRatio="none">
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor={STROKE[tone]} stopOpacity="0.28" />
          <stop offset="100%" stopColor={STROKE[tone]} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#${id})`} />
      {limit !== undefined && (
        <line x1="0" x2={w} y1={y(limit)} y2={y(limit)} stroke="var(--input)" strokeDasharray="4 4" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      )}
      <path d={line} fill="none" stroke={STROKE[tone]} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      <circle cx={x(points.length - 1)} cy={y(points[points.length - 1]!)} r="3" fill={STROKE[tone]} />
    </svg>
  );
}

/** Ring gauge: the share of the alarm limit a reading has reached (over 100% wraps fully, coloured red). */
export function Ring({ pct, size = 84, label }: { pct: number; size?: number; label: string }) {
  const r = 34;
  const c = 2 * Math.PI * r;
  const tone = pctTone(pct);
  const filled = Math.min(pct, 100) / 100;
  return (
    <svg viewBox="0 0 84 84" width={size} height={size} role="img" aria-label={label}>
      <circle cx="42" cy="42" r={r} fill="none" stroke="var(--border)" strokeWidth="8" />
      <circle
        cx="42" cy="42" r={r} fill="none" stroke={STROKE[tone]} strokeWidth="8" strokeLinecap="round"
        strokeDasharray={`${c * filled} ${c}`} transform="rotate(-90 42 42)"
      />
      <text x="42" y="40" textAnchor="middle" className="fill-foreground text-[20px] font-bold">{pct}%</text>
      <text x="42" y="55" textAnchor="middle" className="fill-muted-foreground text-[9px] ">of alarm</text>
    </svg>
  );
}

/** A horizontal bar scaled to the largest value in its group. */
export function Bar({ value, max, tone = "ember" }: { value: number; max: number; tone?: "ember" | "ai" | "slate" }) {
  const colors = { ember: "bg-orange", ai: "bg-violet", slate: "bg-input" };
  return (
    <span className="block h-2 w-full overflow-hidden rounded-full bg-muted">
      <span className={cn("block h-2 rounded-full", colors[tone])} style={{ width: `${Math.max(4, (value / Math.max(max, 1)) * 100)}%` }} />
    </span>
  );
}
