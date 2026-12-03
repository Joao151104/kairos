import { useMemo, useRef } from "react";
import { useSearchParams } from "react-router";
import { apiUrl } from "../../api/client";
import type { Job, Segment, VideoDetail } from "../../api/types";
import { formatTime } from "../../lib/format";
import { isFinalist } from "../../lib/pipeline";
import { cn } from "@/lib/utils";
import { SectionHeading } from "../common";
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
    return <p className="text-sm text-muted-foreground">Nenhum trecho foi escolhido nesta pregação.</p>;
  }

  return (
    <div className="space-y-8">
      <section>
        <SectionHeading aside="passe o mouse para ver a prévia">{clips.length} cortes escolhidos</SectionHeading>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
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

// prévia do Reels: o vídeo original em object-cover num quadro 9:16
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
      className={cn(
        "group relative aspect-[9/16] overflow-hidden rounded-lg bg-muted text-left outline-2 -outline-offset-2 transition",
        active ? "outline-primary" : "outline-transparent hover:outline-foreground/20",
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
      <div className="absolute inset-x-0 bottom-0 h-1/2 bg-gradient-to-t from-black/90 to-transparent" />
      <div className="absolute left-2 top-2 flex items-center gap-1 rounded-md bg-black/70 px-1.5 py-0.5 text-xs tabular-nums text-white">
        <span className="font-medium">#{clip.claude_rank}</span>
        {clip.claude_score !== null && <span className="text-white/60">· {clip.claude_score.toFixed(1)}</span>}
      </div>
      <div className="absolute inset-x-2.5 bottom-2.5">
        <p className="text-sm font-medium leading-snug text-white [text-wrap:balance]">{clip.claude_title || "Sem título"}</p>
        <p className="mt-1 text-xs tabular-nums text-white/60">
          {formatTime(clip.start_time)} · {Math.round(clip.end_time - clip.start_time)}s
        </p>
      </div>
    </button>
  );
}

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
      <SectionHeading
        aside={
          <span className="flex items-center gap-4">
            <span className="flex items-center gap-1.5">
              <span className="size-2 rounded-sm bg-primary" /> escolhidos
            </span>
            <span className="flex items-center gap-1.5">
              <span className="size-2 rounded-sm bg-foreground/25" /> finalistas
            </span>
          </span>
        }
      >
        Onde estão na pregação
      </SectionHeading>
      <div className="relative h-12 rounded-lg border bg-card">
        {finalists.map((s) => (
          <span
            key={s.id}
            className="absolute inset-y-4 rounded-sm bg-foreground/15"
            style={{ left: pct(s.start_time), width: pct(s.end_time - s.start_time) }}
          />
        ))}
        {clips.map((clip) => (
          <button
            key={clip.id}
            type="button"
            onClick={() => onSelect(clip.id)}
            title={clip.claude_title ?? undefined}
            className={cn(
              "absolute inset-y-2 grid min-w-6 place-items-center rounded text-[11px] font-medium text-primary-foreground transition-colors",
              clip.id === currentId ? "z-10 bg-primary" : "bg-primary/50 hover:bg-primary/80",
            )}
            style={{ left: pct(clip.start_time), width: pct(clip.end_time - clip.start_time) }}
          >
            {clip.claude_rank}
          </button>
        ))}
      </div>
      <div className="relative mt-1.5 h-4 text-[11px] tabular-nums text-muted-foreground">
        {ticks.map((t, i) => (
          <span
            key={t}
            className={cn("absolute", i === 0 ? "" : i === ticks.length - 1 ? "-translate-x-full" : "-translate-x-1/2")}
            style={{ left: pct(t) }}
          >
            {formatTime(t)}
          </span>
        ))}
      </div>
    </section>
  );
}
