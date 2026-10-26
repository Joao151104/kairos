import pytest

from app.evaluation import evaluate, iou


def test_iou():
    assert iou((0, 10), (0, 10)) == 1.0
    assert iou((0, 10), (5, 15)) == pytest.approx(5 / 15)
    assert iou((0, 10), (20, 30)) == 0.0


def test_perfect_match():
    result = evaluate([(0, 10), (50, 60)], [(50, 60), (0, 10)])
    assert result.hits == 2 and result.precision_at_k == 1.0 and result.recall == 1.0


def test_each_human_clip_matches_only_once():
    # dois cortes do app em cima do mesmo corte humano: só um conta
    result = evaluate([(0, 10), (1, 11)], [(0, 10)], iou_threshold=0.5)
    assert result.hits == 1
    assert result.precision_at_k == 0.5
    assert result.recall == 1.0


def test_below_threshold_counts_only_in_mean_best_iou():
    result = evaluate([(0, 10)], [(8, 18)], iou_threshold=0.5)
    assert result.hits == 0
    assert result.mean_best_iou == pytest.approx(2 / 18)


def test_empty_inputs():
    assert evaluate([], [(0, 1)]).precision_at_k == 0.0
    assert evaluate([(0, 1)], []).recall == 0.0
