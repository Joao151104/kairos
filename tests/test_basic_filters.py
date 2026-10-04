from types import SimpleNamespace

from app.pipeline.basic_filters import (
    apply_basic_filters,
    is_duration_out_of_bounds,
    is_generic_opening_only,
    speech_ratio,
)

FILTER_KWARGS = dict(
    min_segment_duration=15.0,
    max_segment_duration=90.0,
    min_speech_ratio=0.4,
    generic_opening_max_words=12,
)


def _segment(start: float, end: float, text: str):
    return SimpleNamespace(start_time=start, end_time=end, text=text)


def test_is_duration_out_of_bounds():
    assert is_duration_out_of_bounds(10.0, min_duration=15.0, max_duration=90.0)
    assert is_duration_out_of_bounds(95.0, min_duration=15.0, max_duration=90.0)
    assert not is_duration_out_of_bounds(45.0, min_duration=15.0, max_duration=90.0)


def test_speech_ratio_full_coverage():
    words = [{"start": 0.0, "end": 30.0}]
    assert speech_ratio(0.0, 30.0, words) == 1.0


def test_speech_ratio_partial_coverage():
    words = [{"start": 0.0, "end": 5.0}, {"start": 25.0, "end": 30.0}]
    assert speech_ratio(0.0, 30.0, words) == (10.0 / 30.0)


def test_speech_ratio_no_words_in_window_returns_none():
    words = [{"start": 100.0, "end": 105.0}]
    assert speech_ratio(0.0, 30.0, words) is None


def test_is_generic_opening_only_true_for_short_greeting():
    assert is_generic_opening_only("bom dia igreja, que alegria estar aqui", max_words=12)


def test_is_generic_opening_only_false_when_embedded_in_long_segment():
    text = (
        "bom dia igreja, hoje eu quero falar sobre como a fé pode transformar "
        "a vida de uma pessoa que passou por momentos muito difíceis e encontrou "
        "esperança em Deus mesmo quando tudo parecia perdido"
    )
    assert not is_generic_opening_only(text, max_words=12)


def test_is_generic_opening_only_false_without_pattern_match():
    assert not is_generic_opening_only("a fé move montanhas quando confiamos", max_words=12)


def test_apply_basic_filters_separates_survivors_and_rejected_with_reason():
    segments = [
        _segment(0.0, 45.0, "a fé em Deus transforma a vida de quem confia nele mesmo na dor"),
        _segment(50.0, 55.0, "trecho curto demais"),  # duração fora
        _segment(60.0, 105.0, "bom dia igreja"),  # saudação genérica curta
    ]
    survivors, rejected = apply_basic_filters(segments, transcript_words=None, **FILTER_KWARGS)

    assert len(survivors) == 1
    assert survivors[0].text.startswith("a fé em Deus")

    reasons = {seg.text: reason for seg, reason in rejected}
    assert reasons["trecho curto demais"] == "duration_out_of_bounds"
    assert reasons["bom dia igreja"] == "generic_opening_only"


def test_apply_basic_filters_uses_speech_ratio_when_words_available():
    segment = _segment(0.0, 30.0, "um segmento longo o bastante mas quase sem fala real")
    words = [{"start": 0.0, "end": 3.0}]  # só 3s de 30s falado -> ratio baixo

    survivors, rejected = apply_basic_filters([segment], transcript_words=words, **FILTER_KWARGS)

    assert survivors == []
    assert rejected[0][1] == "low_speech_density"


def test_apply_basic_filters_skips_speech_ratio_check_when_words_not_provided():
    segment = _segment(0.0, 30.0, "um segmento qualquer com duração válida e texto normal")
    survivors, rejected = apply_basic_filters([segment], transcript_words=None, **FILTER_KWARGS)

    assert survivors == [segment]
    assert rejected == []
