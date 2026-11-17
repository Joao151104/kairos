import type { SegmentStatus, SelectionFunnel, VideoStatus } from "../api/types";

export const VIDEO_STATUS_LABEL: Record<VideoStatus, string> = {
  uploaded: "Na fila",
  preprocessing: "Preparando",
  transcribing: "Transcrevendo",
  transcribed: "Pronto",
  failed: "Falhou",
};

export const SEGMENT_STATUS_LABEL: Record<SegmentStatus, string> = {
  pending_scoring: "Aguardando",
  filtered_out: "Filtrado",
  sent_to_claude: "Finalista",
  scored: "Pontuado",
  selected: "Escolhido",
  discarded: "Descartado",
  scoring_failed: "Falhou",
};

const REJECTION_REASON_LABEL: Record<string, string> = {
  duration_out_of_bounds: "Duração fora do intervalo",
  low_speech_density: "Pouca fala / muito silêncio",
  generic_opening_only: "Só saudação ou abertura",
  overlaps_higher_scored: "Sobrepõe um trecho melhor",
  low_local_score: "Pontuação local baixa",
  redundant_with: "Repete outro trecho",
  not_selected_by_claude: "Não ficou entre os melhores",
};

/** Motivos com id (ex.: "redundant_with:<uuid>") são agrupados pelo prefixo. */
export function rejectionLabel(reason: string): string {
  const key = reason.split(":")[0];
  return REJECTION_REASON_LABEL[key] ?? key;
}

export const STEP_LABEL: Record<string, string> = {
  probe_metadata: "Leitura do vídeo",
  extract_audio: "Extração de áudio",
  preprocess_audio: "Pré-processamento",
  transcribe_audio: "Transcrição (Whisper)",
  generate_candidate_windows: "Segmentação",
  basic_filters: "Filtros básicos",
  local_scoring: "Pontuação local",
  diversity_selection: "Diversidade",
  claude_ranking: "Decisão do Claude",
};

export const BREAKDOWN_LABEL: Record<string, string> = {
  hook_score: "Gancho",
  completeness_score: "Completude",
  density_score: "Densidade",
  structure_score: "Estrutura",
  keyword_score: "Palavras-chave",
  question_score: "Pergunta",
  duration_score: "Duração",
  audio_score: "Energia do áudio",
};

export const FUNNEL_STAGES: { key: keyof SelectionFunnel; label: string; hint: string }[] = [
  { key: "totalSegments", label: "Janelas candidatas", hint: "Trechos de 45–75 s gerados a partir da transcrição" },
  { key: "afterBasicFilters", label: "Filtros básicos", hint: "Duração, densidade de fala e aberturas genéricas" },
  { key: "afterLocalScoring", label: "Pontuação local", hint: "8 heurísticas de texto + energia do áudio" },
  { key: "afterDiversity", label: "Diversidade", hint: "Embeddings + MMR para não repetir a mesma ideia" },
  { key: "finalClips", label: "Escolhidos pelo Claude", hint: "Uma única chamada comparando todos os finalistas" },
];
