"""Tempo de cada etapa e custo do LLM, salvos em video.pipeline_metrics."""

import logging
from contextlib import contextmanager

from app.logging_config import log_duration
from app.models.video import Video


def _update(video: Video, section: str, values: dict) -> None:
    # reatribui o dict: coluna JSON não detecta mutação in-place
    metrics = dict(video.pipeline_metrics or {})
    metrics[section] = {**metrics.get(section, {}), **values}
    video.pipeline_metrics = metrics


@contextmanager
def track_step(video: Video, step: str, logger: logging.Logger, **extra):
    # não faz commit
    with log_duration(logger, step, video_id=str(video.id), **extra) as timing:
        yield timing
    _update(video, "steps", {step: timing.ms})


def record_llm_usage(video: Video, usage: dict) -> None:
    _update(video, "llm", usage)
