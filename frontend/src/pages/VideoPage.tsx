import { ArrowLeft, RotateCcw, TriangleAlert } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router";
import { ApiError } from "../api/client";
import { useAutoDownload, useJobs, useRetryIngest, useSegments, useVideo, useVideoEvents } from "../api/hooks";
import type { VideoDetail } from "../api/types";
import { useToast } from "../components/Toaster";
import { Badge, Button, Card, cx } from "../components/ui";
import { CandidatesView } from "../components/video/CandidatesView";
import { ClipsView } from "../components/video/ClipsView";
import { InsightsView } from "../components/video/InsightsView";
import { PipelineSteps } from "../components/video/PipelineSteps";
import { ProcessingPanel } from "../components/video/ProcessingPanel";
import { SelectionPanel } from "../components/video/SelectionPanel";
import { TranscriptView } from "../components/video/TranscriptView";
import { formatDate, formatTime } from "../lib/format";
import { VIDEO_STATUS_LABEL } from "../lib/labels";
import { derivePhase, latestJob, type Phase } from "../lib/pipeline";
import { NotFoundPage } from "./NotFoundPage";

type Tab = "clips" | "insights" | "transcript" | "candidates";

const TAB_LABEL: Record<Tab, string> = {
  clips: "Cortes",
  insights: "Como foram escolhidos",
  transcript: "Transcrição",
  candidates: "Todos os trechos",
};

export function VideoPage() {
  const { videoId = "" } = useParams();
  const live = useVideoEvents(videoId);
  const video = useVideo(videoId, { live });

  if (video.isPending) return <div className="h-96 animate-pulse rounded-2xl bg-white/[.04]" />;
  if (video.isError) {
    const notFound = video.error instanceof ApiError && video.error.status === 404;
    return <NotFoundPage message={notFound ? "Esse vídeo não existe mais." : video.error.message} />;
  }
  return <Workspace video={video.data} live={live} />;
}

function Workspace({ video, live }: { video: VideoDetail; live: boolean }) {
  const transcribed = video.status === "transcribed";
  const jobs = useJobs(video.id, { live });
  const scoreJob = latestJob(jobs.data ?? [], "score");
  const segmentsQuery = useSegments(video.id, {
    enabled: transcribed,
    poll: scoreJob?.status === "queued" || scoreJob?.status === "running",
  });
  const segments = segmentsQuery.data ?? [];
  const phase = derivePhase(video, segments, scoreJob);
  useAutoDownload(jobs.data);

  const tabs: Tab[] = [];
  if (phase === "done") tabs.push("clips");
  if (phase === "done" && video.selection_funnel) tabs.push("insights");
  if (transcribed) tabs.push("transcript");
  if (segments.length > 0) tabs.push("candidates");

  const [params, setParams] = useSearchParams();
  const requested = params.get("tab") as Tab | null;
  const tab: Tab | undefined = requested && tabs.includes(requested) ? requested : tabs[0];
  const setTab = (next: Tab) =>
    setParams(
      (prev) => {
        prev.set("tab", next);
        return prev;
      },
      { replace: true },
    );

  return (
    <div className="space-y-8">
      <Header video={video} phase={phase} />
      <PipelineSteps video={video} phase={phase} />

      {phase === "processing" && <ProcessingPanel video={video} />}
      {phase === "failed" && <IngestFailed video={video} />}
      {(phase === "ready" || phase === "pending" || phase === "selecting") && (
        <SelectionPanel video={video} phase={phase} segments={segments} scoreJob={scoreJob} />
      )}

      {tab && (
        <section>
          <nav className="mb-6 flex gap-1 overflow-x-auto border-b border-white/[.06]" role="tablist">
            {tabs.map((t) => (
              <button
                key={t}
                type="button"
                role="tab"
                aria-selected={t === tab}
                onClick={() => setTab(t)}
                className={cx(
                  "-mb-px whitespace-nowrap border-b-2 px-4 py-3 text-sm font-medium transition",
                  t === tab ? "border-brand text-white" : "border-transparent text-zinc-500 hover:text-zinc-300",
                )}
              >
                {TAB_LABEL[t]}
              </button>
            ))}
          </nav>
          {tab === "clips" && <ClipsView video={video} segments={segments} jobs={jobs.data ?? []} />}
          {tab === "insights" && <InsightsView video={video} />}
          {tab === "transcript" && <TranscriptView video={video} />}
          {tab === "candidates" && <CandidatesView segments={segments} />}
        </section>
      )}
    </div>
  );
}

function IngestFailed({ video }: { video: VideoDetail }) {
  const retry = useRetryIngest(video.id);
  const toast = useToast();
  return (
    <Card className="flex flex-col gap-4 p-5 ring-red-400/30 sm:flex-row sm:items-center">
      <TriangleAlert className="size-5 shrink-0 text-red-400" />
      <div className="min-w-0 flex-1">
        <p className="font-medium text-white">A transcrição falhou</p>
        <p className="mt-1 break-words text-sm text-zinc-400">{video.error_message ?? "Erro desconhecido."}</p>
      </div>
      <Button
        icon={<RotateCcw className="size-4" />}
        loading={retry.isPending}
        onClick={() =>
          retry.mutate(undefined, { onError: (err) => toast.error(`Não foi possível reprocessar: ${err.message}`) })
        }
      >
        Tentar de novo
      </Button>
    </Card>
  );
}

function Header({ video, phase }: { video: VideoDetail; phase: Phase }) {
  const meta = [
    video.duration_seconds ? formatTime(video.duration_seconds) : null,
    video.width && video.height ? `${video.width}×${video.height}` : null,
    formatDate(video.created_at),
  ].filter(Boolean);

  return (
    <div>
      <Link to="/" className="inline-flex items-center gap-1.5 text-sm text-zinc-500 transition hover:text-zinc-300">
        <ArrowLeft className="size-4" /> Biblioteca
      </Link>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <h1 className="min-w-0 truncate text-2xl font-semibold tracking-tight text-white sm:text-3xl">
          {video.filename}
        </h1>
        <Badge
          tone={phase === "failed" ? "danger" : phase === "done" ? "success" : "info"}
          pulse={phase === "processing" || phase === "selecting"}
        >
          {phase === "done"
            ? "Cortes prontos"
            : phase === "selecting"
              ? "Escolhendo cortes"
              : VIDEO_STATUS_LABEL[video.status]}
        </Badge>
      </div>
      <p className="mt-1.5 text-sm text-zinc-500">{meta.join(" · ")}</p>
    </div>
  );
}
