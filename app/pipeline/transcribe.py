"""Transcrição forçando pt-BR e capturando timestamps por palavra.

No macOS (Apple Silicon) usa mlx-whisper pra aproveitar aceleração Metal/ANE.
Em outras plataformas (Windows/Linux/Intel Mac) usa faster-whisper (CPU/CUDA
via ctranslate2), já que mlx-whisper não roda fora de Apple Silicon. Ambos os
caminhos retornam o mesmo formato de dict (ver `transcribe_audio`).

O idioma é forçado (não usamos autodetecção) porque trechos com música/hinos
tendem a confundir a detecção automática de idioma do Whisper.
"""

import json
import logging
import platform
import sys
import types
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.transcript import Transcript
from app.models.video import Video, VideoStatus
from app.pipeline.metrics import track_step

logger = logging.getLogger(__name__)

# Só grava progresso no banco a cada avanço >= 1%, pra não disparar um commit
# a cada poucos frames processados (mlx-whisper atualiza a barra em passos
# pequenos — sem throttle isso viraria centenas de commits por transcrição).
PROGRESS_COMMIT_STEP = 0.01


@contextmanager
def _capture_mlx_progress(on_progress: Callable[[float], None] | None):
    """mlx-whisper não expõe um callback de progresso — só a barra tqdm
    interna (ver mlx_whisper/transcribe.py, total=content_frames em número de
    frames de áudio). Substitui temporariamente só o nome `tqdm` usado DENTRO
    do módulo mlx_whisper.transcribe (não o pacote tqdm global, que outras
    libs podem estar usando ao mesmo tempo) por uma versão que também
    repassa a fração concluída pro callback — a barra continua aparecendo
    normalmente no terminal."""
    if on_progress is None:
        yield
        return

    # import mlx_whisper.transcribe as x pega o NOME `transcribe` do pacote
    # mlx_whisper (que o __init__.py reatribui pra função pública, via
    # `from .transcribe import transcribe`), não o submódulo — por isso o
    # submódulo de verdade é buscado direto em sys.modules.
    import mlx_whisper.transcribe  # noqa: F401 - garante que o submódulo foi importado
    import tqdm as tqdm_module

    mlx_transcribe_module = sys.modules["mlx_whisper.transcribe"]
    real_tqdm_cls = tqdm_module.tqdm

    class _ProgressCapturingTqdm(real_tqdm_cls):
        def update(self, n=1):
            super().update(n)
            if self.total:
                on_progress(min(1.0, self.n / self.total))

    original_tqdm_ref = mlx_transcribe_module.tqdm
    mlx_transcribe_module.tqdm = types.SimpleNamespace(tqdm=_ProgressCapturingTqdm)
    try:
        yield
    finally:
        mlx_transcribe_module.tqdm = original_tqdm_ref


def _ensure_mlx_weights_alias(repo_id: str) -> None:
    """Alguns repos mlx-community publicam os pesos como 'model.safetensors',
    mas o mlx-whisper 0.4.3 só procura 'weights.safetensors' ou 'weights.npz'
    e quebra com um ValueError enganoso (parece erro de zip corrompido).
    Cria um symlink de compatibilidade no cache local do HF quando precisa."""
    from huggingface_hub import snapshot_download

    local_path = Path(snapshot_download(repo_id=repo_id))
    expected = local_path / "weights.safetensors"
    fallback = local_path / "weights.npz"
    actual = local_path / "model.safetensors"

    if not expected.exists() and not fallback.exists() and actual.exists():
        expected.symlink_to(actual)
        logger.info("mlx_weights_alias_created", extra={"repo": repo_id})


def _uses_mlx() -> bool:
    return sys.platform == "darwin" and platform.machine() == "arm64"


def transcribe_audio(audio_path: Path, *, on_progress: Callable[[float], None] | None = None) -> dict:
    """Roda o Whisper sobre o arquivo de áudio e retorna o resultado bruto
    (mesmo formato que é salvo em storage/transcripts/{video_id}.json).

    `on_progress`, se passado, é chamado com uma fração 0.0-1.0 conforme a
    transcrição avança. Escolhe o backend (mlx-whisper vs faster-whisper)
    conforme a plataforma — ver `_uses_mlx`."""
    if _uses_mlx():
        return _transcribe_audio_mlx(audio_path, on_progress=on_progress)
    return _transcribe_audio_faster_whisper(audio_path, on_progress=on_progress)


def _transcribe_audio_mlx(audio_path: Path, *, on_progress: Callable[[float], None] | None = None) -> dict:
    import mlx_whisper

    settings = get_settings()
    logger.info(
        "loading_whisper_model",
        extra={"model": settings.whisper_model, "backend": "mlx-whisper"},
    )
    _ensure_mlx_weights_alias(settings.whisper_model)
    with _capture_mlx_progress(on_progress):
        result = mlx_whisper.transcribe(
            str(audio_path),
            path_or_hf_repo=settings.whisper_model,
            language=settings.whisper_language,
            word_timestamps=True,
            # verbose=False (não None) é o que liga a barra de progresso tqdm do
            # mlx-whisper baseada em frames de áudio já processados — útil pra
            # acompanhar cultos longos no terminal onde a API está rodando.
            verbose=False,
            # condition_on_previous_text=False: evita que um trecho mal-decodificado
            # (silêncio, ruído, pausa longa) vire um loop de repetição que se
            # autoalimenta pelo resto do áudio — sem isso, um erro de decodificação
            # em um segmento contamina o contexto de todos os segmentos seguintes.
            condition_on_previous_text=False,
            # NOTA: hallucination_silence_threshold foi testado e revertido — em teste
            # real ele causou um problema pior: tratou trechos de fala de verdade como
            # "silêncio com alucinação" e pulou ~28s a cada ~30s, descartando quase todo
            # o conteúdo (656 palavras num culto de 43min que deveria ter uns 5000+).
            # Não reative sem validar de novo com cuidado.
        )

    segments = []
    words = []
    for segment in result["segments"]:
        segment_words = [
            {
                "word": w["word"].strip(),
                "start": w["start"],
                "end": w["end"],
                "confidence": w["probability"],
            }
            for w in segment.get("words", [])
        ]
        words.extend(segment_words)
        segments.append(
            {
                "start": segment["start"],
                "end": segment["end"],
                "text": segment["text"].strip(),
                "words": segment_words,
            }
        )

    return {
        "language": result.get("language", settings.whisper_language),
        "duration": segments[-1]["end"] if segments else 0.0,
        "model": settings.whisper_model,
        "full_text": result["text"].strip(),
        "words": words,
        "segments": segments,
    }


def _load_wav_16k_mono(audio_path: Path):
    """Lê o WAV que o ingest já gerou (ffmpeg: PCM 16-bit, mono, 16 kHz) direto
    para float32. Passar o array evita o `decode_audio` do faster-whisper, que
    depende do PyAV e quebra com versões novas (PyAV 19 removeu `metadata_errors`)."""
    import wave

    import numpy as np

    with wave.open(str(audio_path), "rb") as wav:
        if wav.getsampwidth() != 2 or wav.getnchannels() != 1 or wav.getframerate() != 16000:
            raise RuntimeError(
                f"Áudio inesperado em {audio_path.name}: esperado PCM 16-bit mono 16 kHz, "
                f"veio {wav.getsampwidth() * 8}-bit, {wav.getnchannels()} canal(is), {wav.getframerate()} Hz"
            )
        frames = wav.readframes(wav.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def _transcribe_audio_faster_whisper(audio_path: Path, *, on_progress: Callable[[float], None] | None = None) -> dict:
    """Backend usado fora de Apple Silicon (Windows/Linux/Intel Mac). faster-whisper
    não expõe um callback de progresso nativo — os segmentos são gerados
    incrementalmente, então usamos `segment.end / duration_total` como fração."""
    from faster_whisper import WhisperModel

    settings = get_settings()
    logger.info(
        "loading_whisper_model",
        extra={"model": settings.whisper_model_faster_whisper, "backend": "faster-whisper"},
    )
    model = WhisperModel(settings.whisper_model_faster_whisper, device="auto", compute_type="auto")
    result_segments, info = model.transcribe(
        _load_wav_16k_mono(audio_path),
        language=settings.whisper_language,
        word_timestamps=True,
        condition_on_previous_text=False,
    )

    segments = []
    words = []
    for segment in result_segments:
        segment_words = [
            {
                "word": w.word.strip(),
                "start": w.start,
                "end": w.end,
                "confidence": w.probability,
            }
            for w in (segment.words or [])
        ]
        words.extend(segment_words)
        segments.append(
            {
                "start": segment.start,
                "end": segment.end,
                "text": segment.text.strip(),
                "words": segment_words,
            }
        )
        if on_progress is not None and info.duration:
            on_progress(min(1.0, segment.end / info.duration))

    if on_progress is not None:
        on_progress(1.0)

    return {
        "language": info.language or settings.whisper_language,
        "duration": segments[-1]["end"] if segments else 0.0,
        "model": settings.whisper_model_faster_whisper,
        "full_text": " ".join(s["text"] for s in segments),
        "words": words,
        "segments": segments,
    }


def save_transcript_json(video_id: uuid.UUID, raw_result: dict) -> Path:
    settings = get_settings()
    path = settings.transcripts_dir / f"{video_id}.json"
    path.write_text(json.dumps(raw_result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_transcription(video_id: uuid.UUID, audio_path: Path, db: Session) -> None:
    video = db.get(Video, video_id)
    if video is None:
        logger.error("video_not_found", extra={"video_id": str(video_id)})
        return

    last_saved_progress = 0.0

    def _on_progress(fraction: float) -> None:
        nonlocal last_saved_progress
        if fraction < 1.0 and fraction - last_saved_progress < PROGRESS_COMMIT_STEP:
            return
        last_saved_progress = fraction
        video.transcription_progress = fraction
        db.commit()

    with track_step(video, "transcribe_audio", logger):
        raw_result = transcribe_audio(audio_path, on_progress=_on_progress)

    save_transcript_json(video_id, raw_result)

    existing = db.query(Transcript).filter(Transcript.video_id == video_id).one_or_none()
    if existing is not None:
        db.delete(existing)
        db.flush()

    transcript = Transcript(
        video_id=video_id,
        full_text=raw_result["full_text"],
        words=raw_result["words"],
        model_used=raw_result["model"],
        language=raw_result["language"],
    )
    db.add(transcript)

    video.status = VideoStatus.TRANSCRIBED
    video.transcription_progress = 1.0
    db.commit()
