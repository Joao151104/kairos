"""Orquestrador do funil hierárquico de seleção de clips.

    ~300 PENDING_SCORING
      -> basic_filters.py       (etapa 2) -> ~150   FILTERED_OUT / sobrevive
      -> local_scoring.py       (etapa 3) -> ~60    DISCARDED / sobrevive
      -> diversity.py           (etapa 4) -> ~30    DISCARDED / SENT_TO_CLAUDE
      -> claude_ranking.py      (etapa 6) -> 5      SELECTED / DISCARDED

Cada etapa é local e barata (sem LLM) até a última, onde o Claude vê só os
candidatos já filtrados/pontuados/diversificados e faz UMA chamada
comparativa. `rejection_reason` registra em que etapa e por quê cada segmento
saiu, para calibração posterior (ver app/config.py para os parâmetros
ajustáveis de cada etapa). Ao final, as contagens de cada etapa são gravadas
em `video.selection_funnel` (ver item 9 do pedido original).

Também é o orquestrador do endpoint POST /videos/{id}/score.
"""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.segment import Segment, SegmentStatus
from app.models.transcript import Transcript
from app.models.video import Video
from app.pipeline.basic_filters import apply_basic_filters
from app.pipeline.claude_ranking import rank_candidates_with_claude
from app.pipeline.diversity import select_diverse
from app.pipeline.local_scoring import compute_local_score, dedup_by_overlap
from app.pipeline.metrics import record_llm_usage, track_step
from app.pipeline.score_audio import score_segment_audio

logger = logging.getLogger(__name__)

# Chamadas simultâneas ao scoring de áudio local (I/O-bound: cada uma lê uma
# janela do WAV via librosa, não CPU) — não tem custo de rede/rate limit
# então pode ser mais alto que a concorrência do Claude.
LOCAL_SCORING_CONCURRENCY = 8


def _mark(segments: list[Segment], status: SegmentStatus, *, reason: str | None = None) -> None:
    for segment in segments:
        segment.status = status
        if reason is not None:
            segment.rejection_reason = reason


def _mark_with_reasons(rejected: list[tuple[Segment, str]], status: SegmentStatus) -> None:
    for segment, reason in rejected:
        segment.status = status
        segment.rejection_reason = reason


def _compute_local_scores(
    segments: list[Segment], *, transcript_words: list[dict] | None, audio_path: Path | None, settings
) -> None:
    """Preenche local_score/local_score_breakdown/score_audio em cada segmento
    (in-place). Paraleliza a etapa I/O-bound (leitura de janela de áudio via
    librosa); o cálculo do score em si é puro/rápido e roda na thread que
    consome o resultado, como em score_and_rank_video antes desta mudança."""

    def _score_audio(segment_id: uuid.UUID, start_time: float, end_time: float) -> float | None:
        if audio_path is None:
            return None
        try:
            return score_segment_audio(audio_path, start_time, end_time)
        except Exception:
            logger.exception("audio_scoring_failed", extra={"segment_id": str(segment_id)})
            return None

    # Extrai os valores primitivos na thread principal (dona da Session) antes
    # de paralelizar — acessar atributos ORM de dentro das worker threads pode
    # disparar lazy-load concorrente na mesma Session, que não é thread-safe.
    segment_windows = [(segment, segment.id, segment.start_time, segment.end_time) for segment in segments]

    with ThreadPoolExecutor(max_workers=LOCAL_SCORING_CONCURRENCY) as executor:
        future_to_segment = {
            executor.submit(_score_audio, segment_id, start_time, end_time): segment
            for segment, segment_id, start_time, end_time in segment_windows
        }
        for future in as_completed(future_to_segment):
            segment = future_to_segment[future]
            raw_audio_score = future.result()
            local_score, breakdown = compute_local_score(
                segment,
                raw_audio_score=raw_audio_score,
                min_segment_duration=settings.min_segment_duration,
                max_segment_duration=settings.max_segment_duration,
                weight_duration=settings.local_score_weight_duration,
                weight_completeness=settings.local_score_weight_completeness,
                weight_density=settings.local_score_weight_density,
                weight_keyword=settings.local_score_weight_keyword,
                weight_hook=settings.local_score_weight_hook,
                weight_question=settings.local_score_weight_question,
                weight_audio=settings.local_score_weight_audio,
                weight_structure=settings.local_score_weight_structure,
            )
            segment.score_audio = raw_audio_score
            segment.local_score = local_score
            segment.local_score_breakdown = breakdown


def score_and_rank_video(video_id: uuid.UUID, db: Session) -> None:
    settings = get_settings()
    video = db.get(Video, video_id)
    if video is None:
        logger.error("video_not_found", extra={"video_id": str(video_id)})
        return

    pending = (
        db.query(Segment).filter(Segment.video_id == video_id, Segment.status == SegmentStatus.PENDING_SCORING).all()
    )
    total_segments = len(pending)

    transcript = db.query(Transcript).filter(Transcript.video_id == video_id).one_or_none()
    transcript_words = transcript.words if transcript is not None else None
    audio_path = Path(video.audio_path) if video.audio_path else None

    # --- Etapa 2: filtros básicos locais (300 -> ~150) ---
    with track_step(video, "basic_filters", logger, segment_count=total_segments):
        survivors, rejected = apply_basic_filters(
            pending,
            transcript_words=transcript_words,
            min_segment_duration=settings.min_segment_duration,
            max_segment_duration=settings.max_segment_duration,
            min_speech_ratio=settings.min_speech_ratio,
            generic_opening_max_words=settings.generic_opening_max_words,
        )
    _mark_with_reasons(rejected, SegmentStatus.FILTERED_OUT)
    db.commit()
    after_basic_filters = len(survivors)

    # --- Etapa 3: local scoring (~150 -> ~60), com dedup de sobreposição de tempo ---
    with track_step(video, "local_scoring", logger, segment_count=after_basic_filters):
        _compute_local_scores(survivors, transcript_words=transcript_words, audio_path=audio_path, settings=settings)

    survivors.sort(key=lambda s: s.local_score or 0.0, reverse=True)
    deduped, overlap_rejected = dedup_by_overlap(survivors, overlap_ratio_threshold=settings.overlap_ratio_threshold)
    _mark_with_reasons(overlap_rejected, SegmentStatus.DISCARDED)

    local_scored = deduped[: settings.candidates_after_local_scoring]
    low_score_rejected = deduped[settings.candidates_after_local_scoring :]
    _mark(low_score_rejected, SegmentStatus.DISCARDED, reason="low_local_score")
    db.commit()
    after_local_scoring = len(local_scored)

    # --- Etapa 4: diversidade via embeddings + MMR (~60 -> ~30) ---
    with track_step(video, "diversity_selection", logger, segment_count=after_local_scoring):
        diverse, redundant_rejected = select_diverse(
            local_scored,
            model_name=settings.embedding_model,
            diversity_lambda=settings.diversity_lambda,
            k=settings.candidates_after_diversity,
            similarity_threshold=settings.embedding_similarity_threshold,
        )
    _mark_with_reasons(redundant_rejected, SegmentStatus.DISCARDED)
    _mark(diverse, SegmentStatus.SENT_TO_CLAUDE)
    db.commit()
    after_diversity = len(diverse)

    # --- Etapa 6: chamada comparativa única ao Claude (~30 -> 5) ---
    id_map = {i + 1: segment for i, segment in enumerate(diverse)}
    candidate_payloads = [
        {"id": seq_id, "start": segment.start_time, "end": segment.end_time, "text": segment.text}
        for seq_id, segment in id_map.items()
    ]

    final_clips = 0
    with track_step(video, "claude_ranking", logger, candidate_count=len(candidate_payloads)):
        outcome = (
            rank_candidates_with_claude(candidate_payloads, final_clip_count=settings.final_clip_count)
            if candidate_payloads
            else None
        )
    result = outcome.result if outcome else None
    if outcome is not None:
        record_llm_usage(video, outcome.usage)

    if result is None:
        if diverse:
            _mark(diverse, SegmentStatus.SCORING_FAILED)
    else:
        selected_ids = set()
        for clip in result.clips[: settings.final_clip_count]:
            segment = id_map.get(clip.id)
            if segment is None:
                logger.warning("claude_ranking_unknown_id", extra={"video_id": str(video_id), "claude_id": clip.id})
                continue
            segment.status = SegmentStatus.SELECTED
            segment.claude_rank = clip.rank
            segment.claude_score = clip.score
            segment.claude_reason = clip.reason
            segment.claude_title = clip.title
            selected_ids.add(clip.id)
            final_clips += 1

        for seq_id, segment in id_map.items():
            if seq_id not in selected_ids:
                segment.status = SegmentStatus.DISCARDED
                segment.rejection_reason = "not_selected_by_claude"

    video.selection_funnel = {
        "totalSegments": total_segments,
        "afterBasicFilters": after_basic_filters,
        "afterLocalScoring": after_local_scoring,
        "afterDiversity": after_diversity,
        "sentToClaude": len(candidate_payloads),
        "finalClips": final_clips,
    }
    db.commit()

    logger.info(
        "score_and_rank_finished",
        extra={"video_id": str(video_id), **video.selection_funnel},
    )
