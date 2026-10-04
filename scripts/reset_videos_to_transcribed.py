#!/usr/bin/env python3
"""Reseta vídeos para o estado logo após a transcrição, descartando qualquer
progresso de pontuação/seleção de segmentos.

Apaga os segments do vídeo (scoring, ranking, seleção) e limpa
Video.selection_funnel, deixando o status como TRANSCRIBED (se o vídeo já
tinha sido transcrito) para que o pipeline de scoring possa rodar de novo do
zero. Vídeos que ainda não terminaram a transcrição (UPLOADED,
PREPROCESSING, TRANSCRIBING) são deixados como estão.

Uso:
    python scripts/reset_videos_to_transcribed.py            # todos os vídeos elegíveis
    python scripts/reset_videos_to_transcribed.py --video-id 3
    python scripts/reset_videos_to_transcribed.py --dry-run
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import SessionLocal  # noqa: E402
from app.logging_config import setup_logging  # noqa: E402
from app.models.segment import Segment  # noqa: E402
from app.models.video import Video, VideoStatus  # noqa: E402

setup_logging()
logger = logging.getLogger("reset_videos_to_transcribed")

RESETTABLE_STATUSES = {
    VideoStatus.TRANSCRIBED,
    VideoStatus.FAILED,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video-id", type=int, help="Reseta apenas este vídeo (por padrão, reseta todos elegíveis)")
    parser.add_argument("--dry-run", action="store_true", help="Só mostra o que seria feito, sem alterar o banco")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        query = db.query(Video)
        if args.video_id is not None:
            query = query.filter(Video.id == args.video_id)
        videos = query.all()

        if args.video_id is not None and not videos:
            parser.error(f"Vídeo id={args.video_id} não encontrado")

        for video in videos:
            if video.status not in RESETTABLE_STATUSES:
                logger.info(
                    "video_skipped",
                    extra={"video_id": video.id, "status": video.status.value},
                )
                continue

            segment_count = db.query(Segment).filter(Segment.video_id == video.id).count()

            logger.info(
                "video_reset" + ("_dry_run" if args.dry_run else ""),
                extra={
                    "video_id": video.id,
                    "previous_status": video.status.value,
                    "segments_deleted": segment_count,
                },
            )

            if not args.dry_run:
                db.query(Segment).filter(Segment.video_id == video.id).delete()
                video.status = VideoStatus.TRANSCRIBED
                video.selection_funnel = None

        if not args.dry_run:
            db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    main()
