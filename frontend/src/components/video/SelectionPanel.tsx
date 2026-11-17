import { Check, Sparkles, TriangleAlert } from "lucide-react";
import { useSelectClips } from "../../api/hooks";
import type { Job, Segment, VideoDetail } from "../../api/types";
import { formatInt } from "../../lib/format";
import { LIVE_STAGES, liveStageStates, type Phase } from "../../lib/pipeline";
import { useToast } from "../Toaster";
import { Button, Card, cx, Progress } from "../ui";

export function SelectionPanel({
  video,
  phase,
  segments,
  scoreJob,
}: {
  video: VideoDetail;
  phase: Phase;
  segments: Segment[];
  scoreJob?: Job;
}) {
  if (phase === "selecting") return <LiveFunnel segments={segments} />;
  return <SelectCta video={video} segments={segments} failedJob={scoreJob?.status === "failed" ? scoreJob : undefined} />;
}

function SelectCta({ video, segments, failedJob }: { video: VideoDetail; segments: Segment[]; failedJob?: Job }) {
  const select = useSelectClips(video.id);
  const toast = useToast();
  const resumed = segments.some((s) => s.status !== "pending_scoring");

  return (
    <Card className="relative overflow-hidden">
      <div className="pointer-events-none absolute -right-24 -top-24 size-72 rounded-full bg-brand/10 blur-3xl" />
      <div className="relative flex flex-col gap-6 p-6 sm:p-8 md:flex-row md:items-center md:justify-between">
        <div className="max-w-xl">
          <p className="text-sm text-zinc-500">Etapa 2 de 3</p>
          <h2 className="mt-1 text-xl font-semibold text-white">
            {resumed ? "A seleção foi interrompida" : "Transcrição pronta. Hora de escolher os cortes."}
          </h2>
          <p className="mt-2 text-sm text-zinc-400">
            O Kairos divide a pregação em centenas de janelas, descarta as fracas com regras locais, remove trechos
            repetidos e manda só os finalistas para o Claude comparar — numa única chamada.
          </p>
          {failedJob?.error && (
            <p className="mt-3 flex items-start gap-2 text-sm text-red-300">
              <TriangleAlert className="mt-0.5 size-4 shrink-0" /> Última tentativa falhou: {failedJob.error}
            </p>
          )}
        </div>
        <Button
          variant="primary"
          size="lg"
          loading={select.isPending}
          icon={<Sparkles className="size-5" />}
          onClick={() =>
            select.mutate(
              { needsSegments: segments.length === 0 },
              { onError: (err) => toast.error(`Não foi possível iniciar a seleção: ${err.message}`) },
            )
          }
        >
          {resumed || failedJob ? "Retomar seleção" : "Encontrar os melhores momentos"}
        </Button>
      </div>
    </Card>
  );
}

function LiveFunnel({ segments }: { segments: Segment[] }) {
  const states = liveStageStates(segments);
  const total = segments.length;
  const survivors = total - segments.filter((s) => s.status === "filtered_out").length;
  const finalists = segments.filter((s) => s.status === "sent_to_claude" || s.status === "selected").length;
  const details = [
    states[0] === "done" ? `${formatInt(survivors)} de ${formatInt(total)} passaram` : `${formatInt(total)} janelas`,
    states[1] === "done" ? "heurísticas + energia do áudio" : "",
    states[2] === "done" ? `${finalists} finalistas` : "",
    states[3] === "running" ? "comparando os finalistas…" : "",
  ];

  return (
    <Card className="p-6 sm:p-8">
      <p className="text-sm text-zinc-500">Etapa 2 de 3</p>
      <h2 className="mt-1 text-xl font-semibold text-white">Escolhendo os melhores momentos…</h2>
      <div className="mt-6 grid gap-3 sm:grid-cols-4">
        {LIVE_STAGES.map((label, i) => (
          <div
            key={label}
            className={cx(
              "rounded-xl p-4 ring-1 transition",
              states[i] === "running" ? "bg-brand/[.06] ring-brand/30" : "bg-white/[.02] ring-white/[.06]",
            )}
          >
            <div className="flex items-center gap-2 text-sm font-medium">
              <span
                className={cx(
                  "grid size-5 place-items-center rounded-full text-[11px]",
                  states[i] === "done" ? "bg-brand text-brand-ink" : "bg-white/[.08] text-zinc-400",
                )}
              >
                {states[i] === "done" ? <Check className="size-3" strokeWidth={3} /> : i + 1}
              </span>
              <span className={states[i] === "pending" ? "text-zinc-500" : "text-white"}>{label}</span>
            </div>
            <Progress value={states[i] === "done" ? 1 : states[i] === "running" ? null : 0} className="mt-3" />
            <p className="mt-2 h-4 text-xs text-zinc-500">{details[i]}</p>
          </div>
        ))}
      </div>
    </Card>
  );
}
