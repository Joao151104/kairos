import { LoaderCircle } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";

export function cx(...classes: (string | false | null | undefined)[]): string {
  return classes.filter(Boolean).join(" ");
}

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

const BUTTON_VARIANT: Record<ButtonVariant, string> = {
  primary: "bg-brand text-brand-ink hover:bg-brand-hover shadow-[0_0_0_1px_rgba(255,212,0,.3),0_8px_24px_-8px_rgba(255,180,0,.5)]",
  secondary: "bg-white/[.06] text-zinc-100 ring-1 ring-white/10 hover:bg-white/10",
  ghost: "text-zinc-400 hover:bg-white/[.06] hover:text-zinc-100",
  danger: "bg-red-500/90 text-white hover:bg-red-500",
};

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  icon,
  className,
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: ReactNode;
}) {
  return (
    <button
      type="button"
      disabled={disabled || loading}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-xl font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" && "h-8 px-3 text-xs",
        size === "md" && "h-10 px-4 text-sm",
        size === "lg" && "h-12 px-6 text-base",
        BUTTON_VARIANT[variant],
        className,
      )}
      {...rest}
    >
      {loading ? <LoaderCircle className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
}

type Tone = "neutral" | "brand" | "info" | "success" | "danger";

const TONE: Record<Tone, string> = {
  neutral: "bg-white/[.06] text-zinc-300 ring-white/10",
  brand: "bg-brand/15 text-brand ring-brand/30",
  info: "bg-sky-400/10 text-sky-300 ring-sky-400/25",
  success: "bg-emerald-400/10 text-emerald-300 ring-emerald-400/25",
  danger: "bg-red-400/10 text-red-300 ring-red-400/25",
};

export function Badge({ tone = "neutral", children, pulse }: { tone?: Tone; children: ReactNode; pulse?: boolean }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset whitespace-nowrap",
        TONE[tone],
      )}
    >
      {pulse && <span className="size-1.5 animate-pulse rounded-full bg-current" />}
      {children}
    </span>
  );
}

/** value 0–1; null = indeterminado. */
export function Progress({ value, className, tone = "brand" }: { value: number | null; className?: string; tone?: "brand" | "info" }) {
  const fill = tone === "brand" ? "bg-brand" : "bg-sky-400";
  return (
    <div className={cx("relative h-1.5 overflow-hidden rounded-full bg-white/[.08]", className)}>
      {value === null ? (
        <div className={cx("absolute inset-y-0 w-1/3 animate-indeterminate rounded-full", fill)} />
      ) : (
        <div
          className={cx("h-full rounded-full transition-[width] duration-500", fill)}
          style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }}
        />
      )}
    </div>
  );
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cx("rounded-2xl bg-zinc-900/70 ring-1 ring-white/[.07]", className)}>{children}</div>;
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-3 flex items-end justify-between gap-4">
      <h3 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">{children}</h3>
      {aside}
    </div>
  );
}

export function BarList({
  rows,
  format = (v) => String(v),
}: {
  rows: { label: string; value: number }[];
  format?: (value: number) => string;
}) {
  const max = Math.max(...rows.map((r) => r.value), 0) || 1;
  return (
    <div className="space-y-2.5">
      {rows.map((row) => (
        <div key={row.label} className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-3 text-sm">
          <span className="truncate text-zinc-400">{row.label}</span>
          <div className="h-2 overflow-hidden rounded-full bg-white/[.06]">
            <div className="h-full rounded-full bg-brand/80" style={{ width: `${(row.value / max) * 100}%` }} />
          </div>
          <span className="tabular-nums text-zinc-300">{format(row.value)}</span>
        </div>
      ))}
    </div>
  );
}

export function Stat({ label, value, sub, icon }: { label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode }) {
  return (
    <Card className="p-4">
      <div className="flex items-center gap-2 text-xs font-medium text-zinc-500">
        {icon}
        {label}
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight text-white tabular-nums">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-zinc-500">{sub}</div>}
    </Card>
  );
}
