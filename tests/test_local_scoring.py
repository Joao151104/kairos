from types import SimpleNamespace

from app.pipeline.local_scoring import (
    completeness_score,
    compute_local_score,
    dedup_by_overlap,
    density_score,
    duration_score,
    hook_score,
    keyword_score,
    normalize_audio_score,
    overlap_ratio,
    question_score,
    structure_score,
)


def _segment(seg_id: str, start: float, end: float, text: str):
    return SimpleNamespace(id=seg_id, start_time=start, end_time=end, text=text)


# --- features individuais ---


def test_duration_score_peaks_at_midpoint():
    mid = duration_score(52.5, min_duration=15.0, max_duration=90.0)
    edge = duration_score(15.0, min_duration=15.0, max_duration=90.0)
    assert mid == 1.0
    assert edge == 0.0


def test_completeness_score_full_sentence():
    assert completeness_score("Deus tem um propósito para sua vida.") == 1.0


def test_completeness_score_penalizes_missing_terminal_punctuation():
    assert completeness_score("Deus tem um propósito para sua vida") < 1.0


def test_completeness_score_penalizes_weak_opening():
    assert completeness_score("Porque Deus ama cada um de nós.") < 1.0


def test_completeness_score_empty_text_is_zero():
    assert completeness_score("   ") == 0.0


def test_density_score_penalizes_too_sparse_or_too_dense():
    ideal = density_score(" ".join(["palavra"] * 20), 8.0)  # 2.5 palavras/s, dentro da faixa ideal
    sparse = density_score("uma duas palavras", 30.0)  # 0.1 palavras/s, bem fora
    assert ideal > sparse
    assert sparse == 0.0


def test_keyword_score_is_capped():
    text = "Deus, Jesus, fé, esperança, amor, graça, oração, salvação, vida, pecado"
    assert keyword_score(text, cap=3) == 1.0


def test_keyword_score_zero_without_theme_words():
    assert keyword_score("hoje o tempo está bonito lá fora") == 0.0


def test_hook_score_rewards_question_opening():
    assert hook_score("Você sabia que a fé pode mudar tudo? Deixa eu te explicar.") > 0.5


def test_hook_score_low_for_flat_opening():
    assert hook_score("Bom, vamos continuar de onde paramos ontem.") < 0.3


def test_question_score_binary():
    assert question_score("Como isso é possível?") == 1.0
    assert question_score("Isso é possível.") == 0.0


def test_structure_score_peaks_near_ideal_sentence_count():
    three_sentences = "Frase um. Frase dois. Frase três."
    one_sentence = "Só uma frase aqui."
    assert structure_score(three_sentences) > structure_score(one_sentence)


def test_normalize_audio_score_scales_and_defaults():
    assert normalize_audio_score(10.0) == 1.0
    assert normalize_audio_score(0.0) == 0.0
    assert normalize_audio_score(None) == 0.5


# --- compute_local_score (agregação ponderada) ---

WEIGHTS = dict(
    min_segment_duration=15.0,
    max_segment_duration=90.0,
    weight_duration=0.10,
    weight_completeness=0.20,
    weight_density=0.15,
    weight_keyword=0.10,
    weight_hook=0.20,
    weight_question=0.10,
    weight_audio=0.05,
    weight_structure=0.10,
)


def test_compute_local_score_within_bounds_and_has_full_breakdown():
    segment = _segment(
        "a",
        0.0,
        52.5,
        "Você sabia que a fé pode transformar qualquer situação difícil? "
        "Deus está sempre ao nosso lado, mesmo quando não conseguimos ver.",
    )
    score, breakdown = compute_local_score(segment, raw_audio_score=8.0, **WEIGHTS)

    assert 0.0 <= score <= 1.0
    assert set(breakdown.keys()) == {
        "duration_score",
        "completeness_score",
        "density_score",
        "keyword_score",
        "hook_score",
        "question_score",
        "audio_score",
        "structure_score",
    }


def test_compute_local_score_higher_for_stronger_segment():
    strong = _segment(
        "a",
        0.0,
        52.5,
        "Você sabia que a fé pode transformar qualquer situação difícil? "
        "Deus está sempre ao nosso lado, mesmo quando não conseguimos ver.",
    )
    weak = _segment("b", 0.0, 8.0, "e então ele foi lá")

    strong_score, _ = compute_local_score(strong, raw_audio_score=8.0, **WEIGHTS)
    weak_score, _ = compute_local_score(weak, raw_audio_score=None, **WEIGHTS)

    assert strong_score > weak_score


# --- overlap + dedup (equivalente ao antigo _overlap_ratio de rank.py) ---


def test_overlap_ratio_no_overlap():
    a = _segment("a", 0.0, 60.0, "x")
    b = _segment("b", 70.0, 130.0, "y")
    assert overlap_ratio(a, b) == 0.0


def test_overlap_ratio_full_overlap_same_window():
    a = _segment("a", 10.0, 70.0, "x")
    b = _segment("b", 10.0, 70.0, "y")
    assert overlap_ratio(a, b) == 1.0


def test_overlap_ratio_is_relative_to_shorter_segment():
    a = _segment("a", 0.0, 100.0, "x")
    b = _segment("b", 40.0, 60.0, "y")
    assert overlap_ratio(a, b) == 1.0


def test_dedup_by_overlap_keeps_highest_scored_of_overlapping_pair():
    higher = _segment("higher", 0.0, 60.0, "x")
    lower = _segment("lower", 10.0, 65.0, "y")  # sobrepõe fortemente com "higher"

    survivors, rejected = dedup_by_overlap([higher, lower], overlap_ratio_threshold=0.5)

    assert survivors == [higher]
    assert rejected[0][0] is lower
    assert rejected[0][1] == "overlaps_higher_scored:higher"


def test_dedup_by_overlap_keeps_non_overlapping_segments():
    a = _segment("a", 0.0, 60.0, "x")
    b = _segment("b", 200.0, 260.0, "y")

    survivors, rejected = dedup_by_overlap([a, b], overlap_ratio_threshold=0.5)

    assert survivors == [a, b]
    assert rejected == []
