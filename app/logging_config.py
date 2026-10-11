import json
import logging
import sys
import time
from contextlib import contextmanager


class JSONFormatter(logging.Formatter):
    """Structured (JSON-lines) formatter so pipeline steps and timings are greppable."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key in (
                "name",
                "msg",
                "args",
                "levelname",
                "levelno",
                "pathname",
                "filename",
                "module",
                "exc_info",
                "exc_text",
                "stack_info",
                "lineno",
                "funcName",
                "created",
                "msecs",
                "relativeCreated",
                "thread",
                "threadName",
                "processName",
                "process",
                "taskName",
            ):
                continue
            payload[key] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def setup_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if root.handlers:
        return  # já configurado (evita handlers duplicados em reload/testes)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JSONFormatter())
    root.addHandler(handler)
    root.setLevel(level)


class Timing:
    """Preenchido por log_duration ao final do bloco (ms=None se ainda rodando ou falhou)."""

    ms: float | None = None


@contextmanager
def log_duration(logger: logging.Logger, step: str, **extra):
    """Loga início/fim de uma etapa do pipeline com duração em ms, para achar
    gargalos. Devolve um `Timing` com a duração depois que o bloco termina."""
    timing = Timing()
    start = time.perf_counter()
    logger.info(f"{step}_started", extra={"step": step, **extra})
    try:
        yield timing
    except Exception:
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.exception(f"{step}_failed", extra={"step": step, "duration_ms": round(elapsed_ms, 1), **extra})
        raise
    else:
        timing.ms = round((time.perf_counter() - start) * 1000, 1)
        logger.info(f"{step}_finished", extra={"step": step, "duration_ms": timing.ms, **extra})
