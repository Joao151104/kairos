"""Renderização do corte final: vertical 9:16 (ou formato original) com
legenda queimada palavra a palavra, título e logo opcionais.

O vertical tem dois estilos (Settings.vertical_style):
- blur_background (padrão): a imagem da live inteira (16:9) no centro, sobre
  ela mesma ampliada, desfocada e escurecida ocupando o fundo;
- face_crop: recorte 9:16 que acompanha o rosto do pregador (reframe.py).

Pipeline de frames em streaming, sem arquivos intermediários:

    ffmpeg (decodifica, fps fixo, rgb24) ──stdout──▶ Python ──stdin──▶ ffmpeg (x264 + áudio original)
                                                    │
                                                    ├─ fundo desfocado ou recorte seguindo o rosto
                                                    └─ overlays RGBA pré-renderizados com Pillow

Desenhar em Python (em vez de usar os filtros `subtitles`/`drawtext` do
ffmpeg) deixa o app independente de como o ffmpeg do usuário foi compilado
— vários builds, inclusive o do Homebrew, vêm sem libass/freetype.
"""

import contextlib
import hashlib
import json
import logging
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import numpy as np

from app.config import Settings
from app.pipeline.clip_export import cut_clip
from app.pipeline.reframe import crop_box, detect_face_samples, position_at, probe_display_size, smooth_track
from app.pipeline.subtitles import CaptionPage, active_caption, build_caption_pages

logger = logging.getLogger(__name__)

# Incrementar quando a aparência do render mudar, para invalidar o cache em disco.
RENDER_VERSION = 4


class ClipLayout(str, Enum):
    ORIGINAL = "original"
    VERTICAL = "vertical"


@dataclass(frozen=True)
class RenderRequest:
    video_path: Path
    start_time: float
    end_time: float
    words: list[dict] = field(hash=False)
    layout: ClipLayout = ClipLayout.VERTICAL
    burn_subtitles: bool = True
    title: str | None = None


def cache_key(request: RenderRequest, settings: Settings) -> str:
    """Hash de tudo que muda o arquivo final — se nada mudou, o corte em
    cache é reaproveitado."""
    relevant_settings = settings.model_dump(
        include={
            "vertical_width",
            "vertical_height",
            "render_fps",
            "vertical_style",
            "background_blur",
            "background_opacity",
            "foreground_scale",
            "reframe_dead_zone",
            "reframe_smoothing",
            "caption_font_weight",
            "caption_font_scale",
            "caption_max_words",
            "caption_max_chars",
            "caption_max_lines",
            "caption_always_visible",
            "caption_position",
            "caption_uppercase",
            "caption_color",
            "caption_highlight_style",
            "caption_highlight_color",
            "caption_highlight_text_color",
            "caption_stroke_scale",
            "caption_font_path",
            "title_enabled",
            "title_duration_seconds",
            "clip_logo_path",
        },
        mode="json",
    )
    payload = {
        "v": RENDER_VERSION,
        "video": str(request.video_path),
        "start": round(request.start_time, 3),
        "end": round(request.end_time, 3),
        "layout": request.layout.value,
        "subs": request.burn_subtitles,
        "title": request.title,
        "settings": relevant_settings,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- overlays


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _load_font(path: Path, size: int, weight: str):
    from PIL import ImageFont

    try:
        font = ImageFont.truetype(str(path), size)
    except OSError:
        logger.warning("caption_font_missing", extra={"path": str(path)})
        return ImageFont.load_default(size=size)
    with contextlib.suppress(OSError, ValueError):  # fonte não-variável: usa como está
        font.set_variation_by_name(weight)
    return font


@dataclass
class Overlay:
    rgb: np.ndarray  # (h, w, 3) float32
    alpha: np.ndarray  # (h, w, 1) float32 0-1
    x: int
    y: int


def _to_overlay(image, x: int, y: int) -> Overlay:
    arr = np.asarray(image, dtype=np.float32)
    return Overlay(rgb=arr[..., :3], alpha=arr[..., 3:4] / 255.0, x=x, y=y)


def blend(frame: np.ndarray, overlay: Overlay, opacity: float = 1.0) -> None:
    """Compõe `overlay` sobre `frame` (in-place), cortando o que sair do quadro."""
    fh, fw = frame.shape[:2]
    oh, ow = overlay.rgb.shape[:2]
    x0, y0 = max(overlay.x, 0), max(overlay.y, 0)
    x1, y1 = min(overlay.x + ow, fw), min(overlay.y + oh, fh)
    if x0 >= x1 or y0 >= y1:
        return
    ox0, oy0 = x0 - overlay.x, y0 - overlay.y
    region = frame[y0:y1, x0:x1].astype(np.float32)
    rgb = overlay.rgb[oy0 : oy0 + (y1 - y0), ox0 : ox0 + (x1 - x0)]
    alpha = overlay.alpha[oy0 : oy0 + (y1 - y0), ox0 : ox0 + (x1 - x0)] * opacity
    frame[y0:y1, x0:x1] = (region * (1 - alpha) + rgb * alpha).astype(np.uint8)


def _wrap_words(draw, words: list[str], font, max_width: float, space: float) -> list[list[int]]:
    """Quebra a lista de palavras em linhas (índices) que cabem em max_width."""
    lines: list[list[int]] = [[]]
    line_width = 0.0
    for i, word in enumerate(words):
        w = draw.textlength(word, font=font)
        if lines[-1] and line_width + space + w > max_width:
            lines.append([])
            line_width = 0.0
        line_width += (space if lines[-1] else 0) + w
        lines[-1].append(i)
    return lines


class CaptionRenderer:
    """Renderiza cada estado (página, palavra ativa) da legenda uma única vez
    e guarda em cache — o loop de frames só faz o blend."""

    def __init__(self, width: int, height: int, settings: Settings):
        self.width = width
        self.height = height
        self.settings = settings
        self.font_size = max(18, round(width * settings.caption_font_scale))
        self.font = _load_font(settings.caption_font_path, self.font_size, settings.caption_font_weight)
        self.stroke = self._stroke_for(self.font_size)
        self.color = _hex_to_rgb(settings.caption_color)
        self.highlight = _hex_to_rgb(settings.caption_highlight_color)
        self.highlight_text = _hex_to_rgb(settings.caption_highlight_text_color)
        self.boxed = settings.caption_highlight_style == "box"
        # Folga do retângulo em volta da palavra destacada.
        self.box_pad_x = round(self.font_size * 0.16)
        self.box_pad_y = round(self.font_size * 0.14)
        self._cache: dict[tuple[int, int], Overlay] = {}
        self._fonts: dict[int, object] = {}

    def render(self, pages: list[CaptionPage], page_index: int, word_index: int) -> Overlay:
        key = (page_index, word_index)
        if key not in self._cache:
            self._cache[key] = self._draw(pages[page_index], word_index)
        return self._cache[key]

    def _fit_font(self, words: list[str], max_width: float):
        """Maior fonte (até a configurada) em que a página cabe em
        `caption_max_lines` linhas. No estilo "box" o espaço entre palavras
        ganha uma folga fixa para o retângulo não encostar nas vizinhas (e a
        linha não "pular" quando o destaque anda)."""
        from PIL import Image, ImageDraw

        measure = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        size = self.font_size
        while True:
            font = self.font if size == self.font_size else self._font_at(size)
            space = measure.textlength(" ", font=font) + (self.box_pad_x if self.boxed else 0)
            lines = _wrap_words(measure, words, font, max_width, space)
            if len(lines) <= self.settings.caption_max_lines or size <= 18:
                return font, space, lines
            size = max(18, round(size * 0.92))

    def _stroke_for(self, size: int) -> int:
        scale = self.settings.caption_stroke_scale
        return max(1, round(size * scale)) if scale > 0 else 0

    def _font_at(self, size: int):
        if size not in self._fonts:
            self._fonts[size] = _load_font(self.settings.caption_font_path, size, self.settings.caption_font_weight)
        return self._fonts[size]

    def _draw(self, page: CaptionPage, active: int) -> Overlay:
        from PIL import Image, ImageDraw

        words = [w.text.upper() if self.settings.caption_uppercase else w.text for w in page.words]
        max_width = self.width * 0.86
        font, space, lines = self._fit_font(words, max_width)
        stroke = self._stroke_for(font.size)

        ascent, descent = font.getmetrics()
        line_height = round((ascent + descent) * 1.12)
        pad = self.stroke * 2 + (self.box_pad_x if self.boxed else 0)
        box_w = round(max_width) + pad * 2
        box_h = line_height * len(lines) + pad * 2

        image = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        for line_no, indices in enumerate(lines):
            line_width = sum(draw.textlength(words[i], font=font) for i in indices) + space * (len(indices) - 1)
            cursor = (box_w - line_width) / 2
            y = pad + line_no * line_height
            for i in indices:
                word_width = draw.textlength(words[i], font=font)
                if i == active and self.boxed:
                    # Retângulo do tamanho da "tinta" da palavra (textbbox), não da
                    # caixa da linha — assim fica justo em maiúsculas e minúsculas.
                    left, top, right, bottom = draw.textbbox((cursor, y), words[i], font=font)
                    draw.rounded_rectangle(
                        (
                            left - self.box_pad_x,
                            top - self.box_pad_y,
                            right + self.box_pad_x,
                            bottom + self.box_pad_y,
                        ),
                        radius=round(font.size * 0.18),
                        fill=self.highlight,
                    )
                    fill = self.highlight_text
                else:
                    fill = self.highlight if i == active else self.color
                # O contorno vale também para a palavra destacada (dentro do retângulo).
                draw.text(
                    (cursor, y),
                    words[i],
                    font=font,
                    fill=fill,
                    stroke_width=stroke,
                    stroke_fill=(0, 0, 0),
                )
                cursor += word_width + space

        # Ancorada pelo topo: caption_position é o centro de uma página de uma
        # linha; páginas de duas linhas crescem para baixo, sem subir na live.
        x = (self.width - box_w) // 2
        y = round(self.height * self.settings.caption_position - (line_height + pad * 2) / 2)
        return _to_overlay(image, x, y)


def render_title(title: str, width: int, height: int, settings: Settings) -> Overlay:
    """Cartela com o título sugerido pelo Claude, no terço superior."""
    from PIL import Image, ImageDraw

    font_size = max(18, round(width * settings.caption_font_scale * 0.8))
    font = _load_font(settings.caption_font_path, font_size, settings.caption_font_weight)
    measure = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    words = title.split()
    space = measure.textlength(" ", font=font)
    lines = [" ".join(words[i] for i in idx) for idx in _wrap_words(measure, words, font, width * 0.78, space)]

    ascent, descent = font.getmetrics()
    line_height = round((ascent + descent) * 1.1)
    pad_x, pad_y = round(font_size * 0.8), round(font_size * 0.55)
    text_w = max(measure.textlength(line, font=font) for line in lines)
    box_w = round(text_w) + pad_x * 2
    box_h = line_height * len(lines) + pad_y * 2

    image = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, box_w - 1, box_h - 1), radius=round(font_size * 0.45), fill=(0, 0, 0, 185))
    for i, line in enumerate(lines):
        line_w = draw.textlength(line, font=font)
        draw.text(((box_w - line_w) / 2, pad_y + i * line_height), line, font=font, fill=(255, 255, 255))

    return _to_overlay(image, (width - box_w) // 2, round(height * 0.14))


def render_logo(path: Path, width: int) -> Overlay | None:
    from PIL import Image

    try:
        logo = Image.open(path).convert("RGBA")
    except OSError:
        logger.warning("clip_logo_missing", extra={"path": str(path)})
        return None
    target_w = round(width * 0.18)
    logo = logo.resize((target_w, max(1, round(logo.height * target_w / logo.width))), Image.LANCZOS)
    margin = round(width * 0.04)
    return _to_overlay(logo, width - target_w - margin, margin)


# ---------------------------------------------------------------- composição vertical


@dataclass(frozen=True)
class BlurBackgroundLayout:
    """Geometria pré-calculada do estilo blur_background (vale para todos os frames)."""

    out_w: int
    out_h: int
    fg_w: int
    fg_h: int
    fg_y: int
    fg_crop: tuple[int, int, int, int]  # (x, y, w, h) da live no frame decodificado
    bg_crop: tuple[int, int, int, int]  # (x, y, w, h) no frame decodificado: recorte com o aspecto do corte
    small: tuple[int, int]  # tamanho reduzido em que o fundo é desfocado (desfocar pequeno é barato)
    sigma: float
    opacity: float


def blur_background_layout(dec_w: int, dec_h: int, out_w: int, out_h: int, settings: Settings) -> BlurBackgroundLayout:
    scale = max(1.0, settings.foreground_scale)
    fg_w = out_w
    fg_h = min(out_h, _even(out_w * scale * dec_h / dec_w))
    # Live maior que a largura do corte: recorta as laterais (centralizado) antes
    # de redimensionar, mantendo o aspecto original.
    fg_crop = (0, 0, dec_w, dec_h) if scale == 1.0 else crop_box(dec_w, dec_h, 0.5, out_aspect=fg_w / fg_h)
    bg_crop = crop_box(dec_w, dec_h, 0.5, out_aspect=out_w / out_h)
    blur_scale = 8  # o fundo é desfocado em 1/8 da resolução e ampliado de volta
    small = (max(2, out_w // blur_scale), max(2, out_h // blur_scale))
    return BlurBackgroundLayout(
        out_w=out_w,
        out_h=out_h,
        fg_w=fg_w,
        fg_h=fg_h,
        fg_y=(out_h - fg_h) // 2,
        fg_crop=fg_crop,
        bg_crop=bg_crop,
        small=small,
        sigma=max(0.5, settings.background_blur * out_w / blur_scale),
        opacity=min(1.0, max(0.0, settings.background_opacity)),
    )


def compose_blur_background(frame: np.ndarray, layout: BlurBackgroundLayout) -> np.ndarray:
    import cv2

    x, y, cw, ch = layout.bg_crop
    background = cv2.resize(frame[y : y + ch, x : x + cw], layout.small, interpolation=cv2.INTER_AREA)
    background = cv2.GaussianBlur(background, (0, 0), layout.sigma)
    background = cv2.resize(background, (layout.out_w, layout.out_h), interpolation=cv2.INTER_LINEAR)
    out = cv2.convertScaleAbs(background, alpha=layout.opacity)

    fx, fy, fw, fh = layout.fg_crop
    foreground = cv2.resize(frame[fy : fy + fh, fx : fx + fw], (layout.fg_w, layout.fg_h), interpolation=cv2.INTER_AREA)
    out[layout.fg_y : layout.fg_y + layout.fg_h, : layout.fg_w] = foreground
    return out


# ---------------------------------------------------------------- render


def _even(value: float) -> int:
    return max(2, round(value / 2) * 2)


def _decode_size(src_w: int, src_h: int, layout: ClipLayout, settings: Settings) -> tuple[int, int]:
    """Tamanho em que o ffmpeg entrega os frames: reduz fontes grandes (4K)
    logo na decodificação para não trafegar pixels que vão ser descartados."""
    max_h = settings.vertical_height if layout == ClipLayout.VERTICAL else 1080
    if src_h <= max_h:
        return _even(src_w), _even(src_h)
    return _even(src_w * max_h / src_h), max_h


def render_clip(
    request: RenderRequest,
    out_path: Path,
    settings: Settings,
    *,
    on_progress: Callable[[float], None] | None = None,
) -> Path:
    """Gera o corte em `out_path`. Formato original sem legenda usa o caminho
    rápido (só ffmpeg); qualquer outra combinação passa pelo pipeline de frames."""
    if request.layout == ClipLayout.ORIGINAL and not request.burn_subtitles:
        tmp = cut_clip(request.video_path, request.start_time, request.end_time)
        tmp.replace(out_path)
        return out_path

    import cv2

    duration = request.end_time - request.start_time
    fps = settings.render_fps
    total_frames = max(1, round(duration * fps))

    src_w, src_h = probe_display_size(request.video_path)
    dec_w, dec_h = _decode_size(src_w, src_h, request.layout, settings)
    blur_layout: BlurBackgroundLayout | None = None
    track = [(0.0, 0.5)]
    if request.layout == ClipLayout.VERTICAL and settings.vertical_style == "blur_background":
        out_w, out_h = settings.vertical_width, settings.vertical_height
        blur_layout = blur_background_layout(dec_w, dec_h, out_w, out_h, settings)
    elif request.layout == ClipLayout.VERTICAL:
        out_w, out_h = settings.vertical_width, settings.vertical_height
        samples = detect_face_samples(
            request.video_path,
            request.start_time,
            request.end_time,
            model_path=settings.face_model_path,
            sample_fps=settings.face_sample_fps,
            min_score=settings.face_min_score,
        )
        track = smooth_track(samples, dead_zone=settings.reframe_dead_zone, smoothing=settings.reframe_smoothing)
    else:
        out_w, out_h = dec_w, dec_h

    pages = (
        build_caption_pages(
            request.words,
            request.start_time,
            request.end_time,
            max_words=settings.caption_max_words,
            max_chars=settings.caption_max_chars,
            always_visible=settings.caption_always_visible,
        )
        if request.burn_subtitles
        else []
    )
    captions = CaptionRenderer(out_w, out_h, settings)
    title = (
        render_title(request.title, out_w, out_h, settings)
        if request.title and settings.title_enabled and request.layout == ClipLayout.VERTICAL
        else None
    )
    logo = render_logo(settings.clip_logo_path, out_w) if settings.clip_logo_path else None

    reader_cmd = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-ss",
        f"{request.start_time:.3f}",
        "-i",
        str(request.video_path),
        "-t",
        f"{duration:.3f}",
        "-vf",
        f"fps={fps},scale={dec_w}:{dec_h}",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    writer_cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{out_w}x{out_h}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-ss",
        f"{request.start_time:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(request.video_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(out_path),
    ]

    frame_bytes = dec_w * dec_h * 3
    title_fade = 0.3
    with tempfile.TemporaryFile() as reader_err, tempfile.TemporaryFile() as writer_err:
        reader = subprocess.Popen(reader_cmd, stdout=subprocess.PIPE, stderr=reader_err)
        writer = subprocess.Popen(writer_cmd, stdin=subprocess.PIPE, stderr=writer_err)
        assert reader.stdout is not None and writer.stdin is not None
        index = 0
        try:
            while True:
                buf = reader.stdout.read(frame_bytes)
                if len(buf) < frame_bytes:
                    break
                frame = np.frombuffer(buf, dtype=np.uint8).reshape(dec_h, dec_w, 3)
                t = index / fps

                if blur_layout is not None:
                    out = compose_blur_background(frame, blur_layout)
                elif request.layout == ClipLayout.VERTICAL:
                    x, y, cw, ch = crop_box(dec_w, dec_h, position_at(track, t), out_aspect=out_w / out_h)
                    out = cv2.resize(frame[y : y + ch, x : x + cw], (out_w, out_h), interpolation=cv2.INTER_LINEAR)
                else:
                    out = frame.copy()

                if logo is not None:
                    blend(out, logo)
                if title is not None and t < settings.title_duration_seconds:
                    remaining = settings.title_duration_seconds - t
                    blend(out, title, opacity=min(1.0, remaining / title_fade, (t + 1 / fps) / title_fade))
                state = active_caption(pages, t)
                if state is not None:
                    blend(out, captions.render(pages, *state))

                writer.stdin.write(out.tobytes())
                index += 1
                if on_progress and index % fps == 0:
                    on_progress(min(index / total_frames, 1.0))
        except BrokenPipeError:
            pass  # writer morreu — o erro real vem do stderr dele, abaixo
        finally:
            reader.stdout.close()
            reader.wait()
            with contextlib.suppress(BrokenPipeError):
                writer.stdin.close()
            writer.wait()

        if writer.returncode != 0 or reader.returncode != 0 or index == 0:
            reader_err.seek(0)
            writer_err.seek(0)
            detail = (writer_err.read() or reader_err.read()).decode(errors="replace")[-2000:]
            out_path.unlink(missing_ok=True)
            raise RuntimeError(f"Falha ao renderizar o corte: {detail or 'nenhum frame decodificado'}")

    logger.info(
        "clip_rendered",
        extra={
            "layout": request.layout.value,
            "style": settings.vertical_style,
            "frames": index,
            "caption_states": len(captions._cache),
        },
    )
    if on_progress:
        on_progress(1.0)
    return out_path
