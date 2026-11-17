import { FolderOpen, Upload } from "lucide-react";
import { useRef } from "react";
import { useNavigate } from "react-router";
import { useImportVideo, useSystem } from "../api/hooks";
import { useToast } from "./Toaster";
import { Button } from "./ui";

export const VIDEO_ACCEPT = ".mp4,.mov,video/mp4,video/quicktime";

/** Hook compartilhado entre o botão do topo e a área de soltar da biblioteca. */
export function useVideoImport() {
  const system = useSystem();
  const importVideo = useImportVideo();
  const navigate = useNavigate();
  const toast = useToast();
  const nativePicker = system.data?.native_picker ?? false;

  const start = (source: { kind: "picker" } | { kind: "upload"; file: File }) =>
    importVideo.mutate(source, {
      onSuccess: (video) => video && navigate(`/videos/${video.id}`),
      onError: (err) => toast.error(`Não foi possível importar o vídeo: ${err.message}`),
    });

  return { start, nativePicker, pending: importVideo.isPending, uploadProgress: importVideo.uploadProgress };
}

export function ImportButton() {
  const { start, nativePicker, pending, uploadProgress } = useVideoImport();
  const inputRef = useRef<HTMLInputElement>(null);

  const label =
    uploadProgress !== null ? (uploadProgress >= 1 ? "Finalizando…" : `Enviando ${Math.round(uploadProgress * 100)}%`) : pending ? "Abrindo…" : "Nova pregação";

  return (
    <>
      <Button
        variant="primary"
        loading={pending}
        icon={nativePicker ? <FolderOpen className="size-4" /> : <Upload className="size-4" />}
        onClick={() => (nativePicker ? start({ kind: "picker" }) : inputRef.current?.click())}
      >
        {label}
      </Button>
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
