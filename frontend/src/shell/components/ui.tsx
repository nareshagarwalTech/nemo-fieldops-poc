import * as Dialog from "@radix-ui/react-dialog";
import { Slot } from "@radix-ui/react-slot";
import * as RSwitch from "@radix-ui/react-switch";
import * as RTabs from "@radix-ui/react-tabs";
import { cva, type VariantProps } from "class-variance-authority";
import { ChevronDown, X } from "lucide-react";
import type { ButtonHTMLAttributes, ComponentProps, ReactNode, SelectHTMLAttributes } from "react";
import { cn } from "../lib/utils";

/* The component library: Radix behaviour, Tailwind tokens, variants with cva (the shadcn/ui pattern, kept in the repo). */

export const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-md text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-45 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary: "bg-primary text-primary-foreground shadow-xs hover:bg-primary/85",
        ai: "bg-ai text-white shadow-xs hover:bg-ai/90",
        ghost: "border border-input bg-card shadow-xs hover:bg-accent",
        quiet: "text-muted-foreground hover:bg-accent hover:text-foreground",
        danger: "bg-destructive text-white shadow-xs hover:bg-destructive/90",
      },
      size: { sm: "h-8 px-2.5 text-[13px]", md: "h-9 px-3.5", lg: "h-11 px-5 text-base", icon: "size-9" },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export function Button({ className, variant, size, asChild = false, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return <Comp className={cn(buttonVariants({ variant, size }), className)} {...p} />;
}

export function Toggle({ checked, onChange, label, testId, hideLabel = false }: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  testId?: string;
  hideLabel?: boolean;
}) {
  return (
    <label className="inline-flex cursor-pointer items-center gap-2">
      <RSwitch.Root
        checked={checked}
        onCheckedChange={onChange}
        aria-label={label}
        data-testid={testId}
        className="relative h-5 w-9 shrink-0 rounded-full bg-slate-300 outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 data-[state=checked]:bg-nv-dark"
      >
        <RSwitch.Thumb className="block size-4 translate-x-0.5 rounded-full bg-white shadow-sm transition-transform data-[state=checked]:translate-x-[18px]" />
      </RSwitch.Root>
      {!hideLabel && <span className="text-sm font-medium">{label}</span>}
    </label>
  );
}

/** A native select, styled. Native keeps the keyboard, the phone picker and the tests working. */
export function Select({ className, wrapClassName, children, ...p }: SelectHTMLAttributes<HTMLSelectElement> & { wrapClassName?: string }) {
  return (
    <span className={cn("relative inline-flex", wrapClassName)}>
      <select
        className={cn("h-9 w-full appearance-none truncate rounded-md border border-input bg-card pl-3 pr-8 text-sm font-medium shadow-xs outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring", className)}
        {...p}
      >
        {children}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 size-4 -translate-y-1/2 opacity-60" aria-hidden />
    </span>
  );
}

export function Input({ className, ...p }: ComponentProps<"input">) {
  return <input className={cn("h-9 w-full rounded-md border border-input bg-card px-3 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:bg-muted", className)} {...p} />;
}

export function Card({ title, description, children, className, right }: {
  title?: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  className?: string;
  right?: ReactNode;
}) {
  return (
    <section className={cn("min-w-0 rounded-xl border bg-card p-5 text-card-foreground shadow-xs", className)}>
      {title && (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <div className="min-w-0">
            <h2 className="text-base font-semibold leading-snug">{title}</h2>
            {description && <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>}
          </div>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

const TONES = {
  slate: "border-border bg-muted text-slate-700",
  green: "border-emerald-200 bg-emerald-50 text-emerald-800",
  amber: "border-amber-200 bg-amber-50 text-amber-900",
  red: "border-red-200 bg-red-50 text-red-800",
  blue: "border-sky-200 bg-sky-50 text-sky-800",
  ai: "border-ai/25 bg-ai/8 text-ai",
} as const;
export type Tone = keyof typeof TONES;

export function Chip({ children, tone = "slate", className }: { children: ReactNode; tone?: Tone; className?: string }) {
  return <span className={cn("inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium", TONES[tone], className)}>{children}</span>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted-foreground">{children}</p>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-slate-200/70", className)} />;
}

/** The title block every screen starts with: what this screen is for, in one sentence. */
export function PageHeader({ title, children, actions }: { title: ReactNode; children?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0 max-w-3xl">
        <h1 className="text-2xl font-semibold leading-tight tracking-tight" data-testid="page-title">{title}</h1>
        {children && <div className="mt-1 text-[15px] leading-relaxed text-muted-foreground">{children}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export const Page = ({ children, className, ...p }: ComponentProps<"div">) => <div className={cn("mx-auto max-w-[1440px] animate-in space-y-5 fade-in-0 duration-200", className)} {...p}>{children}</div>;

export const Tabs = RTabs.Root;
export const TabsContent = RTabs.Content;
export function TabsList({ className, ...p }: ComponentProps<typeof RTabs.List>) {
  return <RTabs.List className={cn("inline-flex h-9 items-center gap-0.5 rounded-lg bg-accent p-1", className)} {...p} />;
}
export function TabsTrigger({ className, ...p }: ComponentProps<typeof RTabs.Trigger>) {
  return (
    <RTabs.Trigger
      className={cn("inline-flex h-7 items-center gap-1.5 rounded-md px-3 text-sm font-medium text-muted-foreground outline-none transition focus-visible:ring-2 focus-visible:ring-ring data-[state=active]:bg-card data-[state=active]:text-foreground data-[state=active]:shadow-xs", className)}
      {...p}
    />
  );
}

/** A panel that slides in from the right. */
export function Sheet({ open, onOpenChange, title, children, testId, wide = false }: { open: boolean; onOpenChange: (o: boolean) => void; title: ReactNode; children: ReactNode; testId?: string; wide?: boolean }) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-slate-950/30 data-[state=open]:animate-in data-[state=open]:fade-in-0" />
        <Dialog.Content
          aria-describedby={undefined}
          data-testid={testId}
          className={cn("fixed inset-y-0 right-0 z-40 flex max-w-full flex-col bg-card shadow-2xl outline-none data-[state=open]:animate-in data-[state=open]:slide-in-from-right", wide ? "w-[46rem]" : "w-[34rem]")}
        >
          <div className="flex items-center justify-between gap-3 border-b px-5 py-3">
            <Dialog.Title className="min-w-0 text-base font-semibold">{title}</Dialog.Title>
            <Dialog.Close aria-label="Close" className={buttonVariants({ variant: "quiet", size: "icon" })}><X /></Dialog.Close>
          </div>
          <div className="min-h-0 flex-1 overflow-auto p-5">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
