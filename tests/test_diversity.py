from types import SimpleNamespace

import numpy as np

from app.pipeline.diversity import (
    cosine_similarity_matrix,
    nearest_selected_index,
    select_diverse,
    select_diverse_indices,
)


def test_cosine_similarity_matrix_identical_vectors():
    embeddings = np.array([[1.0, 0.0], [1.0, 0.0]])
    sim = cosine_similarity_matrix(embeddings)
    assert sim[0][1] == 1.0


def test_cosine_similarity_matrix_orthogonal_vectors():
    embeddings = np.array([[1.0, 0.0], [0.0, 1.0]])
    sim = cosine_similarity_matrix(embeddings)
    assert sim[0][1] == 0.0


def test_select_diverse_indices_prefers_diversity_over_near_duplicate():
    # 0 e 1 são quase idênticos (alta qualidade); 2 é diferente (qualidade um
    # pouco menor). Com diversidade ativa, esperamos 0 (melhor) e 2 (diferente)
    # — não 0 e 1 (redundantes).
    quality = [0.95, 0.93, 0.85]
    similarity = np.array(
        [
            [1.0, 0.98, 0.10],
            [0.98, 1.0, 0.12],
            [0.10, 0.12, 1.0],
        ]
    )

    selected = select_diverse_indices(quality, similarity, diversity_lambda=0.7, k=2)

    assert selected[0] == 0  # maior qualidade bruta escolhida primeiro
    assert 2 in selected
    assert 1 not in selected


def test_select_diverse_indices_falls_back_to_pure_quality_when_lambda_is_one():
    quality = [0.5, 0.9, 0.7]
    similarity = np.array(
        [
            [1.0, 0.99, 0.99],
            [0.99, 1.0, 0.99],
            [0.99, 0.99, 1.0],
        ]
    )

    selected = select_diverse_indices(quality, similarity, diversity_lambda=1.0, k=2)

    assert selected == [1, 2]  # ignora similaridade, pega só as duas maiores qualidades


def test_select_diverse_indices_respects_k_and_handles_fewer_items_than_k():
    quality = [0.5, 0.6]
    similarity = np.eye(2)
    selected = select_diverse_indices(quality, similarity, diversity_lambda=0.7, k=5)
    assert set(selected) == {0, 1}


def test_nearest_selected_index_returns_closest_match():
    similarity = np.array(
        [
            [1.0, 0.2, 0.9],
            [0.2, 1.0, 0.3],
            [0.9, 0.3, 1.0],
        ]
    )
    idx, sim_value = nearest_selected_index(1, [0, 2], similarity)
    assert idx == 2
    assert sim_value == 0.3


def _segment(seg_id: str, text: str, local_score: float):
    return SimpleNamespace(id=seg_id, text=text, local_score=local_score)


def test_select_diverse_end_to_end_with_stubbed_embeddings(monkeypatch):
    segments = [
        _segment("a", "Precisamos confiar em Deus mesmo sem entender seus planos.", 0.95),
        _segment("b", "Mesmo sem compreender o que Deus faz, devemos confiar nele.", 0.93),
        _segment("c", "A família é o primeiro lugar onde aprendemos a amar.", 0.85),
    ]

    fake_embeddings = np.array(
        [
            [1.0, 0.0, 0.0],
            [0.98, 0.05, 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    monkeypatch.setattr(
        "app.pipeline.diversity.embed_texts",
        lambda texts, *, model_name: fake_embeddings,
    )

    survivors, rejected = select_diverse(
        segments,
        model_name="fake-model",
        diversity_lambda=0.7,
        k=2,
        similarity_threshold=0.85,
    )

    survivor_ids = {s.id for s in survivors}
    assert survivor_ids == {"a", "c"}
    assert rejected[0][0].id == "b"
    assert rejected[0][1] == "redundant_with:a"


def test_select_diverse_empty_input_returns_empty():
    survivors, rejected = select_diverse(
        [],
        model_name="fake-model",
        diversity_lambda=0.7,
        k=5,
        similarity_threshold=0.85,
    )
    assert survivors == []
    assert rejected == []
