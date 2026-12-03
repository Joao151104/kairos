import { ChevronRight, RotateCcw, TriangleAlert } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ApiError } from "../api/client";
import { useAutoDownload, useJobs, useRetryIngest, useSegments, useVideo, useVideoEvents } from "../api/hooks";
import type { VideoDetail } from "../api/types";
import { Spinner, StatusBadge } from "../components/common";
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

  if (video.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-80" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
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
  const setTab = (next: string) =>
    setParams(
      (prev) => {
        prev.set("tab", next);
        return prev;
      },
      { replace: true },
    );

  return (
    <div className="space-y-6">
      <Header video={video} phase={phase} />
      <PipelineSteps phase={phase} />

      {phase === "processing" && <ProcessingPanel video={video} />}
      {phase === "failed" && <IngestFailed video={video} />}
      {(phase === "ready" || phase === "pending" || phase === "selecting") && (
        <SelectionPanel video={video} phase={phase} segments={segments} scoreJob={scoreJob} />
      )}

      {tab && (
        <Tabs value={tab} onValueChange={setTab} className="gap-6">
          <TabsList variant="line" className="w-full justify-start border-b">
            {tabs.map((t) => (
              <TabsTrigger key={t} value={t} className="flex-none px-3">
                {TAB_LABEL[t]}
              </TabsTrigger>
            ))}
          </TabsList>
          <TabsContent value="clips">
            <ClipsView video={video} segments={segments} jobs={jobs.data ?? []} />
          </TabsContent>
          <TabsContent value="insights">
            <InsightsView video={video} />
          </TabsContent>
          <TabsContent value="transcript">
            <TranscriptView video={video} />
          </TabsContent>
          <TabsContent value="candidates">
            <CandidatesView segments={segments} />
          </TabsContent>
        </Tabs>
      )}
    </div>
  );
}

function IngestFailed({ video }: { video: VideoDetail }) {
  const retry = useRetryIngest(video.id);
  return (
    <Card className="flex-row items-start gap-3 border-destructive/40 px-4">
      <TriangleAlert className="mt-0.5 size-4 shrink-0 text-destructive" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">A transcrição falhou</p>
        <p className="mt-1 break-words text-muted-foreground">{video.error_message ?? "Erro desconhecido."}</p>
      </div>
      <Button
        variant="outline"
        disabled={retry.isPending}
        onClick={() =>
          retry.mutate(undefined, { onError: (err) => toast.error(`Não foi possível reprocessar: ${err.message}`) })
        }
      >
        {retry.isPending ? <Spinner /> : <RotateCcw />}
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
    <div className="space-y-2">
      <nav className="flex items-center gap-1 text-sm text-muted-foreground">
        <Link to="/" className="transition-colors hover:text-foreground">
          Pregações
        </Link>
        <ChevronRight className="size-3.5" />
        <span className="truncate">{video.filename}</span>
      </nav>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="min-w-0 truncate text-xl font-semibold">{video.filename}</h1>
        <StatusBadge
          tone={
            phase === "failed" ? "danger" : phase === "done" ? "success" : phase === "ready" || phase === "pending" ? "neutral" : "running"
          }
        >
          {phase === "done"
            ? "Cortes prontos"
            : phase === "selecting"
              ? "Escolhendo cortes"
              : VIDEO_STATUS_LABEL[video.status]}
        </StatusBadge>
      </div>
      <p className="text-sm text-muted-foreground">{meta.join(" · ")}</p>
    </div>
  );
}
