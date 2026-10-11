import numpy as np
import pytest

from app.pipeline.reframe import FaceSample, _pick_face_cx, crop_box, position_at, smooth_track
from app.pipeline.render import Overlay, blend


def _samples(values: list[float | None], fps: float = 2.0) -> list[FaceSample]:
    return [FaceSample(t=i / fps, cx=v) for i, v in enumerate(values)]


def test_no_faces_falls_back_to_center():
    track = smooth_track(_samples([None, None, None]))
    assert all(cx == 0.5 for _, cx in track)


def test_missing_samples_hold_last_known_position():
    track = smooth_track(_samples([0.3, 0.3, None, None, 0.3]), smoothing=1.0)
    assert all(cx == pytest.approx(0.3) for _, cx in track)


def test_leading_gap_uses_first_detection():
    track = smooth_track(_samples([None, None, 0.7, 0.7, 0.7]), smoothing=1.0)
    assert track[0][1] == pytest.approx(0.7)


def test_dead_zone_ignores_small_jitter():
    track = smooth_track(_samples([0.50, 0.53, 0.48, 0.52, 0.49, 0.51]), dead_zone=0.06)
    assert all(cx == pytest.approx(0.5) for _, cx in track)


def test_isolated_outlier_is_removed_by_median():
    track = smooth_track(_samples([0.4, 0.4, 0.4, 0.95, 0.4, 0.4, 0.4]), smoothing=1.0)
    assert max(cx for _, cx in track) == pytest.approx(0.4)


def test_camera_follows_sustained_move_smoothly():
    track = smooth_track(_samples([0.2] * 3 + [0.8] * 12), dead_zone=0.05, smoothing=0.35)
    positions = [cx for _, cx in track]
    steps = [b - a for a, b in zip(positions, positions[1:], strict=False)]
    assert all(step >= 0 for step in steps)  # nunca volta
    assert max(steps) < 0.6 * 0.35 + 1e-9  # sem salto
    assert positions[-1] > 0.7  # chega perto do alvo


def test_position_at_interpolates_and_clamps():
    track = [(0.0, 0.2), (1.0, 0.6)]
    assert position_at(track, -1) == 0.2
    assert position_at(track, 0.5) == pytest.approx(0.4)
    assert position_at(track, 5) == 0.6


def test_crop_box_landscape_follows_cx_and_stays_inside():
    assert crop_box(1920, 1080, 0.5) == (656, 0, 608, 1080)
    assert crop_box(1920, 1080, 0.0)[0] == 0
    x, _, w, _ = crop_box(1920, 1080, 1.0)
    assert x + w == 1920


def test_crop_box_portrait_source_crops_vertically():
    x, y, w, h = crop_box(1080, 2400, 0.3)
    assert (x, w) == (0, 1080)
    assert h == 1920 and y == (2400 - 1920) // 2


def test_pick_face_prefers_largest_confident_face():
    faces = np.array(
        [
            [10, 10, 20, 20] + [0] * 10 + [0.99],  # pequeno
            [300, 50, 120, 120] + [0] * 10 + [0.9],  # grande
            [500, 50, 200, 200] + [0] * 10 + [0.3],  # grande mas sem confiança
        ],
        dtype=np.float32,
    )
    assert _pick_face_cx(faces, 640, min_score=0.6) == pytest.approx(360 / 640)
    assert _pick_face_cx(None, 640, min_score=0.6) is None


def test_blend_clips_overlay_at_frame_edges():
    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    rgb = np.full((4, 4, 3), 200, dtype=np.float32)
    alpha = np.ones((4, 4, 1), dtype=np.float32)
    blend(frame, Overlay(rgb=rgb, alpha=alpha, x=8, y=-2))
    assert frame[0:2, 8:10].min() == 200
    assert frame[2:, :].max() == 0 and frame[:, :8].max() == 0
