import pytest

from app.pipeline.subtitles import active_caption, build_caption_pages


def _words(spec: list[tuple[str, float, float]]) -> list[dict]:
    return [{"word": f" {w}", "start": s, "end": e} for w, s, e in spec]


def test_pages_are_relative_to_clip_start():
    words = _words([("Deus", 100.0, 100.3), ("é", 100.4, 100.5), ("fiel", 100.6, 101.0)])
    pages = build_caption_pages(words, 100.0, 110.0)
    assert len(pages) == 1
    assert pages[0].text == "Deus é fiel"
    assert pages[0].start == 0.0
    assert pages[0].words[2].start == pytest.approx(0.6)


def test_breaks_on_max_words():
    words = _words([(f"w{i}", i * 0.3, i * 0.3 + 0.2) for i in range(10)])
    pages = build_caption_pages(words, 0.0, 10.0, max_words=4, max_chars=100)
    assert [len(p.words) for p in pages] == [4, 4, 2]


def test_breaks_on_max_chars():
    words = _words([("misericórdia", 0.0, 0.5), ("infinita", 0.6, 1.0), ("sempre", 1.1, 1.4)])
    pages = build_caption_pages(words, 0.0, 5.0, max_words=10, max_chars=22)
    assert [p.text for p in pages] == ["misericórdia infinita", "sempre"]


def test_breaks_on_long_pause_and_sentence_end():
    words = _words([("Amém.", 0.0, 0.4), ("Hoje", 0.5, 0.7), ("vamos", 0.8, 1.0), ("ler", 2.5, 2.7)])
    pages = build_caption_pages(words, 0.0, 5.0, max_words=10, max_chars=100)
    assert [p.text for p in pages] == ["Amém.", "Hoje vamos", "ler"]


def test_page_does_not_overlap_next_and_does_not_linger_in_pause():
    words = _words([("a", 0.0, 0.2), ("b", 0.3, 0.5), ("c", 5.0, 5.2)])
    pages = build_caption_pages(words, 0.0, 10.0, max_words=2)
    assert pages[0].end <= pages[1].start
    assert pages[0].end < 2.0  # some durante a pausa longa


def test_words_partially_outside_window_are_clamped():
    words = _words([("antes", 9.8, 10.2), ("depois", 19.9, 20.4)])
    pages = build_caption_pages(words, 10.0, 20.0, max_words=1)
    assert pages[0].words[0].start == 0.0
    assert pages[-1].words[0].end == 10.0


def test_empty_words_produce_no_pages():
    assert build_caption_pages([], 0.0, 10.0) == []
    assert build_caption_pages(_words([("  ", 1.0, 1.2)]), 0.0, 10.0) == []


def test_active_caption_highlights_current_word():
    words = _words([("Deus", 0.0, 0.3), ("é", 0.4, 0.5), ("fiel", 0.6, 1.0)])
    pages = build_caption_pages(words, 0.0, 5.0)
    assert active_caption(pages, 0.1) == (0, 0)
    assert active_caption(pages, 0.45) == (0, 1)
    assert active_caption(pages, 0.9) == (0, 2)
    assert active_caption(pages, 4.0) is None
