"""Exportação de um segmento individual pra edição externa: corta o trecho
do vídeo original em .mp4 (via ffmpeg, re-encode pra garantir corte preciso
no frame certo) e gera a legenda .srt correspondente a partir das palavras
com timestamp já armazenadas na transcrição (Transcript.words)."""

import subprocess
import tempfile
from pathlib import Path

MAX_WORDS_PER_CUE = 7


def cut_clip(video_path: Path, start_time: float, end_time: float) -> Path:
    duration = end_time - start_time
    out_fd, out_name = tempfile.mkstemp(suffix=".mp4")
    Path(out_name).unlink()  # só queríamos um nome único no diretório de temp do SO
    out_path = Path(out_name)

    result = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_time:.3f}",
            "-i",
            str(video_path),
            "-t",
            f"{duration:.3f}",
            "-avoid_negative_ts",
            "make_zero",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(out_path),
        ],
        capture_output=True,
        text=True,
    )
    import os

    os.close(out_fd)
    if result.returncode != 0:
        out_path.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg falhou ao cortar clipe: {result.stderr[-2000:]}")

    return out_path


def _format_srt_timestamp(seconds: float) -> str:
    seconds = max(0.0, seconds)
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def words_in_range(words: list[dict], start_time: float, end_time: float) -> list[dict]:
    """Palavras que têm qualquer sobreposição com [start_time, end_time) —
    usado tanto pra montar a legenda quanto pra recalcular o texto do
    segmento depois de um ajuste manual (nudge) de start/end."""
    return [w for w in words if w["end"] > start_time and w["start"] < end_time]


def extract_text(words: list[dict], start_time: float, end_time: float) -> str:
    return " ".join(w["word"].strip() for w in words_in_range(words, start_time, end_time)).strip()


def build_srt(words: list[dict], start_time: float, end_time: float) -> str:
    """Filtra as palavras que caem dentro de [start_time, end_time), realinha
    pra começar em 0 (o clipe cortado também começa em 0) e agrupa em cues de
    até MAX_WORDS_PER_CUE palavras."""
    relevant = words_in_range(words, start_time, end_time)

    cues: list[list[dict]] = []
    for word in relevant:
        if cues and len(cues[-1]) < MAX_WORDS_PER_CUE:
            cues[-1].append(word)
        else:
            cues.append([word])

    lines = []
    for i, cue in enumerate(cues, start=1):
        cue_start = max(cue[0]["start"], start_time) - start_time
        cue_end = min(cue[-1]["end"], end_time) - start_time
        text = " ".join(w["word"].strip() for w in cue)
        lines.append(f"{i}\n{_format_srt_timestamp(cue_start)} --> {_format_srt_timestamp(cue_end)}\n{text}\n")

    return "\n".join(lines)
