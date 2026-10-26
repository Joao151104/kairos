"""Compara os cortes escolhidos pelo app com os cortes escolhidos por uma pessoa.

Uso:
    python scripts/evaluate_ranking.py eval/ground_truth.json [--iou 0.5]

Formato do gabarito (ver eval/ground_truth.example.json):
    [{"video_id": "<uuid do vídeo no app>", "label": "Culto 12/10",
      "human_clips": [{"start": 812.0, "end": 870.5}, ...]}]

Lê do banco configurado (DATABASE_URL / padrão do app) os segmentos com
status SELECTED de cada vídeo — então rode o funil antes ("Pontuar segmentos").
"""

import argparse
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import SessionLocal  # noqa: E402
from app.evaluation import evaluate  # noqa: E402
from app.models import Segment, SegmentStatus  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("--iou", type=float, default=0.5, help="IoU mínimo para considerar acerto (padrão 0.5)")
    args = parser.parse_args()

    entries = json.loads(args.ground_truth.read_text(encoding="utf-8"))
    db = SessionLocal()
    totals = {"hits": 0, "k": 0, "human": 0, "iou_sum": 0.0}
    try:
        print(f"{'vídeo':<28} {'P@k':>6} {'recall':>7} {'IoU médio':>10}  acertos")
        for entry in entries:
            selected = (
                db.query(Segment)
                .filter(Segment.video_id == uuid.UUID(entry["video_id"]), Segment.status == SegmentStatus.SELECTED)
                .order_by(Segment.claude_rank)
                .all()
            )
            predicted = [(s.start_time, s.end_time) for s in selected]
            human = [(c["start"], c["end"]) for c in entry["human_clips"]]
            result = evaluate(predicted, human, iou_threshold=args.iou)

            label = entry.get("label", entry["video_id"])[:28]
            print(
                f"{label:<28} {result.precision_at_k:>6.2f} {result.recall:>7.2f} "
                f"{result.mean_best_iou:>10.2f}  {result.hits}/{result.k}"
            )
            totals["hits"] += result.hits
            totals["k"] += result.k
            totals["human"] += len(human)
            totals["iou_sum"] += result.mean_best_iou * len(human)
    finally:
        db.close()

    if totals["k"] and totals["human"]:
        print(
            f"\nTOTAL: {totals['hits']} de {totals['k']} cortes do app coincidem com a escolha humana "
            f"(P@k {totals['hits'] / totals['k']:.2f}, recall {totals['hits'] / totals['human']:.2f}, "
            f"IoU médio {totals['iou_sum'] / totals['human']:.2f})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
