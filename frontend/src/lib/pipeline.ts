// Regras puras que traduzem o estado do backend para o que a tela mostra.
// Ficam isoladas (sem React) para serem testadas — ver pipeline.test.ts.
import type { Job, RenderRequest, Segment, Video } from "../api/types";

export type Phase =
  | "processing" // transcrição em andamento
  | "failed" // ingestão falhou
  | "ready" // transcrito, ainda sem candidatos
  | "pending" // candidatos gerados, seleção ainda não rodou (ou falhou)
  | "selecting" // funil rodando
  | "done"; // cortes escolhidos

const PROCESSING: ReadonlySet<Video["status"]> = new Set(["uploaded", "preprocessing", "transcribing"]);

export function isProcessing(video: Pick<Video, "status">): boolean {
  return PROCESSING.has(video.status);
}

export function isActiveJob(job: Pick<Job, "status">): boolean {
  return job.status === "queued" || job.status === "running";
}

/** Job mais recente de um tipo (a lista pode vir em qualquer ordem). */
export function latestJob(jobs: Job[], type: Job["type"]): Job | undefined {
  return jobs
    .filter((j) => j.type === type)
    .reduce<Job | undefined>((best, j) => (!best || j.created_at > best.created_at ? j : best), undefined);
}

export function derivePhase(video: Pick<Video, "status">, segments: Segment[], scoreJob?: Job): Phase {
  if (isProcessing(video)) return "processing";
  if (video.status === "failed") return "failed";
  if (scoreJob && isActiveJob(scoreJob)) return "selecting";
  if (segments.length === 0) return "ready";
  const pending = segments.filter((s) => s.status === "pending_scoring").length;
  if (pending === 0) return "done";
  // Parte já resolvida mas sem job ativo: seleção interrompida — o usuário pode retomar.
  return "pending";
}

/** Progresso geral da ingestão (0–1) para a barra do card. */
export function ingestProgress(video: Pick<Video, "status" | "transcription_progress">): number | null {
  switch (video.status) {
    case "uploaded":
      return 0.02;
    case "preprocessing":
      return 0.08;
    case "transcribing":
      return video.transcription_progress === null ? null : 0.1 + 0.9 * video.transcription_progress;
    default:
      return 1;
  }
}

/** Chegou à final (comparação do Claude), tenha sido escolhido ou não. */
export function isFinalist(segment: Pick<Segment, "status" | "rejection_reason">): boolean {
  return segment.status === "sent_to_claude" || segment.rejection_reason === "not_selected_by_claude";
}

// ---------------------------------------------------------------- funil ao vivo

export type StageState = "done" | "running" | "pending";

export const LIVE_STAGES = ["Filtros básicos", "Pontuação local", "Diversidade", "Decisão do Claude"] as const;

/** Cada etapa do funil (app/pipeline/rank.py) commita num ponto diferente, o que
 * permite inferir em que etapa a seleção está só olhando os segmentos. */
export function liveStageStates(segments: Segment[]): StageState[] {
  const filtered = segments.some((s) => s.status === "filtered_out");
  const scored = segments.some((s) => s.local_score !== null);
  const finalists = segments.some((s) => s.status === "sent_to_claude");
  const decided = segments.some(
    (s) => s.status === "selected" || s.status === "scoring_failed" || s.rejection_reason === "not_selected_by_claude",
  );
  const done = [filtered || scored || finalists || decided, scored || finalists || decided, finalists || decided, decided];
  return done.map((isDone, i) => (isDone ? "done" : i === 0 || done[i - 1] ? "running" : "pending"));
}

// ---------------------------------------------------------------- exportação

export interface RenderVariant {
  id: "reels" | "original_subs";
  label: string;
  description: string;
  body: RenderRequest;
}

export const RENDER_VARIANTS: RenderVariant[] = [
  {
    id: "reels",
    label: "Reels / Shorts 9:16",
    description: "1080×1920, live 16:9 no centro com fundo desfocado e legenda palavra a palavra",
    body: { layout: "vertical", subtitles: "burned", title: false },
  },
  {
    id: "original_subs",
    label: "Original legendado",
    description: "Formato original com a legenda queimada",
    body: { layout: "original", subtitles: "burned", title: false },
  },
];

/** Último render de um corte numa variante — ignorando renders de um recorte
 * antigo (feitos antes de um ajuste de início/fim). */
export function renderJobFor(jobs: Job[], segment: Segment, variant: RenderVariant): Job | undefined {
  return jobs
    .filter(
      (j) =>
        j.type === "render_clip" &&
        j.segment_id === segment.id &&
        j.params.layout === variant.body.layout &&
        j.params.subtitles === variant.body.subtitles &&
        (j.params.title ?? false) === variant.body.title &&
        j.params.start_time === segment.start_time &&
        j.params.end_time === segment.end_time,
    )
    .reduce<Job | undefined>((best, j) => (!best || j.created_at > best.created_at ? j : best), undefined);
}

// ---------------------------------------------------------------- transcrição

export interface Paragraph {
  start: number;
  text: string;
}

/** Agrupa as palavras com timestamp em parágrafos de algumas frases — o Whisper
 * devolve tudo num bloco só; isso é só formatação de leitura. */
export function paragraphsFromWords(
  words: { word: string; start: number }[],
  sentencesPerParagraph = 4,
): Paragraph[] {
  const paragraphs: Paragraph[] = [];
  let current: string[] = [];
  let start = 0;
  let sentences = 0;
  for (const w of words) {
    if (current.length === 0) start = w.start;
    current.push(w.word.trim());
    if (/[.!?]$/.test(w.word.trim())) sentences += 1;
    if (sentences >= sentencesPerParagraph) {
      paragraphs.push({ start, text: current.join(" ") });
      current = [];
      sentences = 0;
    }
  }
  if (current.length > 0) paragraphs.push({ start, text: current.join(" ") });
  return paragraphs;
}
