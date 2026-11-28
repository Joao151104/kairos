"""Composição do corte vertical (fundo desfocado) e estilo da legenda — sem ffmpeg."""

import numpy as np

from app.config import Settings
from app.pipeline.render import CaptionRenderer, blur_background_layout, compose_blur_background
from app.pipeline.subtitles import active_caption, build_caption_pages


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_blur_background_centers_the_full_16x9_frame():
    layout = blur_background_layout(1920, 1080, 1080, 1920, _settings(foreground_scale=1.0))
    assert (layout.fg_w, layout.fg_h) == (1080, 608)
    assert layout.fg_y == (1920 - 608) // 2
    assert layout.fg_crop == (0, 0, 1920, 1080)  # imagem inteira, sem cortar nada
    # O fundo é um recorte 9:16 do centro da imagem original.
    x, y, w, h = layout.bg_crop
    assert (y, h) == (0, 1080)
    assert abs(w / h - 1080 / 1920) < 0.01
    assert abs((x + w / 2) - 960) <= 1


def test_foreground_scale_enlarges_live_and_trims_the_sides():
    layout = blur_background_layout(1920, 1080, 1080, 1920, _settings(foreground_scale=1.25))
    assert (layout.fg_w, layout.fg_h) == (1080, 760)  # 25% mais alta que os 608 do 16:9 inteiro
    x, y, w, h = layout.fg_crop
    assert (y, h) == (0, 1080)
    assert abs(w - 1920 / 1.25) <= 4  # as laterais saem, centralizado
    assert abs((x + w / 2) - 960) <= 1


def test_compose_keeps_foreground_sharp_and_dims_background():
    settings = _settings(background_opacity=0.5)
    frame = np.full((1080, 1920, 3), 200, dtype=np.uint8)
    layout = blur_background_layout(1920, 1080, 1080, 1920, settings)
    out = compose_blur_background(frame, layout)

    assert out.shape == (1920, 1080, 3)
    assert out[layout.fg_y + 10, 540].tolist() == [200, 200, 200]  # vídeo intacto no meio
    assert abs(int(out[50, 540, 0]) - 100) <= 2  # fundo com metade do brilho


def _box_pixels(overlay, color) -> int:
    rgb = overlay.rgb.astype(np.int16)
    opaque = overlay.alpha[..., 0] > 0.99
    match = np.all(np.abs(rgb - np.array(color)) <= 2, axis=-1)
    return int((match & opaque).sum())


def test_boxed_highlight_draws_rectangle_only_behind_active_word():
    settings = _settings(caption_highlight_style="box", caption_highlight_color="#38BDF8")
    words = [{"word": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate(["Deus", "não", "desiste"])]
    pages = build_caption_pages(words, 0.0, 2.0, max_words=4, max_chars=40)
    renderer = CaptionRenderer(1080, 1920, settings)

    first = renderer.render(pages, 0, 0)
    last = renderer.render(pages, 0, 2)
    blue = (0x38, 0xBD, 0xF8)
    assert _box_pixels(first, blue) > 1000
    # O retângulo acompanha a palavra: "desiste" é mais larga que "Deus".
    assert _box_pixels(last, blue) > _box_pixels(first, blue)

    # No estilo "box" a faixa logo acima das letras é toda azul (o retângulo).
    plain = CaptionRenderer(1080, 1920, _settings(caption_highlight_style="text")).render(pages, 0, 0)
    assert _top_row_blue_ratio(first, blue) > 0.8
    # No "text" o azul é só a tinta das letras: mais baixo que o retângulo com folga.
    assert np.ptp(np.nonzero(_blue_mask(plain, blue))[0]) < np.ptp(np.nonzero(_blue_mask(first, blue))[0]) - 10


def _blue_mask(overlay, color):
    rgb = overlay.rgb.astype(np.int16)
    return np.all(np.abs(rgb - np.array(color)) <= 2, axis=-1) & (overlay.alpha[..., 0] > 0.99)


def _top_row_blue_ratio(overlay, color) -> float:
    mask = _blue_mask(overlay, color)
    ys, xs = np.nonzero(mask)
    row = mask[ys.min() + 3, xs.min() : xs.max() + 1]
    return float(row.mean())


def _dark_inside_box(overlay, color) -> int:
    ys, xs = np.nonzero(_blue_mask(overlay, color))
    rgb = overlay.rgb[ys.min() : ys.max(), xs.min() : xs.max()]
    opaque = overlay.alpha[ys.min() : ys.max(), xs.min() : xs.max(), 0] > 0.99
    return int((np.all(rgb < 40, axis=-1) & opaque).sum())


def test_highlighted_word_keeps_its_outline():
    words = [{"word": "Deus", "start": 0.0, "end": 0.4}]
    pages = build_caption_pages(words, 0.0, 1.0, max_words=4, max_chars=40)
    blue = (0x38, 0xBD, 0xF8)
    outlined = CaptionRenderer(1080, 1920, _settings(caption_stroke_scale=0.045)).render(pages, 0, 0)
    bare = CaptionRenderer(1080, 1920, _settings(caption_stroke_scale=0)).render(pages, 0, 0)
    # Contorno preto em volta das letras, dentro do retângulo azul.
    assert _dark_inside_box(outlined, blue) > 200
    assert _dark_inside_box(bare, blue) < 20


def test_long_page_shrinks_font_to_fit_max_lines():
    settings = _settings(caption_max_lines=2)
    long = ["Bem-aventurados", "os", "pacificadores", "porque", "serão", "chamados", "filhos", "de", "Deus"]
    words = [{"word": w, "start": i * 0.3, "end": i * 0.3 + 0.25} for i, w in enumerate(long)]
    pages = build_caption_pages(words, 0.0, 5.0, max_words=20, max_chars=200)
    renderer = CaptionRenderer(1080, 1920, settings)

    font, _space, lines = renderer._fit_font([w.text.upper() for w in pages[0].words], 1080 * 0.86)
    assert len(lines) <= 2
    assert font.size < renderer.font_size


def test_always_visible_caption_has_no_gaps():
    words = [
        {"word": "Deus", "start": 1.0, "end": 1.3},
        {"word": "é", "start": 1.4, "end": 1.5},
        {"word": "fiel.", "start": 1.6, "end": 2.0},
        {"word": "Sempre", "start": 4.0, "end": 4.4},
    ]
    pages = build_caption_pages(words, 0.0, 8.0, always_visible=True)
    for t in (0.0, 0.5, 2.5, 3.9, 6.0, 7.99):  # antes da 1ª palavra, na pausa e depois da última
        assert active_caption(pages, t) is not None
    assert active_caption(pages, 3.0)[0] == 0  # na pausa, a página anterior continua
    assert active_caption(pages, 4.1)[0] == 1
