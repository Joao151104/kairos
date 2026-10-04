"""Scoring de segmentos por áudio (energia vocal + variação de pitch), via librosa.

IMPORTANTE: este é um sinal de REFORÇO, não decisivo sozinho. Um trecho com
voz alta e entonação variada não é necessariamente um bom corte (pode ser
barulho, tosse, música) — por isso ele entra só como uma feature de peso
baixo no local_score (ver local_score_weight_audio em app/config.py e
app/pipeline/local_scoring.py), não como critério isolado.
"""

import logging
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

# Faixas heurísticas para normalizar RMS e desvio-padrão de pitch (Hz) em 0-10.
# Calibradas para fala normal gravada em ambiente de igreja; ajuste se notar
# que a maioria dos segmentos satura em 0 ou 10.
RMS_LOW, RMS_HIGH = 0.01, 0.15
PITCH_STD_LOW, PITCH_STD_HIGH = 5.0, 60.0


def _normalize(value: float, low: float, high: float) -> float:
    if high <= low:
        return 0.0
    clipped = max(low, min(high, value))
    return (clipped - low) / (high - low) * 10


def score_segment_audio(audio_path: Path, start_time: float, end_time: float) -> float:
    """Carrega apenas a janela [start_time, end_time] do arquivo de áudio (via
    offset/duration do librosa, sem ler o WAV inteiro) e retorna um índice 0-10
    combinando energia vocal (RMS) e variação de entonação (desvio-padrão do pitch)."""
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
