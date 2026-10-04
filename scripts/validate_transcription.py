#!/usr/bin/env python3
"""Script manual de validação: roda a transcrição de um vídeo de teste com e sem
o pré-processamento de reverb/ruído, e imprime um trecho lado a lado para
comparação visual, além do tempo gasto em cada etapa (extração, pré-
processamento, transcrição) para identificar o gargalo num vídeo de 1h30-2h.

Uso:
    python scripts/validate_transcription.py storage/videos/algum_culto.mp4
    python scripts/validate_transcription.py storage/videos/algum_culto.mp4 --excerpt-chars 800
"""

import argparse
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.logging_config import setup_logging  # noqa: E402
from app.pipeline.ingest import extract_audio, preprocess_audio, probe_video_metadata  # noqa: E402
from app.pipeline.transcribe import transcribe_audio  # noqa: E402

setup_logging()
logger = logging.getLogger("validate_transcription")


def timed_step(name: str, fn, *args, **kwargs):
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    elapsed = time.perf_counter() - start
    logger.info(f"{name}_done", extra={"step": name, "duration_s": round(elapsed, 2)})
    return result, elapsed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video_path", type=Path, help="Caminho para o .mp4 de teste")
    parser.add_argument(
        "--excerpt-chars", type=int, default=600, help="Quantos caracteres de transcrição mostrar lado a lado"
    )
    parser.add_argument("--workdir", type=Path, default=Path("storage/validation"), help="Diretório de trabalho")
    args = parser.parse_args()

    if not args.video_path.exists():
        parser.error(f"Arquivo não encontrado: {args.video_path}")

    args.workdir.mkdir(parents=True, exist_ok=True)
    raw_wav = args.workdir / "raw.wav"
    preprocessed_wav = args.workdir / "preprocessed.wav"

    timings: dict[str, float] = {}

    metadata, elapsed = timed_step("probe_metadata", probe_video_metadata, args.video_path)
    timings["probe_metadata"] = elapsed
    print(
        f"\nVídeo: {args.video_path.name} | duração={metadata.duration_seconds:.1f}s "
        f"| {metadata.width}x{metadata.height} @ {metadata.fps}fps\n"
    )

    _, elapsed = timed_step("extract_audio", extract_audio, args.video_path, raw_wav)
    timings["extract_audio"] = elapsed

    _, elapsed = timed_step("preprocess_audio", preprocess_audio, raw_wav, preprocessed_wav)
    timings["preprocess_audio"] = elapsed

    result_without, elapsed = timed_step("transcribe_without_preprocessing", transcribe_audio, raw_wav)
    timings["transcribe_without_preprocessing"] = elapsed

    result_with, elapsed = timed_step("transcribe_with_preprocessing", transcribe_audio, preprocessed_wav)
    timings["transcribe_with_preprocessing"] = elapsed

    n = args.excerpt_chars
    print("=" * 100)
    print(f"SEM pré-processamento (primeiros {n} caracteres):")
    print("-" * 100)
    print(result_without["full_text"][:n])
    print("\n" + "=" * 100)
    print(f"COM pré-processamento de reverb/ruído (primeiros {n} caracteres):")
    print("-" * 100)
    print(result_with["full_text"][:n])
    print("=" * 100)

    print("\nTempos por etapa (segundos):")
    for step, seconds in timings.items():
        print(f"  {step:38s} {seconds:8.2f}s")
    print(f"  {'TOTAL':38s} {sum(timings.values()):8.2f}s")


if __name__ == "__main__":
    main()
