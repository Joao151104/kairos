import { AudioLines, FileAudio, ScanText } from "lucide-react";
import type { VideoDetail } from "../../api/types";
import { formatTime } from "../../lib/format";
import { Card, cx, Progress } from "../ui";

const STAGES = [
  { status: "uploaded", label: "Na fila", icon: FileAudio },
  { status: "preprocessing", label: "Extraindo o áudio", icon: AudioLines },
  { status: "transcribing", label: "Transcrevendo com Whisper", icon: ScanText },
] as const;

export function ProcessingPanel({ video }: { video: VideoDetail }) {
  const current = STAGES.findIndex((s) => s.status === video.status);
  const progress = video.status === "transcribing" ? video.transcription_progress : null;
  const heard = progress !== null && video.duration_seconds ? progress * video.duration_seconds : null;

  return (
    <Card className="overflow-hidden">
      <div className="grid gap-8 p-6 sm:p-8 md:grid-cols-[1fr_16rem]">
        <div>
          <p className="text-sm text-zinc-500">Etapa 1 de 3</p>
          <h2 className="mt-1 text-xl font-semibold text-white">Ouvindo a pregação…</h2>
          <p className="mt-2 max-w-lg text-sm text-zinc-400">
            A transcrição roda localmente, com o tempo de cada palavra — é isso que permite legendar palavra a palavra
            depois. Na primeira vez, o modelo do Whisper (~1,6 GB) é baixado antes de começar, e a barra fica em 0%
            até o download terminar. Pode fechar esta aba: o processamento continua e a tela se atualiza sozinha.
          </p>

          <div className="mt-8">
            <div className="mb-2 flex items-baseline justify-between text-sm">
              <span className="text-zinc-300">
                {heard !== null ? `${formatTime(heard)} de ${formatTime(video.duration_seconds)} transcritos` : "Preparando…"}
              </span>
              {progress !== null && (
                <span className="text-2xl font-semibold tabular-nums text-white">{Math.round(progress * 100)}%</span>
              )}
            </div>
            <Progress value={progress} tone="info" className="h-2" />
          </div>
        </div>

        <ol className="space-y-4 self-center">
          {STAGES.map(({ status, label, icon: Icon }, i) => (
            <li
              key={status}
              className={cx(
                "flex items-center gap-3 text-sm",
                i < current ? "text-zinc-500" : i === current ? "text-white" : "text-zinc-600",
              )}
            >
              <span
                className={cx(
                  "grid size-8 place-items-center rounded-lg",
                  i === current ? "bg-sky-400/15 text-sky-300" : "bg-white/[.04]",
                )}
              >
                <Icon className={cx("size-4", i === current && "animate-pulse")} />
              </span>
              {label}
            </li>
          ))}
        </ol>
      </div>
    </Card>
  );
}
