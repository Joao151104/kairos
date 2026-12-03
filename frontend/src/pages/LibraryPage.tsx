import { EllipsisVertical, Trash2, Upload } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";
import { apiUrl } from "../api/client";
import { useDeleteVideo, useVideos } from "../api/hooks";
import type { Video } from "../api/types";
import { ProgressBar, StatusBadge, type StatusTone } from "../components/common";
import { useVideoImport, VIDEO_ACCEPT } from "../components/ImportButton";
import { formatDate, formatTime, plural } from "../lib/format";
import { VIDEO_STATUS_LABEL } from "../lib/labels";
import { ingestProgress, isProcessing } from "../lib/pipeline";

export function LibraryPage() {
  const videos = useVideos();
  const [toDelete, setToDelete] = useState<Video | null>(null);
  const deleteVideo = useDeleteVideo();

  if (videos.isPending) return <LibrarySkeleton />;
  if (videos.isError) {
    return <p className="text-sm text-destructive">Não foi possível falar com a API: {videos.error.message}</p>;
  }

  const list = videos.data;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Pregações</h1>
        <p className="text-sm text-muted-foreground">
          {list.length === 0 ? "Nenhuma ainda" : plural(list.length, "vídeo", "vídeos")}
        </p>
      </div>

      {list.length > 0 && <VideoTable videos={list} onDelete={setToDelete} />}
      <DropZone large={list.length === 0} />

      <AlertDialog open={toDelete !== null} onOpenChange={(open) => !open && setToDelete(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Remover da biblioteca?</AlertDialogTitle>
            <AlertDialogDescription>
              {toDelete?.filename} sai da biblioteca com a transcrição, os trechos e os cortes gerados. Se o vídeo foi
              escolhido no Finder, o arquivo original continua onde está.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancelar</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() =>
                toDelete &&
                deleteVideo.mutate(toDelete.id, {
                  onError: (err) => toast.error(`Não foi possível remover: ${err.message}`),
                })
              }
            >
              Remover
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function statusTone(video: Video): StatusTone {
  if (video.status === "failed") return "danger";
  if (isProcessing(video)) return "running";
  return "success";
}

function VideoTable({ videos, onDelete }: { videos: Video[]; onDelete: (video: Video) => void }) {
  const navigate = useNavigate();
  return (
    <div className="rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="w-36 pl-3">Vídeo</TableHead>
            <TableHead>Nome</TableHead>
            <TableHead className="hidden w-24 sm:table-cell">Duração</TableHead>
            <TableHead className="w-48">Status</TableHead>
            <TableHead className="w-10" />
          </TableRow>
        </TableHeader>
        <TableBody>
          {videos.map((video) => {
            const processing = isProcessing(video);
            return (
              <TableRow key={video.id} className="cursor-pointer" onClick={() => navigate(`/videos/${video.id}`)}>
                <TableCell className="pl-3">
                  <video
                    src={`${apiUrl(`/videos/${video.id}/file`)}#t=45`}
                    preload="metadata"
                    muted
                    className="aspect-video w-28 rounded-md bg-muted object-cover"
                  />
                </TableCell>
                <TableCell className="max-w-0">
                  <p className="truncate font-medium" title={video.filename}>
                    {video.filename}
                  </p>
                  <p className="text-xs text-muted-foreground">{formatDate(video.created_at)}</p>
                </TableCell>
                <TableCell className="hidden tabular-nums text-muted-foreground sm:table-cell">
                  {video.duration_seconds ? formatTime(video.duration_seconds) : "—"}
                </TableCell>
                <TableCell>
                  <div className="space-y-1.5">
                    <StatusBadge tone={statusTone(video)}>
                      {VIDEO_STATUS_LABEL[video.status]}
                      {video.status === "transcribing" && video.transcription_progress !== null
                        ? ` ${Math.round(video.transcription_progress * 100)}%`
                        : ""}
                    </StatusBadge>
                    {processing && <ProgressBar value={ingestProgress(video)} className="w-32" />}
                  </div>
                </TableCell>
                <TableCell onClick={(e) => e.stopPropagation()}>
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button variant="ghost" size="icon-sm" aria-label={`Ações de ${video.filename}`}>
                        <EllipsisVertical />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end">
                      <DropdownMenuItem variant="destructive" onSelect={() => onDelete(video)}>
                        <Trash2 /> Remover
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}

function DropZone({ large }: { large: boolean }) {
  const { start, nativePicker, pending, uploadProgress } = useVideoImport();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) start({ kind: "upload", file });
  };

  return (
    <>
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
        className={cn(
          "flex w-full flex-col items-center justify-center gap-2 rounded-lg border border-dashed text-center text-sm transition-colors",
          large ? "py-16" : "py-6",
          dragging ? "border-primary bg-primary/5" : "hover:border-foreground/25 hover:bg-muted/40",
        )}
      >
        <Upload className="size-4 text-muted-foreground" />
        <span className="font-medium">
          {uploadProgress === null
            ? "Arraste um vídeo .mp4 ou .mov"
            : uploadProgress >= 1
              ? "Finalizando o envio…"
              : `Enviando… ${Math.round(uploadProgress * 100)}%`}
        </span>
        <span className="text-muted-foreground">
          {nativePicker ? "ou clique para escolher no Finder (o arquivo não é copiado)" : "ou clique para escolher"}
        </span>
        {uploadProgress !== null && <ProgressBar value={uploadProgress} className="mt-1 w-48" />}
      </button>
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

function LibrarySkeleton() {
  return (
    <div className="space-y-3">
      <Skeleton className="h-6 w-40" />
      {[0, 1, 2].map((i) => (
        <Skeleton key={i} className="h-16 w-full" />
      ))}
    </div>
  );
}
