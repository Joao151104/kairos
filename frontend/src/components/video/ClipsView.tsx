import { Play } from "lucide-react";
import { useMemo, useRef } from "react";
import { useSearchParams } from "react-router";
import { apiUrl } from "../../api/client";
import type { Job, Segment, VideoDetail } from "../../api/types";
import { formatTime } from "../../lib/format";
import { isFinalist } from "../../lib/pipeline";
import { cx, SectionTitle } from "../ui";
import { ClipStudio } from "./ClipStudio";

export function ClipsView({ video, segments, jobs }: { video: VideoDetail; segments: Segment[]; jobs: Job[] }) {
  const clips = useMemo(
    () =>
      segments
        .filter((s) => s.status === "selected")
        .sort((a, b) => (a.claude_rank ?? 99) - (b.claude_rank ?? 99)),
    [segments],
  );
  const finalists = useMemo(() => segments.filter(isFinalist), [segments]);

  const [params, setParams] = useSearchParams();
  const current = clips.find((c) => c.id === params.get("clip")) ?? clips[0];
  const select = (id: string) =>
    setParams(
      (prev) => {
        prev.set("clip", id);
        return prev;
      },
      { replace: true },
    );

  if (clips.length === 0) {
    return <p className="text-sm text-zinc-500">Nenhum trecho foi escolhido nesta pregação.</p>;
  }

  return (
    <div className="space-y-10">
      <section>
        <SectionTitle aside={<span className="text-xs text-zinc-600">passe o mouse para ver a prévia</span>}>
          Os {clips.length} melhores momentos
        </SectionTitle>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
          {clips.map((clip) => (
            <ClipCard
              key={clip.id}
              video={video}
              clip={clip}
              active={clip.id === current?.id}
              onSelect={() => select(clip.id)}
            />
          ))}
        </div>
      </section>

      {video.duration_seconds && (
        <SermonMap
          duration={video.duration_seconds}
          clips={clips}
          finalists={finalists}
          currentId={current?.id}
          onSelect={select}
        />
      )}

      {current && <ClipStudio key={current.id} video={video} clip={current} jobs={jobs} />}
    </div>
  );
}

/** Prévia vertical: o vídeo original em "object-cover" num quadro 9:16, com título
 * e ranking por cima — dá a ideia do Reels antes de renderizar. */
function ClipCard({
  video,
  clip,
  active,
  onSelect,
}: {
  video: VideoDetail;
  clip: Segment;
  active: boolean;
  onSelect: () => void;
}) {
  const ref = useRef<HTMLVideoElement>(null);

  const start = () => {
    const el = ref.current;
    if (!el) return;
    el.currentTime = clip.start_time;
    void el.play().catch(() => undefined);
  };
  const stop = () => {
    const el = ref.current;
    if (!el) return;
    el.pause();
    el.currentTime = clip.start_time;
  };

  return (
    <button
      type="button"
      onClick={onSelect}
      onMouseEnter={start}
      onMouseLeave={stop}
      className={cx(
        "group relative aspect-[9/16] overflow-hidden rounded-2xl bg-zinc-900 text-left ring-2 transition",
        active ? "ring-brand" : "ring-transparent hover:ring-white/20",
      )}
    >
      <video
        ref={ref}
        src={`${apiUrl(`/videos/${video.id}/file`)}#t=${clip.start_time}`}
        preload="metadata"
        muted
        playsInline
        onTimeUpdate={(e) => {
          if (e.currentTarget.currentTime >= clip.end_time) e.currentTarget.currentTime = clip.start_time;
        }}
        className="absolute inset-0 size-full object-cover"
      />
      <div className="absolute inset-0 bg-gradient-to-b from-black/60 via-transparent to-black/85" />
      <div className="absolute left-3 right-3 top-3 flex items-center justify-between">
        <span className="rounded-full bg-brand px-2 py-0.5 text-xs font-bold text-brand-ink">#{clip.claude_rank}</span>
        {clip.claude_score !== null && (
          <span className="rounded-full bg-black/50 px-2 py-0.5 text-xs font-medium tabular-nums text-white backdrop-blur">
            {clip.claude_score.toFixed(1)}
          </span>
        )}
      </div>
      <div className="absolute inset-x-3 bottom-3">
        <p className="text-sm font-extrabold uppercase leading-tight text-white drop-shadow [text-wrap:balance]">
          {clip.claude_title || "Sem título"}
        </p>
        <p className="mt-1.5 text-xs tabular-nums text-white/70">
          {formatTime(clip.start_time)} · {Math.round(clip.end_time - clip.start_time)}s
        </p>
      </div>
      <span className="absolute left-1/2 top-1/2 grid size-11 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full bg-black/40 text-white opacity-100 backdrop-blur transition group-hover:opacity-0">
        <Play className="size-5 translate-x-px fill-current" />
      </span>
    </button>
  );
}

/** Linha do tempo da pregação inteira: onde estão os cortes escolhidos e os
 * finalistas que o Claude deixou de fora. */
function SermonMap({
  duration,
  clips,
  finalists,
  currentId,
  onSelect,
}: {
  duration: number;
  clips: Segment[];
  finalists: Segment[];
  currentId?: string;
  onSelect: (id: string) => void;
}) {
  const pct = (t: number) => `${(t / duration) * 100}%`;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * duration);

  return (
    <section>
      <SectionTitle
        aside={
          <span className="flex items-center gap-4 text-xs text-zinc-500">
            <span className="flex items-center gap-1.5">
              <span className="size-2 rounded-sm bg-brand" /> escolhidos
            </span>
            <span className="flex items-center gap-1.5">
              <span className="size-2 rounded-sm bg-white/25" /> finalistas
            </span>
          </span>
        }
      >
        Mapa da pregação
      </SectionTitle>
      <div className="relative h-14 rounded-xl bg-white/[.03] ring-1 ring-white/[.06]">
        {finalists.map((s) => (
          <span
            key={s.id}
            className="absolute inset-y-4 rounded-sm bg-white/15"
            style={{ left: pct(s.start_time), width: pct(s.end_time - s.start_time) }}
          />
        ))}
        {clips.map((clip) => (
          <button
            key={clip.id}
            type="button"
            onClick={() => onSelect(clip.id)}
            title={clip.claude_title ?? undefined}
            className={cx(
              "absolute inset-y-2 grid min-w-6 place-items-center rounded-md text-[11px] font-bold transition",
              clip.id === currentId
                ? "z-10 bg-brand text-brand-ink shadow-[0_0_20px_rgba(255,212,0,.45)]"
                : "bg-brand/60 text-brand-ink hover:bg-brand/90",
            )}
            style={{ left: pct(clip.start_time), width: pct(clip.end_time - clip.start_time) }}
          >
            {clip.claude_rank}
          </button>
        ))}
      </div>
      <div className="relative mt-2 h-4 text-[11px] tabular-nums text-zinc-600">
        {ticks.map((t, i) => (
          <span
            key={t}
            className={cx("absolute", i === 0 ? "" : i === ticks.length - 1 ? "-translate-x-full" : "-translate-x-1/2")}
            style={{ left: pct(t) }}
          >
            {formatTime(t)}
          </span>
        ))}
      </div>
    </section>
  );
}
