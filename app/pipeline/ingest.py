"""Extração de áudio e metadados com ffmpeg/ffprobe."""

import json
import logging
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.video import Video, VideoStatus
from app.pipeline.metrics import track_step

logger = logging.getLogger(__name__)


@dataclass
class VideoMetadata:
    duration_seconds: float
    width: int | None
    height: int | None
    fps: float | None


def probe_video_metadata(video_path: Path) -> VideoMetadata:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(video_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(result.stdout)
    duration = float(data["format"]["duration"])

    width = height = None
    fps = None
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            width = stream.get("width")
            height = stream.get("height")
            rate = stream.get("r_frame_rate")  # ex: "30000/1001"
            if rate:
                num, _, den = rate.partition("/")
                den = den or "1"
                if float(den) > 0:
                    fps = float(num) / float(den)
            break

    return VideoMetadata(duration_seconds=duration, width=width, height=height, fps=fps)


def extract_audio(video_path: Path, output_wav_path: Path) -> None:
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        str(output_wav_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg falhou ao extrair áudio de {video_path}: {result.stderr[-2000:]}")


def preprocess_audio(
    input_wav_path: Path,
    output_wav_path: Path,
    *,
    denoise: bool = True,
    highpass_freq: int = 100,
    lowpass_freq: int = 8000,
    apply_loudnorm: bool = True,
) -> None:
    """highpass/lowpass + afftdn + loudnorm. Desligado por padrão."""
    filters = [f"highpass=f={highpass_freq}", f"lowpass=f={lowpass_freq}"]
    if denoise:
        filters.append("afftdn=nr=12")
    if apply_loudnorm:
        filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")

    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_wav_path),
        "-af",
        ",".join(filters),
        "-ar",
        "16000",
        "-ac",
        "1",
        str(output_wav_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg falhou ao pré-processar áudio de {input_wav_path}: {result.stderr[-2000:]}")


def run_ingestion_and_transcription(video_id: uuid.UUID, db: Session) -> None:
    from app.config import get_settings
    from app.pipeline.transcribe import run_transcription

    settings = get_settings()
    video = db.get(Video, video_id)
    if video is None:
        logger.error("video_not_found", extra={"video_id": str(video_id)})
        return

    try:
        with track_step(video, "probe_metadata", logger):
            metadata = probe_video_metadata(Path(video.file_path))
        video.duration_seconds = metadata.duration_seconds
        video.width = metadata.width
        video.height = metadata.height
        video.fps = metadata.fps
        video.status = VideoStatus.PREPROCESSING
        db.commit()

        raw_audio_path = settings.audio_dir / f"{video_id}.raw.wav"

        with track_step(video, "extract_audio", logger):
            extract_audio(Path(video.file_path), raw_audio_path)

        audio_for_transcription = raw_audio_path
        if settings.preprocess_audio_enabled:
            preprocessed_audio_path = settings.audio_dir / f"{video_id}.wav"
            with track_step(video, "preprocess_audio", logger):
                preprocess_audio(raw_audio_path, preprocessed_audio_path)
            audio_for_transcription = preprocessed_audio_path

        video.audio_path = str(audio_for_transcription)
        video.status = VideoStatus.TRANSCRIBING
        video.transcription_progress = 0.0
        db.commit()

        run_transcription(video_id, audio_for_transcription, db)

    except Exception as exc:  # noqa: BLE001
        logger.exception("ingestion_pipeline_failed", extra={"video_id": str(video_id)})
        video.status = VideoStatus.FAILED
        video.error_message = str(exc)[:4000]
        db.commit()
        raise
