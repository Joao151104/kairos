"""Score de áudio (energia + variação de pitch). Peso baixo no score local:
voz alta não quer dizer corte bom.
"""

import logging
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

# calibrado com áudio de igreja
RMS_LOW, RMS_HIGH = 0.01, 0.15
PITCH_STD_LOW, PITCH_STD_HIGH = 5.0, 60.0


def _normalize(value: float, low: float, high: float) -> float:
    if high <= low:
        return 0.0
    clipped = max(low, min(high, value))
    return (clipped - low) / (high - low) * 10


def score_segment_audio(audio_path: Path, start_time: float, end_time: float) -> float:
    # lê só a janela pedida, não o WAV inteiro
    import librosa

    duration = end_time - start_time
    y, sr = librosa.load(str(audio_path), sr=16000, offset=start_time, duration=duration, mono=True)
    if y.size == 0:
        return 0.0

    rms_mean = float(np.mean(librosa.feature.rms(y=y)[0]))

    f0 = librosa.yin(y, fmin=librosa.note_to_hz("C2"), fmax=librosa.note_to_hz("C6"), sr=sr)
    f0_valid = f0[np.isfinite(f0)]
    pitch_std = float(np.std(f0_valid)) if f0_valid.size > 0 else 0.0

    energy_score = _normalize(rms_mean, RMS_LOW, RMS_HIGH)
    pitch_score = _normalize(pitch_std, PITCH_STD_LOW, PITCH_STD_HIGH)

    return round((energy_score + pitch_score) / 2, 2)
