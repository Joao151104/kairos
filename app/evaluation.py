"""Compara os cortes do app com um gabarito humano.

Um corte acerta quando o IoU no tempo passa de `iou_threshold`; cada corte
humano só conta uma vez.
"""

from dataclasses import dataclass

Interval = tuple[float, float]


def iou(a: Interval, b: Interval) -> float:
    intersection = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    union = max(a[1], b[1]) - min(a[0], b[0])
    return intersection / union if union > 0 else 0.0


@dataclass(frozen=True)
class EvalResult:
    k: int
    hits: int
    precision_at_k: float
    recall: float
    mean_best_iou: float
    matches: list[tuple[int, int, float]]  # (app, humano, iou)


def evaluate(predicted: list[Interval], human: list[Interval], *, iou_threshold: float = 0.5) -> EvalResult:
    pairs = sorted(
        ((iou(p, h), pi, hi) for pi, p in enumerate(predicted) for hi, h in enumerate(human)),
        reverse=True,
    )
    used_pred: set[int] = set()
    used_human: set[int] = set()
    matches: list[tuple[int, int, float]] = []
    for score, pi, hi in pairs:
        if score < iou_threshold:
            break
        if pi in used_pred or hi in used_human:
            continue
        used_pred.add(pi)
        used_human.add(hi)
        matches.append((pi, hi, round(score, 3)))

    best = [max((iou(p, h) for p in predicted), default=0.0) for h in human]
    return EvalResult(
        k=len(predicted),
        hits=len(matches),
        precision_at_k=len(matches) / len(predicted) if predicted else 0.0,
        recall=len(matches) / len(human) if human else 0.0,
        mean_best_iou=sum(best) / len(best) if best else 0.0,
        matches=sorted(matches),
    )
