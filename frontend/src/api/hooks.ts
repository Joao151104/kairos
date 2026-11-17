import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { isActiveJob, isProcessing, type RenderVariant } from "../lib/pipeline";
import { api, apiUrl, triggerDownload, uploadWithProgress } from "./client";
import type {
  FunnelReport,
  Job,
  Segment,
  SystemInfo,
  Transcript,
  Video,
  VideoDetail,
} from "./types";

export const qk = {
  system: ["system"] as const,
  videos: ["videos"] as const,
  video: (id: string) => ["video", id] as const,
  segments: (id: string) => ["segments", id] as const,
  jobs: (id: string) => ["jobs", id] as const,
  funnel: (id: string) => ["funnel", id] as const,
  transcript: (id: string) => ["transcript", id] as const,
};

// ---------------------------------------------------------------- leitura

export function useSystem() {
  return useQuery({
    queryKey: qk.system,
    queryFn: () => api<SystemInfo>("/system"),
    staleTime: Infinity,
  });
}

export function useVideos() {
  return useQuery({
    queryKey: qk.videos,
    queryFn: () => api<Video[]>("/videos"),
    refetchInterval: (query) => (query.state.data?.some(isProcessing) ? 3000 : false),
  });
}

export function useVideo(id: string, { live }: { live: boolean }) {
  return useQuery({
    queryKey: qk.video(id),
    queryFn: () => api<VideoDetail>(`/videos/${id}`),
    // Com o SSE conectado quem atualiza é ele; sem ele, polling enquanto processa.
    refetchInterval: (query) => (!live && query.state.data && isProcessing(query.state.data) ? 3000 : false),
  });
}

export function useSegments(id: string, { enabled, poll }: { enabled: boolean; poll: boolean }) {
  return useQuery({
    queryKey: qk.segments(id),
    queryFn: () => api<Segment[]>(`/videos/${id}/segments`),
    enabled,
    refetchInterval: poll ? 2500 : false,
  });
}

export function useJobs(videoId: string, { live }: { live: boolean }) {
  return useQuery({
    queryKey: qk.jobs(videoId),
    queryFn: () => api<Job[]>(`/jobs?video_id=${videoId}&limit=50`),
    refetchInterval: (query) => (!live && query.state.data?.some(isActiveJob) ? 2000 : false),
  });
}

export function useFunnel(id: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.funnel(id),
    queryFn: () => api<FunnelReport>(`/videos/${id}/funnel`),
    enabled,
  });
}

export function useTranscript(id: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.transcript(id),
    queryFn: () => api<Transcript>(`/videos/${id}/transcript`),
    enabled,
    staleTime: Infinity,
  });
}

// ---------------------------------------------------------------- tempo real (SSE)

interface Snapshot {
  video: Video;
  jobs: Job[];
}

/** Assina /videos/{id}/events e escreve direto no cache do React Query.
 * Retorna se a conexão está saudável (senão os hooks acima fazem polling). */
export function useVideoEvents(videoId: string): boolean {
  const qc = useQueryClient();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (typeof EventSource === "undefined") return;
    const source = new EventSource(apiUrl(`/videos/${videoId}/events`));
    let previousStatus: string | undefined;
    const previousJobStatus = new Map<string, string>();

    source.onopen = () => setConnected(true);
    source.onerror = () => setConnected(false); // o navegador reconecta sozinho
    source.addEventListener("deleted", () => {
      source.close();
      qc.invalidateQueries({ queryKey: qk.videos });
    });
    source.addEventListener("snapshot", (event) => {
      const { video, jobs } = JSON.parse((event as MessageEvent<string>).data) as Snapshot;
      qc.setQueryData<VideoDetail>(qk.video(videoId), (old) => (old ? { ...old, ...video } : old));
      qc.setQueryData<Video[]>(qk.videos, (old) => old?.map((v) => (v.id === video.id ? { ...v, ...video } : v)));
      qc.setQueryData<Job[]>(qk.jobs(videoId), jobs);

      // Mudou de etapa: recarrega o detalhe (prévia da transcrição, funil, métricas).
      if (previousStatus !== undefined && previousStatus !== video.status) {
        qc.invalidateQueries({ queryKey: qk.video(videoId) });
      }
      previousStatus = video.status;

      for (const job of jobs) {
        const before = previousJobStatus.get(job.id);
        if (job.type === "score" && before && before !== job.status && !isActiveJob(job)) {
          qc.invalidateQueries({ queryKey: qk.segments(videoId) });
          qc.invalidateQueries({ queryKey: qk.video(videoId) });
          qc.invalidateQueries({ queryKey: qk.funnel(videoId) });
        }
        previousJobStatus.set(job.id, job.status);
      }
    });

    return () => {
      source.close();
      setConnected(false);
    };
  }, [videoId, qc]);

  return connected;
}

// Renders pedidos nesta sessão: baixam sozinhos quando terminam.
const autoDownload = new Set<string>();

export function useAutoDownload(jobs: Job[] | undefined): void {
  useEffect(() => {
    for (const job of jobs ?? []) {
      if (!autoDownload.has(job.id) || isActiveJob(job)) continue;
      autoDownload.delete(job.id);
      if (job.status === "succeeded" && job.download_url) triggerDownload(apiUrl(job.download_url));
    }
  }, [jobs]);
}

// ---------------------------------------------------------------- escrita

/** Escolhe um vídeo: seletor nativo do macOS (o arquivo fica onde está) ou upload. */
export function useImportVideo() {
  const qc = useQueryClient();
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);

  const mutation = useMutation({
    mutationFn: async (source: { kind: "picker" } | { kind: "upload"; file: File }) => {
      if (source.kind === "picker") {
        const result = await api<Video | { canceled: true }>("/videos/pick", { method: "POST" });
        return "canceled" in result ? null : result;
      }
      setUploadProgress(0);
      try {
        return await uploadWithProgress<Video>("/videos/upload", source.file, setUploadProgress);
      } finally {
        setUploadProgress(null);
      }
    },
    onSuccess: (video) => {
      if (video) qc.setQueryData<Video[]>(qk.videos, (old) => [video, ...(old ?? [])]);
    },
  });

  return { ...mutation, uploadProgress };
}

export function useDeleteVideo() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/videos/${id}`, { method: "DELETE" }),
    onSuccess: (_data, id) => {
      qc.setQueryData<Video[]>(qk.videos, (old) => old?.filter((v) => v.id !== id));
      qc.removeQueries({ queryKey: qk.video(id) });
    },
  });
}

export function useRetryIngest(videoId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<Job>(`/videos/${videoId}/ingest`, { method: "POST" }),
    onSuccess: (job) => {
      qc.setQueryData<Job[]>(qk.jobs(videoId), (old) => [job, ...(old ?? [])]);
      qc.invalidateQueries({ queryKey: qk.video(videoId) });
      qc.invalidateQueries({ queryKey: qk.videos });
    },
  });
}

/** Um clique: gera as janelas candidatas (se ainda não existem) e dispara o funil. */
export function useSelectClips(videoId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ needsSegments }: { needsSegments: boolean }) => {
      if (needsSegments) {
        const segments = await api<Segment[]>(`/videos/${videoId}/segment`, { method: "POST" });
        qc.setQueryData(qk.segments(videoId), segments);
      }
      const { job } = await api<{ job: Job }>(`/videos/${videoId}/score`, { method: "POST" });
      return job;
    },
    onSuccess: (job) => {
      qc.setQueryData<Job[]>(qk.jobs(videoId), (old) => [job, ...(old ?? []).filter((j) => j.id !== job.id)]);
    },
  });
}

export function useNudgeSegment(videoId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ segment, start, end }: { segment: Segment; start: number; end: number }) =>
      api<Segment>(`/videos/${videoId}/segments/${segment.id}`, {
        method: "PATCH",
        json: { start_time: start, end_time: end },
      }),
    onSuccess: (updated) => {
      qc.setQueryData<Segment[]>(qk.segments(videoId), (old) => old?.map((s) => (s.id === updated.id ? updated : s)));
    },
  });
}

export function useRenderClip(videoId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ segment, variant }: { segment: Segment; variant: RenderVariant }) =>
      api<Job>(`/videos/${videoId}/segments/${segment.id}/renders`, { method: "POST", json: variant.body }),
    onSuccess: (job) => {
      // Se já estava pronto (cache), o download sai na hora pelo useAutoDownload.
      autoDownload.add(job.id);
      qc.setQueryData<Job[]>(qk.jobs(videoId), (old) => [job, ...(old ?? []).filter((j) => j.id !== job.id)]);
    },
  });
}
