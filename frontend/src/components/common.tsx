import { LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";

export function Spinner({ className }: { className?: string }) {
  return <LoaderCircle className={cn("size-4 animate-spin", className)} />;
}

export type StatusTone = "neutral" | "running" | "success" | "danger";

const DOT: Record<StatusTone, string> = {
  neutral: "bg-muted-foreground",
  running: "bg-primary animate-pulse",
  success: "bg-success",
  danger: "bg-destructive",
};

export function StatusBadge({ tone, children, className }: { tone: StatusTone; children: ReactNode; className?: string }) {
  return (
    <Badge variant="outline" className={cn("gap-1.5 font-normal text-muted-foreground", className)}>
      <span className={cn("size-1.5 rounded-full", DOT[tone])} />
      {children}
    </Badge>
  );
}

/** value de 0 a 1; null mostra a barra indeterminada */
export function ProgressBar({ value, className }: { value: number | null; className?: string }) {
  if (value === null) {
    return (
      <div className={cn("relative h-1 w-full overflow-hidden rounded-full bg-muted", className)}>
        <div className="absolute inset-y-0 w-1/3 animate-indeterminate rounded-full bg-primary" />
      </div>
    );
  }
  return <Progress value={Math.max(0, Math.min(1, value)) * 100} className={className} />;
}

export function SectionHeading({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-3 flex items-baseline justify-between gap-4">
      <h3 className="text-sm font-medium">{children}</h3>
      {aside && <div className="text-xs text-muted-foreground">{aside}</div>}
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
    <div className="space-y-2">
      {rows.map((row) => (
        <div key={row.label} className="grid grid-cols-[minmax(0,10rem)_1fr_4.5rem] items-center gap-3 text-sm">
          <span className="truncate text-muted-foreground">{row.label}</span>
          <div className="h-1.5 overflow-hidden rounded-full bg-muted">
            <div className="h-full rounded-full bg-primary/70" style={{ width: `${(row.value / max) * 100}%` }} />
          </div>
          <span className="text-right tabular-nums">{format(row.value)}</span>
        </div>
      ))}
    </div>
  );
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <Card size="sm" className="gap-1 px-4">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-xl font-semibold tabular-nums">{value}</p>
      {sub && <p className="text-xs text-muted-foreground">{sub}</p>}
    </Card>
  );
}
