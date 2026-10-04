"""Local scoring — etapa 3 do funil hierárquico (150 -> ~60).

Calcula um score 0-1 por segmento a partir de features baratas (duração,
completude, densidade, keywords, hook, pergunta, áudio, estrutura). NÃO tenta
substituir a análise semântica do Claude — serve só para ranquear candidatos
e cortar o volume que segue para a etapa de diversidade (ver
app/pipeline/rank.py). Keywords têm peso limitado de propósito: um segmento
não deve pontuar bem só por conter "Deus" ou "Jesus".

Lógica pura sobre texto/duração — sem I/O — para ser fácil de testar
isoladamente (ver tests/test_local_scoring.py). score_segment_audio (com I/O
de áudio via librosa) é chamado fora daqui, pelo orquestrador, que passa o
resultado já calculado (audio_score) para compute_local_score.
"""

import logging
import re
from typing import Protocol

logger = logging.getLogger(__name__)

TERMINAL_PUNCTUATION = (".", "!", "?", "…")

# Conectivos fracos que, no início do segmento, indicam que ele começa no meio
# de um raciocínio (dependente de contexto anterior) — penaliza completude,
# não remove o segmento (ver app/pipeline/basic_filters.py para o que é
# removido de fato).
WEAK_OPENING_WORDS = (
    "e ",
    "e,",
    "mas ",
    "porque ",
    "por que ",
    "quando ",
    "então ",
    "aí ",
    "só que ",
    "porém ",
    "contudo ",
    "então,",
    "daí ",
)

# Sinais positivos de tema (pregação evangélica) — peso limitado via cap em
# _keyword_score, não deve dominar o score.
THEME_KEYWORDS = (
    "fé",
    "deus",
    "jesus",
    "cristo",
    "esperança",
    "sofrimento",
    "família",
    "propósito",
    "oração",
    "orar",
    "salvação",
    "amor",
    "vida",
    "pecado",
    "graça",
)

QUESTION_STARTERS = (
    "você sabia",
    "voce sabia",
    "por que",
    "porque será",
    "o que",
    "quem",
    "como",
    "quando foi",
    "onde",
    "será que",
    "e se eu te dissesse",
    "imagina",
    "você já",
    "voce ja",
    "alguma vez",
)

HOOK_CONTRAST_MARKERS = (
    "nunca",
    "jamais",
    "ninguém",
    "ninguem",
    "todo mundo",
    "a verdade é",
    "a verdade e",
    "ninguém te disse",
    "ninguem te disse",
    "segredo",
)

_SENTENCE_SPLIT_RE = re.compile(r"[.!?…]+")
_SENTENCE_END_RE = re.compile(r"[.!?…]")


class SegmentLike(Protocol):
    start_time: float
    end_time: float
    text: str


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def _trapezoid_score(value: float, low: float, high: float) -> float:
    """1.0 no meio de [low, high], decaindo linearmente a 0.0 nas bordas e fora
    delas. Usado para features onde tanto "de menos" quanto "de mais" é ruim
    (duração, densidade de palavras, nº de sentenças)."""
    if high <= low:
        return 0.0
    mid = (low + high) / 2
    half_range = (high - low) / 2
    return _clamp(1.0 - abs(value - mid) / half_range)


def duration_score(duration: float, *, min_duration: float, max_duration: float) -> float:
    return _trapezoid_score(duration, min_duration, max_duration)


def completeness_score(text: str) -> float:
    stripped = text.strip()
    if not stripped:
        return 0.0

    score = 1.0
    if not stripped.endswith(TERMINAL_PUNCTUATION):
        score -= 0.4

    lowered = stripped.lower()
    if lowered.startswith(WEAK_OPENING_WORDS) or stripped[0].islower():
        score -= 0.3

    return _clamp(score)


def density_score(text: str, duration: float, *, ideal_low: float = 1.5, ideal_high: float = 3.3) -> float:
    if duration <= 0:
        return 0.0
    words_per_second = len(text.split()) / duration
    return _trapezoid_score(words_per_second, ideal_low, ideal_high)


def keyword_score(text: str, *, cap: int = 3) -> float:
    lowered = text.lower()
    hits = sum(lowered.count(keyword) for keyword in THEME_KEYWORDS)
    return _clamp(min(hits, cap) / cap)


def _first_sentence(text: str) -> str:
    """Primeiro trecho até o fim da primeira frase, preservando a pontuação
    final (necessário para detectar "?" como abertura de pergunta)."""
    stripped = text.strip()
    match = _SENTENCE_END_RE.search(stripped)
    return stripped[: match.end()] if match else stripped


def hook_score(text: str) -> float:
    first_sentence = _first_sentence(text).lower()
    if not first_sentence:
        return 0.0

    score = 0.0
    if "?" in first_sentence:
        score += 0.4
    if first_sentence.startswith(QUESTION_STARTERS):
        score += 0.3
    if any(marker in first_sentence for marker in HOOK_CONTRAST_MARKERS):
        score += 0.3

    return _clamp(score)


def question_score(text: str) -> float:
    return 1.0 if "?" in text else 0.0


def structure_score(text: str, *, ideal_low: int = 2, ideal_high: int = 5) -> float:
    sentences = [s for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
    return _trapezoid_score(len(sentences), ideal_low, ideal_high)


def normalize_audio_score(raw_audio_score: float | None) -> float:
    """score_segment_audio() (app/pipeline/score_audio.py) retorna 0-10; aqui
    normaliza para 0-1. Sem áudio disponível, usa neutro (0.5) em vez de
    penalizar/favorecer segmentos sem esse sinal."""
    if raw_audio_score is None:
        return 0.5
    return _clamp(raw_audio_score / 10.0)


def compute_local_score(
    segment: SegmentLike,
    *,
    raw_audio_score: float | None,
    min_segment_duration: float,
    max_segment_duration: float,
    weight_duration: float,
    weight_completeness: float,
    weight_density: float,
    weight_keyword: float,
    weight_hook: float,
    weight_question: float,
    weight_audio: float,
    weight_structure: float,
) -> tuple[float, dict]:
    duration = segment.end_time - segment.start_time
    text = segment.text

    breakdown = {
        "duration_score": duration_score(
            duration, min_duration=min_segment_duration, max_duration=max_segment_duration
        ),
        "completeness_score": completeness_score(text),
        "density_score": density_score(text, duration),
        "keyword_score": keyword_score(text),
        "hook_score": hook_score(text),
        "question_score": question_score(text),
        "audio_score": normalize_audio_score(raw_audio_score),
        "structure_score": structure_score(text),
    }

    weights = {
        "duration_score": weight_duration,
        "completeness_score": weight_completeness,
        "density_score": weight_density,
        "keyword_score": weight_keyword,
        "hook_score": weight_hook,
        "question_score": weight_question,
        "audio_score": weight_audio,
        "structure_score": weight_structure,
    }

    final_score = sum(breakdown[key] * weights[key] for key in breakdown)
    return round(_clamp(final_score), 4), breakdown


def overlap_ratio(a: SegmentLike, b: SegmentLike) -> float:
    """Fração de sobreposição de tempo relativa ao menor dos dois segmentos
    (0 a 1). segment.py gera janelas deslizantes propositalmente sobrepostas
    (step 15s) — sem esse dedup, candidatos "diferentes" seriam literalmente o
    mesmo trecho de fala com bordas ligeiramente diferentes."""
    overlap = max(0.0, min(a.end_time, b.end_time) - max(a.start_time, b.start_time))
    shorter_duration = min(a.end_time - a.start_time, b.end_time - b.start_time)
    if shorter_duration <= 0:
        return 0.0
    return overlap / shorter_duration


def dedup_by_overlap(
    scored_segments: list[SegmentLike],
    *,
    overlap_ratio_threshold: float,
) -> tuple[list[SegmentLike], list[tuple[SegmentLike, str]]]:
    """Espera `scored_segments` já ordenado por local_score desc. Mantém greedy
    o de maior score entre janelas que se sobrepõem acima do threshold."""
    survivors: list[SegmentLike] = []
    rejected: list[tuple[SegmentLike, str]] = []

    for segment in scored_segments:
        conflicting = next((s for s in survivors if overlap_ratio(segment, s) > overlap_ratio_threshold), None)
        if conflicting is None:
            survivors.append(segment)
        else:
            rejected.append((segment, f"overlaps_higher_scored:{conflicting.id}"))

    return survivors, rejected
