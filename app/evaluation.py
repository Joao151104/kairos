"""Avaliação do ranking contra uma escolha humana ("gabarito").

Um corte do app "acerta" um corte humano quando os dois se sobrepõem no tempo
com IoU (intersecção / união) >= `iou_threshold`. Cada corte humano só pode
ser acertado uma vez (casamento guloso pelo maior IoU).

Métricas por vídeo:
- precision@k: fração dos k cortes do app que batem com algum corte humano;
- recall: fração dos cortes humanos que o app encontrou;
- mean_best_iou: média, sobre os cortes humanos, do melhor IoU com qualquer
  corte do app (mede "chegou perto" mesmo quando não passa do limiar).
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
    matches: list[tuple[int, int, float]]  # (índice app, índice humano, iou)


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
