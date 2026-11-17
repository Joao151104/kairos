import { Bot, Clock, Coins, Filter } from "lucide-react";
import { useFunnel } from "../../api/hooks";
import type { VideoDetail } from "../../api/types";
import { formatDuration, formatInt, formatTime, formatUsd } from "../../lib/format";
import { FUNNEL_STAGES, rejectionLabel, STEP_LABEL } from "../../lib/labels";
import { BarList, Card, SectionTitle, Stat } from "../ui";

export function InsightsView({ video }: { video: VideoDetail }) {
  const report = useFunnel(video.id, true);
  if (report.isPending) return <div className="h-80 animate-pulse rounded-2xl bg-white/[.04]" />;
  if (report.isError) return <p className="text-sm text-red-300">{report.error.message}</p>;

  const { funnel, metrics, rejection_reasons } = report.data;
  const steps = Object.entries(metrics?.steps ?? {})
    .filter((entry): entry is [string, number] => entry[1] !== null)
    .map(([key, ms]) => ({ label: STEP_LABEL[key] ?? key, value: ms }));
  const totalMs = steps.reduce((acc, s) => acc + s.value, 0);
  const speed = video.duration_seconds && totalMs ? (video.duration_seconds * 1000) / totalMs : null;
  const llm = metrics?.llm;

  // Motivos com id ("redundant_with:<uuid>") já chegam agrupados; aqui junta os que viram o mesmo rótulo.
  const reasons = new Map<string, number>();
  for (const [key, count] of Object.entries(rejection_reasons)) {
    const label = rejectionLabel(key);
    reasons.set(label, (reasons.get(label) ?? 0) + count);
  }
  const reasonRows = [...reasons].map(([label, value]) => ({ label, value })).sort((a, b) => b.value - a.value);

  return (
    <div className="space-y-8">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat icon={<Clock className="size-3.5" />} label="Pregação" value={formatTime(video.duration_seconds)} />
        <Stat
          icon={<Filter className="size-3.5" />}
          label="Candidatos → cortes"
          value={funnel?.totalSegments !== undefined ? `${formatInt(funnel.totalSegments)} → ${funnel.finalClips ?? "?"}` : "—"}
        />
        <Stat
          icon={<Clock className="size-3.5" />}
          label="Processamento"
          value={totalMs ? formatDuration(totalMs) : "—"}
          sub={speed && speed > 1 ? `${speed.toFixed(1)}× mais rápido que o tempo real` : undefined}
        />
        <Stat
          icon={<Coins className="size-3.5" />}
          label="Custo do Claude"
          value={llm ? formatUsd(llm.cost_usd) : "—"}
          sub={llm ? `1 chamada · ${llm.backend === "api" ? "API" : "assinatura (CLI)"}` : undefined}
        />
      </div>

      {funnel && (
        <Card className="p-6">
          <SectionTitle>O funil</SectionTitle>
          <FunnelChart funnel={funnel} />
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {reasonRows.length > 0 && (
          <Card className="p-6">
            <SectionTitle>Por que os outros trechos saíram</SectionTitle>
            <BarList rows={reasonRows} format={formatInt} />
          </Card>
        )}
        {steps.length > 0 && (
          <Card className="p-6">
            <SectionTitle>Onde o tempo foi gasto</SectionTitle>
            <BarList rows={steps} format={formatDuration} />
          </Card>
        )}
      </div>

      {llm && (
        <Card className="flex items-start gap-4 p-6">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-brand/15 text-brand">
            <Bot className="size-5" />
          </span>
          <div className="text-sm">
            <p className="font-medium text-white">Uma chamada, comparando todos os finalistas</p>
            <p className="mt-1 text-zinc-400">
              Em vez de pontuar trecho por trecho (centenas de chamadas), o Claude recebe os {funnel?.sentToClaude ?? "?"}{" "}
              finalistas de uma vez e devolve o top {funnel?.finalClips ?? "?"} já ordenado, com título e justificativa.
            </p>
            <p className="mt-2 text-xs text-zinc-500">
              {llm.model}
              {llm.input_tokens ? ` · ${formatInt(llm.input_tokens)} tokens de entrada → ${formatInt(llm.output_tokens ?? 0)} de saída` : ""}
            </p>
          </div>
        </Card>
      )}
    </div>
  );
}

function FunnelChart({ funnel }: { funnel: NonNullable<VideoDetail["selection_funnel"]> }) {
  const stages = FUNNEL_STAGES.filter((s) => funnel[s.key] !== undefined);
  const max = Math.max(...stages.map((s) => funnel[s.key] ?? 0), 1);

  return (
    <div className="space-y-2">
      {stages.map((stage, i) => {
        const value = funnel[stage.key] ?? 0;
        const last = i === stages.length - 1;
        return (
          <div key={stage.key} className="grid grid-cols-[minmax(0,11rem)_1fr] items-center gap-4">
            <div className="text-right">
              <p className="text-sm text-zinc-300">{stage.label}</p>
              <p className="hidden text-xs text-zinc-600 sm:block">{stage.hint}</p>
            </div>
            <div className="flex items-center">
              <div
                className={`flex h-9 items-center justify-end rounded-lg px-3 text-sm font-semibold tabular-nums transition-[width] duration-700 ${
                  last ? "bg-brand text-brand-ink" : "bg-white/[.08] text-white"
                }`}
                style={{ width: `max(3.5rem, ${(value / max) * 100}%)` }}
              >
                {formatInt(value)}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
