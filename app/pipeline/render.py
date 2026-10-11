"""Renderização do corte final: vertical 9:16 (ou formato original) com
legenda queimada palavra a palavra, título e logo opcionais.

Pipeline de frames em streaming, sem arquivos intermediários:

    ffmpeg (decodifica, fps fixo, rgb24) ──stdout──▶ Python ──stdin──▶ ffmpeg (x264 + áudio original)
                                                    │
                                                    ├─ recorte seguindo o rosto (reframe.py)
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
RENDER_VERSION = 1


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
            "reframe_dead_zone",
            "reframe_smoothing",
            "caption_font_weight",
            "caption_font_scale",
            "caption_max_words",
            "caption_max_chars",
            "caption_position",
            "caption_uppercase",
            "caption_color",
            "caption_highlight_color",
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
        self.stroke = max(2, round(self.font_size * 0.09))
        self.color = _hex_to_rgb(settings.caption_color)
        self.highlight = _hex_to_rgb(settings.caption_highlight_color)
        self._cache: dict[tuple[int, int], Overlay] = {}

    def render(self, pages: list[CaptionPage], page_index: int, word_index: int) -> Overlay:
        key = (page_index, word_index)
        if key not in self._cache:
            self._cache[key] = self._draw(pages[page_index], word_index)
        return self._cache[key]

    def _draw(self, page: CaptionPage, active: int) -> Overlay:
        from PIL import Image, ImageDraw

        words = [w.text.upper() if self.settings.caption_uppercase else w.text for w in page.words]
        measure = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        space = measure.textlength(" ", font=self.font)
        max_width = self.width * 0.86
        lines = _wrap_words(measure, words, self.font, max_width, space)

        ascent, descent = self.font.getmetrics()
        line_height = round((ascent + descent) * 1.12)
        pad = self.stroke * 2
        box_w = round(max_width) + pad * 2
        box_h = line_height * len(lines) + pad * 2

        image = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        for line_no, indices in enumerate(lines):
            line_width = sum(draw.textlength(words[i], font=self.font) for i in indices) + space * (len(indices) - 1)
            cursor = (box_w - line_width) / 2
            y = pad + line_no * line_height
            for i in indices:
                fill = self.highlight if i == active else self.color
                draw.text(
                    (cursor, y), words[i], font=self.font, fill=fill, stroke_width=self.stroke, stroke_fill=(0, 0, 0)
                )
                cursor += draw.textlength(words[i], font=self.font) + space

        x = (self.width - box_w) // 2
        y = round(self.height * self.settings.caption_position - box_h / 2)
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
    if request.layout == ClipLayout.VERTICAL:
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
        track = [(0.0, 0.5)]

    pages = (
        build_caption_pages(
            request.words,
            request.start_time,
            request.end_time,
            max_words=settings.caption_max_words,
            max_chars=settings.caption_max_chars,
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

                if request.layout == ClipLayout.VERTICAL:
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
        extra={"layout": request.layout.value, "frames": index, "caption_states": len(captions._cache)},
    )
    if on_progress:
        on_progress(1.0)
    return out_path
