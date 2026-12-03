"""Filtros básicos (~300 -> ~150): duração, pouca fala e saudação genérica.

Aberturas como "e então..." não removem aqui, só perdem pontos no score local.
"""

import logging
import re
from typing import Protocol

logger = logging.getLogger(__name__)

# só remove se o trecho for curto e for basicamente a saudação
GENERIC_OPENING_PATTERNS = [
    r"\bbom dia\b",
    r"\bboa noite\b",
    r"\bboa tarde\b",
    r"\bvamos (todos )?orar\b",
    r"\bvamos abrir (nossas|as) b[ií]blias?\b",
    r"\bpode(m)? (se sentar|sentar|levantar|ficar em p[eé]|ficar de p[eé])\b",
    r"\bgl[oó]ria a deus\b",
    r"\baleluia\b",
    r"\bpaz do senhor\b",
    r"\bseja(m)? bem[- ]vindo",
]
_GENERIC_OPENING_RE = re.compile("|".join(GENERIC_OPENING_PATTERNS), re.IGNORECASE)


class SegmentLike(Protocol):
    start_time: float
    end_time: float
    text: str


def is_duration_out_of_bounds(duration: float, *, min_duration: float, max_duration: float) -> bool:
    return not (min_duration <= duration <= max_duration)


def speech_ratio(start: float, end: float, words: list[dict]) -> float | None:
    # None se nenhuma palavra cai na janela
    duration = end - start
    if duration <= 0:
        return None

    overlapping = [w for w in words if w["start"] < end and w["end"] > start]
    if not overlapping:
        return None

    spoken = sum(min(w["end"], end) - max(w["start"], start) for w in overlapping)
    return max(0.0, spoken) / duration


def is_generic_opening_only(text: str, *, max_words: int) -> bool:
    word_count = len(text.split())
    if word_count == 0 or word_count > max_words:
        return False
    return bool(_GENERIC_OPENING_RE.search(text))


def basic_filter_reason(
    segment: SegmentLike,
    *,
    transcript_words: list[dict] | None,
    min_segment_duration: float,
    max_segment_duration: float,
    min_speech_ratio: float,
    generic_opening_max_words: int,
) -> str | None:
    duration = segment.end_time - segment.start_time
    if is_duration_out_of_bounds(duration, min_duration=min_segment_duration, max_duration=max_segment_duration):
        return "duration_out_of_bounds"

    if transcript_words:
        ratio = speech_ratio(segment.start_time, segment.end_time, transcript_words)
        if ratio is not None and ratio < min_speech_ratio:
            return "low_speech_density"

    if is_generic_opening_only(segment.text, max_words=generic_opening_max_words):
        return "generic_opening_only"

    return None


def apply_basic_filters(
    segments: list[SegmentLike],
    *,
    transcript_words: list[dict] | None = None,
    min_segment_duration: float,
    max_segment_duration: float,
    min_speech_ratio: float,
    generic_opening_max_words: int,
) -> tuple[list[SegmentLike], list[tuple[SegmentLike, str]]]:
    survivors: list[SegmentLike] = []
    rejected: list[tuple[SegmentLike, str]] = []

    for segment in segments:
        reason = basic_filter_reason(
            segment,
            transcript_words=transcript_words,
            min_segment_duration=min_segment_duration,
            max_segment_duration=max_segment_duration,
            min_speech_ratio=min_speech_ratio,
            generic_opening_max_words=generic_opening_max_words,
        )
        if reason is None:
            survivors.append(segment)
        else:
            rejected.append((segment, reason))

    logger.info(
        "basic_filters_finished",
        extra={"input_count": len(segments), "survivor_count": len(survivors), "rejected_count": len(rejected)},
    )
    return survivors, rejected
