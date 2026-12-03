import { Check, Circle, ListFilter, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { useSelectClips } from "../../api/hooks";
import type { Job, Segment, VideoDetail } from "../../api/types";
import { formatInt } from "../../lib/format";
import { LIVE_STAGES, liveStageStates, type Phase } from "../../lib/pipeline";
import { Spinner } from "../common";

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
  const resumed = segments.some((s) => s.status !== "pending_scoring");

  return (
    <Card className="gap-4 px-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="max-w-xl space-y-1">
        <p className="font-medium">{resumed ? "A seleção foi interrompida" : "Transcrição concluída"}</p>
        <p className="text-muted-foreground">
          A pregação é dividida em janelas de 45 a 75 s. Regras locais descartam as fracas e as repetidas, e o Claude
          compara as 30 finalistas numa única chamada.
        </p>
        {failedJob?.error && (
          <p className="flex items-start gap-2 pt-1 text-destructive">
            <TriangleAlert className="mt-0.5 size-4 shrink-0" /> Última tentativa falhou: {failedJob.error}
          </p>
        )}
      </div>
      <Button
        size="lg"
        disabled={select.isPending}
        onClick={() =>
          select.mutate(
            { needsSegments: segments.length === 0 },
            { onError: (err) => toast.error(`Não foi possível iniciar a seleção: ${err.message}`) },
          )
        }
      >
        {select.isPending ? <Spinner /> : <ListFilter />}
        {resumed || failedJob ? "Retomar seleção" : "Escolher os cortes"}
      </Button>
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
    states[1] === "done" ? "texto + energia do áudio" : "",
    states[2] === "done" ? `${finalists} finalistas` : "",
    states[3] === "running" ? "comparando os finalistas" : "",
  ];

  return (
    <Card>
      <CardHeader>
        <CardTitle>Escolhendo os cortes</CardTitle>
        <CardDescription>Leva de 1 a 3 minutos. A maior parte é a resposta do Claude.</CardDescription>
      </CardHeader>
      <CardContent>
        <ol className="divide-y rounded-lg border">
          {LIVE_STAGES.map((label, i) => (
            <li key={label} className="flex items-center gap-3 px-3 py-2.5">
              {states[i] === "done" ? (
                <Check className="size-4 text-primary" />
              ) : states[i] === "running" ? (
                <Spinner className="text-primary" />
              ) : (
                <Circle className="size-4 text-muted-foreground" />
              )}
              <span className={cn("flex-1", states[i] === "pending" && "text-muted-foreground")}>{label}</span>
              <span className="text-xs tabular-nums text-muted-foreground">{details[i]}</span>
            </li>
          ))}
        </ol>
      </CardContent>
    </Card>
  );
}
