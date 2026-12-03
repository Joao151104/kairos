"""Diversidade com embeddings + MMR (~60 -> ~30).

    mmr(i) = lambda * qualidade(i) - (1 - lambda) * max_sim(i, selecionados)

Não decide se um trecho é bom, só evita mandar ao Claude várias versões da
mesma ideia.
"""

import logging
from functools import lru_cache
from typing import Protocol

import numpy as np

logger = logging.getLogger(__name__)


class SegmentLike(Protocol):
    id: object
    text: str
    local_score: float | None


@lru_cache(maxsize=4)
def _get_model(model_name: str):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


def embed_texts(texts: list[str], *, model_name: str) -> np.ndarray:
    if not texts:
        return np.empty((0, 0))
    model = _get_model(model_name)
    return np.asarray(model.encode(list(texts), show_progress_bar=False))


def cosine_similarity_matrix(embeddings: np.ndarray) -> np.ndarray:
    if embeddings.size == 0:
        return np.empty((0, 0))
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    norms[norms == 0] = 1e-12
    normalized = embeddings / norms
    return normalized @ normalized.T


def select_diverse_indices(
    quality_scores: list[float],
    similarity: np.ndarray,
    *,
    diversity_lambda: float,
    k: int,
) -> list[int]:
    n = len(quality_scores)
    k = min(k, n)
    if n == 0:
        return []

    remaining = set(range(n))
    selected: list[int] = []

    while remaining and len(selected) < k:
        if not selected:
            best = max(remaining, key=lambda i: quality_scores[i])
        else:

            def mmr_value(i: int) -> float:
                max_sim = max(similarity[i][j] for j in selected)
                return diversity_lambda * quality_scores[i] - (1 - diversity_lambda) * max_sim

            best = max(remaining, key=mmr_value)

        selected.append(best)
        remaining.remove(best)

    return selected


def nearest_selected_index(index: int, selected_indices: list[int], similarity: np.ndarray) -> tuple[int, float]:
    # só para o motivo de descarte
    best_idx = max(selected_indices, key=lambda j: similarity[index][j])
    return best_idx, float(similarity[index][best_idx])


def select_diverse(
    segments: list[SegmentLike],
    *,
    model_name: str,
    diversity_lambda: float,
    k: int,
    similarity_threshold: float,
) -> tuple[list[SegmentLike], list[tuple[SegmentLike, str]]]:
    # similarity_threshold só aparece no log
    if not segments:
        return [], []

    embeddings = embed_texts([s.text for s in segments], model_name=model_name)
    similarity = cosine_similarity_matrix(embeddings)
    quality_scores = [s.local_score or 0.0 for s in segments]

    selected_indices = select_diverse_indices(quality_scores, similarity, diversity_lambda=diversity_lambda, k=k)
    selected_set = set(selected_indices)

    survivors = [segments[i] for i in selected_indices]
    rejected: list[tuple[SegmentLike, str]] = []
    above_threshold_count = 0

    for i in range(len(segments)):
        if i in selected_set:
            continue
        nearest_idx, similarity_value = nearest_selected_index(i, selected_indices, similarity)
        if similarity_value >= similarity_threshold:
            above_threshold_count += 1
        rejected.append((segments[i], f"redundant_with:{segments[nearest_idx].id}"))

    logger.info(
        "diversity_selection_finished",
        extra={
            "input_count": len(segments),
            "survivor_count": len(survivors),
            "rejected_count": len(rejected),
            "rejected_above_similarity_threshold": above_threshold_count,
        },
    )
    return survivors, rejected
