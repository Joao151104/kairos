import { Captions, Download, FileText, MonitorPlay, Play, RotateCcw, Scissors, Smartphone } from "lucide-react";
import { useEffect, useRef } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { apiUrl } from "../../api/client";
import { useNudgeSegment, useRenderClip } from "../../api/hooks";
import type { Job, Segment, VideoDetail } from "../../api/types";
import { formatTime } from "../../lib/format";
import { BREAKDOWN_LABEL } from "../../lib/labels";
import { RENDER_VARIANTS, renderJobFor, type RenderVariant } from "../../lib/pipeline";
import { BarList, ProgressBar, Spinner } from "../common";

export function ClipStudio({ video, clip, jobs }: { video: VideoDetail; clip: Segment; jobs: Job[] }) {
  const playerRef = useRef<HTMLVideoElement>(null);
  const endRef = useRef(clip.end_time);
  endRef.current = clip.end_time;

  useEffect(() => {
    const el = playerRef.current;
    if (!el) return;
    const seek = () => {
      el.currentTime = clip.start_time;
    };
    if (el.readyState >= 1) seek();
    else el.addEventListener("loadedmetadata", seek, { once: true });
  }, [clip.start_time]);

  const playClip = (from = clip.start_time) => {
    const el = playerRef.current;
    if (!el) return;
    el.currentTime = from;
    void el.play();
  };

  const breakdown = Object.entries(clip.local_score_breakdown ?? {})
    .filter(([key]) => key in BREAKDOWN_LABEL)
    .map(([key, value]) => ({ label: BREAKDOWN_LABEL[key], value: Number(value) || 0 }));

  return (
    <section className="grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
      <div className="space-y-4">
        <div className="overflow-hidden rounded-lg border bg-black">
          <video
            ref={playerRef}
            src={apiUrl(`/videos/${video.id}/file`)}
            controls
            preload="metadata"
            className="aspect-video w-full"
            onTimeUpdate={(e) => {
              if (e.currentTarget.currentTime >= endRef.current && !e.currentTarget.paused) e.currentTarget.pause();
            }}
          />
        </div>
        <TrimControls video={video} clip={clip} onPreview={playClip} />
      </div>

      <div className="space-y-4">
        <div>
          <p className="text-xs text-muted-foreground">
            Corte #{clip.claude_rank}
            {clip.claude_score !== null && ` · nota ${clip.claude_score.toFixed(1)} de 10`}
          </p>
          <h2 className="mt-1 text-lg font-semibold [text-wrap:balance]">{clip.claude_title || formatTime(clip.start_time)}</h2>
          {clip.claude_reason && <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{clip.claude_reason}</p>}
        </div>

        <ExportPanel video={video} clip={clip} jobs={jobs} />

        {breakdown.length > 0 && (
          <Card size="sm">
            <CardHeader className="flex items-baseline justify-between">
              <CardTitle>Pontuação local</CardTitle>
              {clip.local_score !== null && (
                <span className="text-xs tabular-nums text-muted-foreground">total {clip.local_score.toFixed(2)}</span>
              )}
            </CardHeader>
            <CardContent>
              <BarList rows={breakdown} format={(v) => v.toFixed(2)} />
            </CardContent>
          </Card>
        )}

        <details className="group rounded-lg border p-3 text-sm">
          <summary className="cursor-pointer list-none font-medium group-open:mb-2">Texto do trecho</summary>
          <p className="leading-relaxed text-muted-foreground">{clip.text}</p>
        </details>
      </div>
    </section>
  );
}

function TrimControls({
  video,
  clip,
  onPreview,
}: {
  video: VideoDetail;
  clip: Segment;
  onPreview: (from?: number) => void;
}) {
  const nudge = useNudgeSegment(video.id);

  const move = (field: "start" | "end", delta: number) => {
    const start = field === "start" ? Math.max(0, clip.start_time + delta) : clip.start_time;
    const end = field === "end" ? Math.max(0, clip.end_time + delta) : clip.end_time;
    if (end - start < 5) return;
    nudge.mutate(
      { segment: clip, start, end },
      { onError: (err) => toast.error(`Não foi possível ajustar: ${err.message}`) },
    );
  };

  const row = (field: "start" | "end", label: string, value: number) => (
    <div className="flex items-center justify-between gap-3">
      <span className="w-10 text-xs text-muted-foreground">{label}</span>
      <div className="flex items-center gap-1">
        {[-5, -1].map((d) => (
          <NudgeButton key={d} delta={d} disabled={nudge.isPending} onClick={() => move(field, d)} />
        ))}
        <span className="w-16 text-center font-mono text-sm tabular-nums">{formatTime(value)}</span>
        {[1, 5].map((d) => (
          <NudgeButton key={d} delta={d} disabled={nudge.isPending} onClick={() => move(field, d)} />
        ))}
      </div>
    </div>
  );

  return (
    <Card size="sm" className="gap-3 px-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="space-y-2">
        {row("start", "Início", clip.start_time)}
        {row("end", "Fim", clip.end_time)}
      </div>
      <div className="flex items-center gap-3 sm:flex-col sm:items-end">
        <span className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <Scissors className="size-4" /> {Math.round(clip.end_time - clip.start_time)} s
        </span>
        <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={() => onPreview()}>
            <Play /> Tocar trecho
          </Button>
          <Button size="sm" variant="ghost" onClick={() => onPreview(Math.max(clip.start_time, clip.end_time - 5))}>
            Ouvir o final
          </Button>
        </div>
      </div>
    </Card>
  );
}

function NudgeButton({ delta, disabled, onClick }: { delta: number; disabled: boolean; onClick: () => void }) {
  return (
    <Button variant="outline" size="xs" disabled={disabled} onClick={onClick} className="tabular-nums">
      {delta > 0 ? `+${delta}` : `−${Math.abs(delta)}`}s
    </Button>
  );
}

const VARIANT_ICON = { reels: Smartphone, original_subs: MonitorPlay } as const;

function ExportPanel({ video, clip, jobs }: { video: VideoDetail; clip: Segment; jobs: Job[] }) {
  const render = useRenderClip(video.id);
  // evita o navegador reaproveitar o download de antes do ajuste
  const bust = `?t=${clip.start_time}-${clip.end_time}`;

  const start = (variant: RenderVariant) =>
    render.mutate(
      { segment: clip, variant },
      { onError: (err) => toast.error(`Não foi possível gerar o vídeo: ${err.message}`) },
    );

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Exportar</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {RENDER_VARIANTS.map((variant) => {
          const Icon = VARIANT_ICON[variant.id];
          const job = renderJobFor(jobs, clip, variant);
          return (
            <div key={variant.id} className="rounded-md border p-2.5">
              <div className="flex items-center gap-3">
                <Icon className="size-4 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{variant.label}</p>
                  <p className="truncate text-xs text-muted-foreground">{variant.description}</p>
                </div>
                <RenderAction job={job} onStart={() => start(variant)} starting={render.isPending} />
              </div>
              {job?.status === "running" && <ProgressBar value={job.progress ?? 0} className="mt-2.5" />}
              {job?.status === "failed" && <p className="mt-2 text-xs text-destructive">{job.error ?? "Falhou."}</p>}
            </div>
          );
        })}
        <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 text-xs">
          <a
            className="inline-flex items-center gap-1.5 text-muted-foreground transition-colors hover:text-foreground"
          href={apiUrl(`/videos/${video.id}/segments/${clip.id}/clip${bust}`)}
          download
        >
          <FileText className="size-3.5" /> Original sem legenda (.mp4)
          </a>
          <a
            className="inline-flex items-center gap-1.5 text-muted-foreground transition-colors hover:text-foreground"
          href={apiUrl(`/videos/${video.id}/segments/${clip.id}/subtitle.srt${bust}`)}
          download
        >
          <Captions className="size-3.5" /> Legenda (.srt)
          </a>
        </div>
      </CardContent>
    </Card>
  );
}

function RenderAction({ job, onStart, starting }: { job?: Job; onStart: () => void; starting: boolean }) {
  if (!job) {
    return (
      <Button size="sm" disabled={starting} onClick={onStart}>
        {starting && <Spinner />}
        Gerar
      </Button>
    );
  }
  switch (job.status) {
    case "queued":
      return (
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <Spinner className="size-3.5" /> Na fila
        </span>
      );
    case "running":
      return (
        <span className="text-xs tabular-nums text-muted-foreground">{Math.round((job.progress ?? 0) * 100)}%</span>
      );
    case "succeeded":
      return (
        <div className="flex items-center gap-1">
          <Tooltip>
            <TooltipTrigger asChild>
              <Button size="icon-sm" variant="ghost" disabled={starting} onClick={onStart} aria-label="Gerar de novo">
                {starting ? <Spinner /> : <RotateCcw />}
              </Button>
            </TooltipTrigger>
            <TooltipContent>Gerar de novo com a configuração atual</TooltipContent>
          </Tooltip>
          <Button asChild size="sm" variant="outline">
            <a href={apiUrl(job.download_url ?? "")} download>
              <Download /> Baixar
            </a>
          </Button>
        </div>
      );
    case "failed":
      return (
        <Button size="sm" variant="outline" disabled={starting} onClick={onStart}>
          {starting ? <Spinner /> : <RotateCcw />} Tentar de novo
        </Button>
      );
  }
}
