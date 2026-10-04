from app.pipeline.segment import find_boundaries, generate_candidate_windows


def test_find_boundaries_empty():
    assert find_boundaries([]) == []


def test_find_boundaries_detects_gap_above_threshold():
    words = [
        {"word": "A", "start": 0.0, "end": 0.5, "confidence": 0.9},
        {"word": "B", "start": 0.6, "end": 1.0, "confidence": 0.9},  # gap 0.1s: não é fronteira
        {"word": "C", "start": 2.0, "end": 2.5, "confidence": 0.9},  # gap 1.0s: é fronteira (ponto médio 1.5)
        {"word": "D", "start": 2.6, "end": 3.0, "confidence": 0.9},
    ]
    boundaries = find_boundaries(words, gap_threshold=0.6)
    assert boundaries == [0.0, 1.5, 3.0]


def test_find_boundaries_ignores_gap_below_threshold():
    words = [
        {"word": "A", "start": 0.0, "end": 0.5, "confidence": 0.9},
        {"word": "B", "start": 0.7, "end": 1.0, "confidence": 0.9},  # gap 0.2s: abaixo do threshold
    ]
    boundaries = find_boundaries(words, gap_threshold=0.6)
    assert boundaries == [0.0, 1.0]


def _build_synthetic_words(
    n_sentences: int = 20,
    words_per_sentence: int = 8,
    word_dur: float = 0.3,
    gap_within: float = 0.1,
    sentence_gap: float = 0.8,
) -> list[dict]:
    """Gera uma transcrição sintética com fronteiras de frase previsíveis a cada
    ~(words_per_sentence * (word_dur + gap_within) + sentence_gap) segundos."""
    words = []
    t = 0.0
    for s in range(n_sentences):
        for w in range(words_per_sentence):
            start = t
            end = t + word_dur
            words.append({"word": f"s{s}w{w}", "start": start, "end": end, "confidence": 0.9})
            t = end + gap_within
        t += sentence_gap
    return words


def test_generate_candidate_windows_respects_duration_bounds():
    words = _build_synthetic_words()
    candidates = generate_candidate_windows(words, min_duration=45.0, max_duration=75.0, step=15.0)

    assert candidates, "esperava pelo menos um candidato para uma transcrição sintética de ~80s"
    for c in candidates:
        duration = c["end_time"] - c["start_time"]
        assert 45.0 <= duration <= 75.0


def test_generate_candidate_windows_starts_and_ends_align_to_boundaries():
    words = _build_synthetic_words()
    boundaries = set(find_boundaries(words))
    candidates = generate_candidate_windows(words, min_duration=45.0, max_duration=75.0, step=15.0)

    for c in candidates:
        assert c["start_time"] in boundaries
        assert c["end_time"] in boundaries


def test_generate_candidate_windows_produces_overlapping_candidates():
    words = _build_synthetic_words()
    candidates = generate_candidate_windows(words, min_duration=45.0, max_duration=75.0, step=15.0)

    def overlaps(a, b):
        return max(a["start_time"], b["start_time"]) < min(a["end_time"], b["end_time"])

    has_overlap = any(
        overlaps(candidates[i], candidates[j]) for i in range(len(candidates)) for j in range(i + 1, len(candidates))
    )
    assert has_overlap, "a janela deslizante com sobreposição deveria gerar candidatos que se sobrepõem"


def test_generate_candidate_windows_text_only_includes_words_inside_range():
    words = _build_synthetic_words()
    candidates = generate_candidate_windows(words, min_duration=45.0, max_duration=75.0, step=15.0)

    first = candidates[0]
    included_words = [w["word"] for w in words if w["start"] >= first["start_time"] and w["end"] <= first["end_time"]]
    assert first["text"] == " ".join(included_words)


def test_generate_candidate_windows_empty_words_returns_no_candidates():
    assert generate_candidate_windows([]) == []


def test_generate_candidate_windows_short_transcript_returns_no_candidates():
    words = _build_synthetic_words(n_sentences=2, words_per_sentence=4)  # transcrição curta demais
    assert generate_candidate_windows(words, min_duration=45.0, max_duration=75.0) == []
