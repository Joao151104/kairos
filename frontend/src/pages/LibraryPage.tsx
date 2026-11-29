import { AudioLines, Clapperboard, Film, Plus, Sparkles, Trash2, Upload } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router";
import { apiUrl } from "../api/client";
import { useDeleteVideo, useVideos } from "../api/hooks";
import type { Video } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useVideoImport, VIDEO_ACCEPT } from "../components/ImportButton";
import { useToast } from "../components/Toaster";
import { Badge, Card, cx, Progress } from "../components/ui";
import { formatDate, formatTime, plural } from "../lib/format";
import { VIDEO_STATUS_LABEL } from "../lib/labels";
import { ingestProgress, isProcessing } from "../lib/pipeline";

export function LibraryPage() {
  const videos = useVideos();
  const [toDelete, setToDelete] = useState<Video | null>(null);
  const deleteVideo = useDeleteVideo();
  const toast = useToast();

  if (videos.isPending) return <LibrarySkeleton />;
  if (videos.isError) {
    return <p className="text-red-300">Não foi possível falar com a API: {videos.error.message}</p>;
  }

  const list = videos.data;
  return (
    <div className="space-y-8">
      {list.length === 0 ? (
        <EmptyLibrary />
      ) : (
        <>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">Suas pregações</h1>
            <p className="mt-1 text-sm text-zinc-500">{plural(list.length, "vídeo", "vídeos")} na biblioteca</p>
          </div>
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {list.map((video) => (
              <VideoCard key={video.id} video={video} onDelete={() => setToDelete(video)} />
            ))}
            <DropZone compact />
          </div>
        </>
      )}

      <ConfirmDialog
        open={toDelete !== null}
        title="Remover da biblioteca?"
        confirmLabel="Remover"
        loading={deleteVideo.isPending}
        onCancel={() => setToDelete(null)}
        onConfirm={() =>
          toDelete &&
          deleteVideo.mutate(toDelete.id, {
            onSuccess: () => setToDelete(null),
            onError: (err) => toast.error(`Não foi possível remover: ${err.message}`),
          })
        }
      >
        <strong className="text-zinc-200">{toDelete?.filename}</strong> sai da biblioteca junto com a transcrição, os
        candidatos e os cortes gerados. Se o vídeo foi escolhido no Finder, o arquivo original não é tocado.
      </ConfirmDialog>
    </div>
  );
}

function VideoCard({ video, onDelete }: { video: Video; onDelete: () => void }) {
  const processing = isProcessing(video);
  return (
    <Card className="group relative overflow-hidden transition hover:ring-white/15">
      <Link to={`/videos/${video.id}`} className="block">
        <div className="relative aspect-video overflow-hidden bg-zinc-900">
          <video
            src={`${apiUrl(`/videos/${video.id}/file`)}#t=45`}
            preload="metadata"
            muted
            className="size-full object-cover opacity-80 transition duration-500 group-hover:scale-[1.03] group-hover:opacity-100"
          />
          <div className="absolute inset-0 bg-gradient-to-t from-zinc-950/90 via-transparent" />
          {video.duration_seconds && (
            <span className="absolute bottom-3 right-3 rounded-md bg-black/60 px-1.5 py-0.5 text-xs font-medium tabular-nums text-white backdrop-blur">
              {formatTime(video.duration_seconds)}
            </span>
          )}
          <div className="absolute left-3 top-3 rounded-full bg-black/60 backdrop-blur">
            <Badge tone={video.status === "failed" ? "danger" : processing ? "info" : "success"} pulse={processing}>
              {VIDEO_STATUS_LABEL[video.status]}
              {video.status === "transcribing" && video.transcription_progress !== null
                ? ` ${Math.round(video.transcription_progress * 100)}%`
                : ""}
            </Badge>
          </div>
        </div>
        <div className="space-y-3 p-4">
          <div>
            <h2 className="truncate font-medium text-white" title={video.filename}>
              {video.filename}
            </h2>
            <p className="mt-0.5 text-xs text-zinc-500">{formatDate(video.created_at)}</p>
          </div>
          {processing && <Progress value={ingestProgress(video)} tone="info" />}
        </div>
      </Link>
      <button
        type="button"
        onClick={onDelete}
        aria-label={`Remover ${video.filename}`}
        className="absolute right-3 top-3 rounded-lg bg-black/50 p-2 text-zinc-300 opacity-0 backdrop-blur transition hover:bg-red-500/80 hover:text-white focus:opacity-100 group-hover:opacity-100"
      >
        <Trash2 className="size-4" />
      </button>
    </Card>
  );
}

function DropZone({ compact = false }: { compact?: boolean }) {
  const { start, nativePicker, pending, uploadProgress } = useVideoImport();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) start({ kind: "upload", file });
  };

  const zone = (
    <button
      type="button"
      disabled={pending}
      onClick={() => (nativePicker ? start({ kind: "picker" }) : inputRef.current?.click())}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      className={cx(
        "flex flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed text-center transition",
        compact ? "min-h-64 p-6" : "w-full p-12",
        dragging ? "border-brand bg-brand/[.06]" : "border-white/10 hover:border-white/25 hover:bg-white/[.02]",
      )}
    >
      <span className="grid size-12 place-items-center rounded-2xl bg-white/[.06] text-zinc-300">
        {compact ? <Plus className="size-5" /> : <Upload className="size-5" />}
      </span>
      <span className="font-medium text-white">
        {uploadProgress === null
          ? "Adicionar pregação"
          : uploadProgress >= 1
            ? "Finalizando o envio…"
            : `Enviando… ${Math.round(uploadProgress * 100)}%`}
      </span>
      <span className="max-w-xs text-sm text-zinc-500">
        {nativePicker
          ? "Clique para escolher no Finder (o arquivo fica onde está) ou arraste um .mp4/.mov aqui"
          : "Clique ou arraste um .mp4/.mov aqui"}
      </span>
      {uploadProgress !== null && <Progress value={uploadProgress} className="w-48" />}
    </button>
  );

  return (
    <>
      {zone}
      <input
        ref={inputRef}
        type="file"
        accept={VIDEO_ACCEPT}
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) start({ kind: "upload", file });
          e.target.value = "";
        }}
      />
    </>
  );
}

function EmptyLibrary() {
  const steps = [
    { icon: AudioLines, title: "Transcreve", text: "Whisper com timestamp por palavra, rodando na sua máquina." },
    { icon: Sparkles, title: "Escolhe", text: "Um funil local reduz ~300 trechos a 30 e o Claude compara os finalistas." },
    { icon: Clapperboard, title: "Corta", text: "Reels 9:16 com a live no centro, fundo desfocado e legenda palavra a palavra." },
  ];
  return (
    <div className="mx-auto max-w-3xl py-10 text-center">
      <span className="inline-flex items-center gap-2 rounded-full bg-brand/10 px-3 py-1 text-xs font-medium text-brand ring-1 ring-brand/25">
        <Film className="size-3.5" /> 1h30 de culto → 5 cortes prontos
      </span>
      <h1 className="mt-5 text-4xl font-semibold tracking-tight text-white sm:text-5xl">
        Encontre o <span className="text-brand">momento certo</span> da pregação.
      </h1>
      <p className="mx-auto mt-4 max-w-xl text-zinc-400">
        Envie a gravação do culto e o Kairos devolve os trechos com mais potencial para Reels e Shorts — já
        recortados na vertical e legendados.
      </p>
      <div className="mt-10">
        <DropZone />
      </div>
      <div className="mt-10 grid gap-4 text-left sm:grid-cols-3">
        {steps.map(({ icon: Icon, title, text }, i) => (
          <Card key={title} className="p-5">
            <div className="flex items-center gap-2 text-sm font-medium text-white">
              <span className="grid size-7 place-items-center rounded-lg bg-white/[.06] text-brand">
                <Icon className="size-4" />
              </span>
              {i + 1}. {title}
            </div>
            <p className="mt-2 text-sm text-zinc-500">{text}</p>
          </Card>
        ))}
      </div>
    </div>
  );
}

function LibrarySkeleton() {
  return (
    <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      {[0, 1, 2].map((i) => (
        <div key={i} className="h-64 animate-pulse rounded-2xl bg-white/[.04]" />
      ))}
    </div>
  );
}
