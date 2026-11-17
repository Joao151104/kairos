import {
  Captions,
  Check,
  Download,
  FileText,
  LoaderCircle,
  MonitorPlay,
  Play,
  RotateCcw,
  Scissors,
  Smartphone,
} from "lucide-react";
import { useEffect, useRef } from "react";
import { apiUrl } from "../../api/client";
import { useNudgeSegment, useRenderClip } from "../../api/hooks";
import type { Job, Segment, VideoDetail } from "../../api/types";
import { formatTime } from "../../lib/format";
import { BREAKDOWN_LABEL } from "../../lib/labels";
import { RENDER_VARIANTS, renderJobFor, type RenderVariant } from "../../lib/pipeline";
import { useToast } from "../Toaster";
import { BarList, Button, Card, cx, Progress, SectionTitle } from "../ui";

export function ClipStudio({ video, clip, jobs }: { video: VideoDetail; clip: Segment; jobs: Job[] }) {
  const playerRef = useRef<HTMLVideoElement>(null);
  const endRef = useRef(clip.end_time);
  endRef.current = clip.end_time;

  // Posiciona o player no início do trecho (e de novo quando o início é ajustado).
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
        <div className="overflow-hidden rounded-2xl bg-black ring-1 ring-white/[.07]">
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

      <div className="space-y-6">
        <div>
          <div className="flex items-center gap-2 text-sm text-zinc-500">
            <span className="rounded-full bg-brand px-2 py-0.5 text-xs font-bold text-brand-ink">#{clip.claude_rank}</span>
            {clip.claude_score !== null && <span>nota {clip.claude_score.toFixed(1)} / 10 do Claude</span>}
          </div>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight text-white [text-wrap:balance]">
            {clip.claude_title || formatTime(clip.start_time)}
          </h2>
          {clip.claude_reason && (
            <blockquote className="mt-3 border-l-2 border-brand/60 pl-4 text-sm leading-relaxed text-zinc-400">
              {clip.claude_reason}
            </blockquote>
          )}
        </div>

        <ExportPanel video={video} clip={clip} jobs={jobs} />

        {breakdown.length > 0 && (
          <Card className="p-5">
            <SectionTitle
              aside={
                clip.local_score !== null && (
                  <span className="text-xs tabular-nums text-zinc-500">total {clip.local_score.toFixed(2)}</span>
                )
              }
            >
              Pontuação local
            </SectionTitle>
            <BarList rows={breakdown} format={(v) => v.toFixed(2)} />
          </Card>
        )}

        <details className="group rounded-2xl bg-zinc-900/70 p-5 ring-1 ring-white/[.07]">
          <summary className="cursor-pointer list-none text-sm font-semibold uppercase tracking-wider text-zinc-400 group-open:mb-3">
            Texto do trecho
          </summary>
          <p className="text-sm leading-relaxed text-zinc-300">{clip.text}</p>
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
  const toast = useToast();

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
      <span className="w-12 text-xs font-medium uppercase tracking-wider text-zinc-500">{label}</span>
      <div className="flex items-center gap-1">
        {[-5, -1].map((d) => (
          <NudgeButton key={d} delta={d} disabled={nudge.isPending} onClick={() => move(field, d)} />
        ))}
        <span className="w-20 text-center font-mono text-sm tabular-nums text-white">{formatTime(value)}</span>
        {[1, 5].map((d) => (
          <NudgeButton key={d} delta={d} disabled={nudge.isPending} onClick={() => move(field, d)} />
        ))}
      </div>
    </div>
  );

  return (
    <Card className="flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="space-y-2">
        {row("start", "Início", clip.start_time)}
        {row("end", "Fim", clip.end_time)}
      </div>
      <div className="flex items-center gap-3 sm:flex-col sm:items-end">
        <span className="flex items-center gap-1.5 text-sm text-zinc-400">
          <Scissors className="size-4" /> {Math.round(clip.end_time - clip.start_time)} s
        </span>
        <div className="flex gap-2">
          <Button size="sm" icon={<Play className="size-3.5 fill-current" />} onClick={() => onPreview()}>
            Tocar trecho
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
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="h-7 rounded-md bg-white/[.05] px-2 text-xs tabular-nums text-zinc-300 ring-1 ring-white/[.06] transition hover:bg-white/10 disabled:opacity-50"
    >
      {delta > 0 ? `+${delta}` : `−${Math.abs(delta)}`}s
    </button>
  );
}

const VARIANT_ICON = { reels: Smartphone, original_subs: MonitorPlay } as const;

function ExportPanel({ video, clip, jobs }: { video: VideoDetail; clip: Segment; jobs: Job[] }) {
  const render = useRenderClip(video.id);
  const toast = useToast();
  // Querystring só para o navegador não reaproveitar um download de antes do ajuste.
  const bust = `?t=${clip.start_time}-${clip.end_time}`;

  const start = (variant: RenderVariant) =>
    render.mutate(
      { segment: clip, variant },
      { onError: (err) => toast.error(`Não foi possível gerar o vídeo: ${err.message}`) },
    );

  return (
    <Card className="p-5">
      <SectionTitle>Exportar</SectionTitle>
      <div className="space-y-3">
        {RENDER_VARIANTS.map((variant) => {
          const Icon = VARIANT_ICON[variant.id];
          const job = renderJobFor(jobs, clip, variant);
          return (
            <div key={variant.id} className="rounded-xl bg-white/[.03] p-3.5 ring-1 ring-white/[.06]">
              <div className="flex items-center gap-3">
                <span
                  className={cx(
                    "grid size-9 shrink-0 place-items-center rounded-lg",
                    variant.id === "reels" ? "bg-brand/15 text-brand" : "bg-white/[.06] text-zinc-300",
                  )}
                >
                  <Icon className="size-4" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-white">{variant.label}</p>
                  <p className="truncate text-xs text-zinc-500">{variant.description}</p>
                </div>
                <RenderAction job={job} onStart={() => start(variant)} starting={render.isPending} />
              </div>
              {job?.status === "running" && <Progress value={job.progress ?? 0} className="mt-3" />}
              {job?.status === "failed" && <p className="mt-2 text-xs text-red-300">{job.error ?? "Falhou."}</p>}
            </div>
          );
        })}
      </div>
      <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-xs">
        <a
          className="inline-flex items-center gap-1.5 text-zinc-400 transition hover:text-white"
          href={apiUrl(`/videos/${video.id}/segments/${clip.id}/clip${bust}`)}
          download
        >
          <FileText className="size-3.5" /> Original sem legenda (.mp4)
        </a>
        <a
          className="inline-flex items-center gap-1.5 text-zinc-400 transition hover:text-white"
          href={apiUrl(`/videos/${video.id}/segments/${clip.id}/subtitle.srt${bust}`)}
          download
        >
          <Captions className="size-3.5" /> Legenda (.srt)
        </a>
      </div>
    </Card>
  );
}

function RenderAction({ job, onStart, starting }: { job?: Job; onStart: () => void; starting: boolean }) {
  if (!job) {
    return (
      <Button size="sm" variant="primary" loading={starting} onClick={onStart}>
        Gerar
      </Button>
    );
  }
  switch (job.status) {
    case "queued":
      return (
        <span className="flex items-center gap-1.5 text-xs text-zinc-400">
          <LoaderCircle className="size-3.5 animate-spin" /> Na fila
        </span>
      );
    case "running":
      return (
        <span className="text-xs tabular-nums text-zinc-300">{Math.round((job.progress ?? 0) * 100)}%</span>
      );
    case "succeeded":
      return (
        <a
          href={apiUrl(job.download_url ?? "")}
          download
          className="inline-flex h-8 items-center gap-1.5 rounded-xl bg-emerald-400/15 px-3 text-xs font-medium text-emerald-300 ring-1 ring-emerald-400/30 transition hover:bg-emerald-400/25"
        >
          <Check className="size-3.5" /> Baixar <Download className="size-3.5" />
        </a>
      );
    case "failed":
      return (
        <Button size="sm" icon={<RotateCcw className="size-3.5" />} loading={starting} onClick={onStart}>
          Tentar de novo
        </Button>
      );
  }
}
