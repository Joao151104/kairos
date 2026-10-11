"""Métricas por vídeo (tempo de cada etapa, uso/custo do LLM), persistidas em
`video.pipeline_metrics` para aparecerem na tela "Como os cortes foram
escolhidos" e no README ("1h30 de culto em X min, custo Y")."""

import logging
from contextlib import contextmanager

from app.logging_config import log_duration
from app.models.video import Video


def _update(video: Video, section: str, values: dict) -> None:
    # Reatribui o dict inteiro: colunas JSON do SQLAlchemy não rastreiam mutação in-place.
    metrics = dict(video.pipeline_metrics or {})
    metrics[section] = {**metrics.get(section, {}), **values}
    video.pipeline_metrics = metrics


@contextmanager
def track_step(video: Video, step: str, logger: logging.Logger, **extra):
    """log_duration + grava a duração (ms) em pipeline_metrics.steps[step].
    Não faz commit — fica para o commit natural da etapa."""
    with log_duration(logger, step, video_id=str(video.id), **extra) as timing:
        yield timing
    _update(video, "steps", {step: timing.ms})


def record_llm_usage(video: Video, usage: dict) -> None:
    _update(video, "llm", usage)
