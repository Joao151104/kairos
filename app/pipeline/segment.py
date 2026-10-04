"""Segmentação de transcrições em janelas candidatas para cortes curtos.

Lógica pura sobre a lista de palavras com timestamp — sem I/O — para ser fácil
de testar isoladamente (ver tests/test_segment.py).
"""

import logging
import uuid

from sqlalchemy.orm import Session

from app.logging_config import log_duration
from app.models.segment import Segment
from app.models.transcript import Transcript

logger = logging.getLogger(__name__)

# Constantes de segmentação — ajuste aqui para experimentar outros tamanhos de corte.
GAP_THRESHOLD_SECONDS = 0.6  # pausa mínima entre palavras para considerar fronteira de frase
MIN_WINDOW_SECONDS = 45.0
MAX_WINDOW_SECONDS = 75.0
STEP_SECONDS = 15.0  # espaçamento mínimo entre starts de candidatos (janela deslizante)


def find_boundaries(words: list[dict], gap_threshold: float = GAP_THRESHOLD_SECONDS) -> list[float]:
    """Retorna timestamps de fronteiras naturais de fala: início/fim do áudio e o
    ponto médio de cada pausa >= gap_threshold entre palavras consecutivas."""
    if not words:
        return []

    boundaries = {words[0]["start"], words[-1]["end"]}
    for prev_word, next_word in zip(words, words[1:], strict=False):
        gap = next_word["start"] - prev_word["end"]
        if gap >= gap_threshold:
            boundaries.add((prev_word["end"] + next_word["start"]) / 2)

    return sorted(boundaries)


def generate_candidate_windows(
    words: list[dict],
    *,
    min_duration: float = MIN_WINDOW_SECONDS,
    max_duration: float = MAX_WINDOW_SECONDS,
    step: float = STEP_SECONDS,
    gap_threshold: float = GAP_THRESHOLD_SECONDS,
) -> list[dict]:
    """Gera janelas candidatas de 45-75s começando/terminando em fronteiras naturais.

    Sobrepostas de propósito (passo de `step` segundos entre starts): é melhor
    gerar candidatos demais aqui e deixar o scoring decidir os melhores depois.
    """
    boundaries = find_boundaries(words, gap_threshold)
    if len(boundaries) < 2:
        return []

    candidates = []
    last_start_used: float | None = None

    for start in boundaries[:-1]:
        if last_start_used is not None and start - last_start_used < step:
            continue

        valid_ends = [b for b in boundaries if min_duration <= (b - start) <= max_duration]
        if not valid_ends:
            continue
        last_start_used = start

        for end in valid_ends:
            segment_words = [w for w in words if w["start"] >= start - 1e-6 and w["end"] <= end + 1e-6]
            if not segment_words:
                continue
            text = " ".join(w["word"] for w in segment_words).strip()
            if not text:
                continue
            candidates.append({"start_time": start, "end_time": end, "text": text})

    return candidates


def run_segmentation(video_id: uuid.UUID, db: Session) -> list[Segment]:
    transcript = db.query(Transcript).filter(Transcript.video_id == video_id).one_or_none()
    if transcript is None:
        raise ValueError(f"Nenhuma transcrição encontrada para o vídeo {video_id}")

    with log_duration(logger, "generate_candidate_windows", video_id=str(video_id)):
        candidates = generate_candidate_windows(transcript.words)

    # Regera do zero: remove candidatos anteriores pendentes de segmentações anteriores.
    db.query(Segment).filter(Segment.video_id == video_id).delete()

    segments = [
        Segment(
            video_id=video_id,
            start_time=c["start_time"],
            end_time=c["end_time"],
            text=c["text"],
        )
        for c in candidates
    ]
    db.add_all(segments)
    db.commit()

    logger.info("segmentation_finished", extra={"video_id": str(video_id), "candidate_count": len(segments)})
    return segments
