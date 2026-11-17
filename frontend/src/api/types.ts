// Espelha os schemas Pydantic de app/schemas/.

export type VideoStatus = "uploaded" | "preprocessing" | "transcribing" | "transcribed" | "failed";

export interface Video {
  id: string;
  filename: string;
  status: VideoStatus;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  error_message: string | null;
  transcription_progress: number | null;
  created_at: string;
}

export type SelectionFunnel = Partial<
  Record<"totalSegments" | "afterBasicFilters" | "afterLocalScoring" | "afterDiversity" | "sentToClaude" | "finalClips", number>
>;

export interface LlmUsage {
  backend?: "cli" | "api";
  model?: string;
  input_tokens?: number;
  output_tokens?: number;
  cost_usd?: number | null;
}

export interface PipelineMetrics {
  steps?: Record<string, number | null>;
  llm?: LlmUsage;
}

export interface VideoDetail extends Video {
  transcript_preview: string | null;
  selection_funnel: SelectionFunnel | null;
  pipeline_metrics: PipelineMetrics | null;
}

export type SegmentStatus =
  | "pending_scoring"
  | "filtered_out"
  | "sent_to_claude"
  | "scored"
  | "selected"
  | "discarded"
  | "scoring_failed";

export interface Segment {
  id: string;
  video_id: string;
  start_time: number;
  end_time: number;
  text: string;
  local_score: number | null;
  local_score_breakdown: Record<string, number> | null;
  rejection_reason: string | null;
  claude_rank: number | null;
  claude_score: number | null;
  claude_reason: string | null;
  claude_title: string | null;
  status: SegmentStatus;
  created_at: string;
}

export type JobType = "ingest" | "score" | "render_clip";
export type JobStatus = "queued" | "running" | "succeeded" | "failed";

export interface Job {
  id: string;
  type: JobType;
  status: JobStatus;
  video_id: string;
  segment_id: string | null;
  params: Record<string, unknown>;
  progress: number | null;
  attempts: number;
  error: string | null;
  result: Record<string, unknown> | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  download_url: string | null;
}

export interface RenderRequest {
  layout: "vertical" | "original";
  subtitles: "burned" | "none";
  title: boolean;
}

export interface FunnelReport {
  funnel: SelectionFunnel | null;
  rejection_reasons: Record<string, number>;
  metrics: PipelineMetrics | null;
  duration_seconds: number | null;
  selected: Segment[];
}

export interface WordTimestamp {
  word: string;
  start: number;
  end: number;
  confidence: number;
}

export interface Transcript {
  id: string;
  video_id: string;
  full_text: string;
  words: WordTimestamp[];
  model_used: string;
  language: string;
  created_at: string;
}

export interface SystemInfo {
  native_picker: boolean;
}
