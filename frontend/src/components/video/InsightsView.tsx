import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useFunnel } from "../../api/hooks";
import type { VideoDetail } from "../../api/types";
import { formatDuration, formatInt, formatTime, formatUsd } from "../../lib/format";
import { FUNNEL_STAGES, rejectionLabel, STEP_LABEL } from "../../lib/labels";
import { BarList, Stat } from "../common";

export function InsightsView({ video }: { video: VideoDetail }) {
  const report = useFunnel(video.id, true);
  if (report.isPending) return <Skeleton className="h-80 w-full" />;
  if (report.isError) return <p className="text-sm text-destructive">{report.error.message}</p>;

  const { funnel, metrics, rejection_reasons } = report.data;
  const steps = Object.entries(metrics?.steps ?? {})
    .filter((entry): entry is [string, number] => entry[1] !== null)
    .map(([key, ms]) => ({ label: STEP_LABEL[key] ?? key, value: ms }));
  const totalMs = steps.reduce((acc, s) => acc + s.value, 0);
  const speed = video.duration_seconds && totalMs ? (video.duration_seconds * 1000) / totalMs : null;
  const llm = metrics?.llm;

  // junta motivos diferentes que viram o mesmo rótulo
  const reasons = new Map<string, number>();
  for (const [key, count] of Object.entries(rejection_reasons)) {
    const label = rejectionLabel(key);
    reasons.set(label, (reasons.get(label) ?? 0) + count);
  }
  const reasonRows = [...reasons].map(([label, value]) => ({ label, value })).sort((a, b) => b.value - a.value);

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Duração da pregação" value={formatTime(video.duration_seconds)} />
        <Stat
          label="Trechos analisados"
          value={funnel?.totalSegments !== undefined ? formatInt(funnel.totalSegments) : "—"}
          sub={funnel?.finalClips ? `${funnel.finalClips} escolhidos` : undefined}
        />
        <Stat
          label="Tempo de processamento"
          value={totalMs ? formatDuration(totalMs) : "—"}
          sub={speed && speed > 1 ? `${speed.toFixed(1)}× o tempo real` : undefined}
        />
        <Stat
          label="Custo do Claude"
          value={llm ? formatUsd(llm.cost_usd) : "—"}
          sub={llm ? `1 chamada, ${llm.backend === "api" ? "API" : "assinatura"}` : undefined}
        />
      </div>

      {funnel && (
        <Card>
          <CardHeader>
            <CardTitle>Funil</CardTitle>
          </CardHeader>
          <CardContent>
            <FunnelChart funnel={funnel} />
          </CardContent>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {reasonRows.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Por que os outros trechos saíram</CardTitle>
            </CardHeader>
            <CardContent>
              <BarList rows={reasonRows} format={formatInt} />
            </CardContent>
          </Card>
        )}
        {steps.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Tempo por etapa</CardTitle>
            </CardHeader>
            <CardContent>
              <BarList rows={steps} format={formatDuration} />
            </CardContent>
          </Card>
        )}
      </div>

      {llm && (
        <p className="text-xs text-muted-foreground">
          {llm.model} · {funnel?.sentToClaude ?? "?"} finalistas comparados numa chamada
          {llm.output_tokens ? ` · ${formatInt(llm.output_tokens)} tokens de saída` : ""}
        </p>
      )}
    </div>
  );
}

function FunnelChart({ funnel }: { funnel: NonNullable<VideoDetail["selection_funnel"]> }) {
  const stages = FUNNEL_STAGES.filter((s) => funnel[s.key] !== undefined);
  const max = Math.max(...stages.map((s) => funnel[s.key] ?? 0), 1);

  return (
    <div className="space-y-1.5">
      {stages.map((stage, i) => {
        const value = funnel[stage.key] ?? 0;
        const last = i === stages.length - 1;
        return (
          <div key={stage.key} className="grid grid-cols-[minmax(0,12rem)_1fr] items-center gap-4">
            <div>
              <p>{stage.label}</p>
              <p className="hidden text-xs text-muted-foreground sm:block">{stage.hint}</p>
            </div>
            <div
              className={`flex h-7 items-center justify-end rounded-md px-2 text-xs font-medium tabular-nums ${
                last ? "bg-primary text-primary-foreground" : "bg-foreground/10"
              }`}
              style={{ width: `max(3rem, ${(value / max) * 100}%)` }}
            >
              {formatInt(value)}
            </div>
          </div>
        );
      })}
    </div>
  );
}
