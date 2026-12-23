import * as RSwitch from "@radix-ui/react-switch";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "../lib/utils";

export function Button({ className, variant = "primary", ...p }: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "ghost" | "danger";
}) {
  return (
    <button
      className={cn(
        "rounded-md px-3 py-1.5 font-medium disabled:opacity-50 disabled:cursor-not-allowed",
        variant === "primary" && "bg-nv text-black hover:bg-nv-dark hover:text-white",
        variant === "ghost" && "border border-slate-300 bg-white hover:bg-slate-100",
        variant === "danger" && "bg-red-600 text-white hover:bg-red-700",
        className,
      )}
      {...p}
    />
  );
}

export function Toggle({ checked, onChange, label, testId }: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  testId?: string;
}) {
  return (
    <label className="inline-flex items-center gap-2 cursor-pointer">
      <RSwitch.Root
        checked={checked}
        onCheckedChange={onChange}
        aria-label={label}
        data-testid={testId}
        className="relative h-6 w-11 rounded-full bg-slate-300 data-[state=checked]:bg-nv transition-colors"
      >
        <RSwitch.Thumb className="block h-5 w-5 translate-x-0.5 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-[22px]" />
      </RSwitch.Root>
      <span className="text-sm font-medium">{label}</span>
    </label>
  );
}

export function Card({ title, children, className, right }: {
  title?: ReactNode;
  children: ReactNode;
  className?: string;
  right?: ReactNode;
}) {
  return (
    <section className={cn("rounded-2xl border border-slate-200 bg-white p-4 shadow-sm", className)}>
      {title && (
        <div className="mb-2 flex items-center justify-between gap-2">
          <h2 className="font-display text-lg font-bold uppercase tracking-wide text-ink">{title}</h2>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export function Chip({ children, tone = "slate", className }: {
  children: ReactNode;
  tone?: "slate" | "green" | "amber" | "red" | "blue";
  className?: string;
}) {
  const tones = {
    slate: "bg-slate-100 text-slate-800",
    green: "bg-green-100 text-green-900",
    amber: "bg-amber-100 text-amber-900",
    red: "bg-red-100 text-red-900",
    blue: "bg-sky-100 text-sky-900",
  };
  return <span className={cn("inline-flex items-center rounded px-2 py-0.5 text-sm", tones[tone], className)}>{children}</span>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-slate-500">{children}</p>;
}
