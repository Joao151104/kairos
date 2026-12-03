import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { VideoDetail } from "../../api/types";
import { formatTime } from "../../lib/format";
import { ProgressBar } from "../common";

const STAGE_LABEL: Record<string, string> = {
  uploaded: "Na fila",
  preprocessing: "Extraindo o áudio",
  transcribing: "Transcrevendo",
};

export function ProcessingPanel({ video }: { video: VideoDetail }) {
  const progress = video.status === "transcribing" ? video.transcription_progress : null;
  const heard = progress !== null && video.duration_seconds ? progress * video.duration_seconds : null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>{STAGE_LABEL[video.status] ?? "Processando"}</CardTitle>
        <CardDescription>
          O Whisper roda nesta máquina e guarda o tempo de cada palavra. Pode fechar a aba, o processamento continua.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        <ProgressBar value={progress} className="h-1.5" />
        <div className="flex justify-between text-xs tabular-nums text-muted-foreground">
          <span>
            {heard !== null
              ? `${formatTime(heard)} de ${formatTime(video.duration_seconds)}`
              : "Na primeira vez o modelo (~1,6 GB) é baixado antes de começar."}
          </span>
          {progress !== null && <span>{Math.round(progress * 100)}%</span>}
        </div>
      </CardContent>
    </Card>
  );
}
