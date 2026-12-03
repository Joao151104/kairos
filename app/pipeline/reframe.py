"""Reenquadramento 9:16 seguindo o rosto do pregador (estilo face_crop).

Detecta o rosto (YuNet) em algumas amostras e transforma isso numa "câmera
virtual" que só se mexe quando o rosto sai de uma zona morta.
"""

import json
import logging
import statistics
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

DETECTION_WIDTH = 640
MEDIAN_WINDOW = 5


@dataclass(frozen=True)
class FaceSample:
    t: float
    cx: float | None  # 0-1; None quando não achou rosto


def probe_display_size(video_path: Path) -> tuple[int, int]:
    # já considerando a rotação de vídeos de celular
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height:stream_side_data=rotation:stream_tags=rotate",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    stream = json.loads(result.stdout)["streams"][0]
    width, height = int(stream["width"]), int(stream["height"])

    rotation = 0
    for side_data in stream.get("side_data_list", []):
        if "rotation" in side_data:
            rotation = int(side_data["rotation"])
    if not rotation and "rotate" in stream.get("tags", {}):
        rotation = int(stream["tags"]["rotate"])

    if abs(rotation) % 180 == 90:
        width, height = height, width
    return width, height


def _pick_face_cx(faces: np.ndarray | None, frame_width: int, min_score: float) -> float | None:
    # o pregador costuma ser o maior rosto
    if faces is None or len(faces) == 0:
        return None
    best = None
    best_weight = 0.0
    for face in faces:
        x, _y, w, h = face[:4]
        score = float(face[-1])
        if score < min_score:
            continue
        weight = float(w * h) * score
        if weight > best_weight:
            best_weight = weight
            best = (x + w / 2) / frame_width
    return None if best is None else float(min(max(best, 0.0), 1.0))


def detect_face_samples(
    video_path: Path,
    start_time: float,
    end_time: float,
    *,
    model_path: Path,
    sample_fps: float,
    min_score: float,
) -> list[FaceSample]:
    import cv2

    display_w, display_h = probe_display_size(video_path)
    det_w = DETECTION_WIDTH
    det_h = max(2, round(display_h * det_w / display_w / 2) * 2)

    duration = end_time - start_time
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-ss",
            f"{start_time:.3f}",
            "-i",
            str(video_path),
            "-t",
            f"{duration:.3f}",
            "-vf",
            f"fps={sample_fps},scale={det_w}:{det_h}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )

    detector = cv2.FaceDetectorYN.create(str(model_path), "", (det_w, det_h), score_threshold=min_score)
    frame_bytes = det_w * det_h * 3
    samples: list[FaceSample] = []
    index = 0
    assert proc.stdout is not None
    try:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            frame = np.frombuffer(buf, dtype=np.uint8).reshape(det_h, det_w, 3)
            _, faces = detector.detect(frame)
            samples.append(FaceSample(t=index / sample_fps, cx=_pick_face_cx(faces, det_w, min_score)))
            index += 1
    finally:
        proc.stdout.close()
        proc.wait()

    found = sum(1 for s in samples if s.cx is not None)
    logger.info("face_samples", extra={"samples": len(samples), "with_face": found})
    return samples


def smooth_track(
    samples: list[FaceSample],
    *,
    default: float = 0.5,
    dead_zone: float = 0.06,
    smoothing: float = 0.35,
) -> list[tuple[float, float]]:
    # buracos herdam a última posição, mediana tira detecções soltas e a
    # câmera só anda quando o alvo sai da zona morta (com EMA)
    if not samples:
        return [(0.0, default)]

    known = [s.cx for s in samples if s.cx is not None]
    if not known:
        return [(s.t, default) for s in samples]

    filled: list[float] = []
    last = known[0]
    for s in samples:
        if s.cx is not None:
            last = s.cx
        filled.append(last)

    half = MEDIAN_WINDOW // 2
    medianed = [statistics.median(filled[max(0, i - half) : i + half + 1]) for i in range(len(filled))]

    track: list[tuple[float, float]] = []
    camera = medianed[0]
    for s, target in zip(samples, medianed, strict=True):
        if abs(target - camera) > dead_zone:
            camera += (target - camera) * smoothing
        track.append((s.t, camera))
    return track


def position_at(track: list[tuple[float, float]], t: float) -> float:
    if t <= track[0][0]:
        return track[0][1]
    if t >= track[-1][0]:
        return track[-1][1]
    for (t0, x0), (t1, x1) in zip(track, track[1:], strict=False):
        if t0 <= t <= t1:
            if t1 == t0:
                return x1
            return x0 + (x1 - x0) * (t - t0) / (t1 - t0)
    return track[-1][1]


def crop_box(src_w: int, src_h: int, cx: float, *, out_aspect: float = 9 / 16) -> tuple[int, int, int, int]:
    if src_w / src_h > out_aspect:
        crop_w = min(src_w, round(src_h * out_aspect / 2) * 2)
        x = round(cx * src_w - crop_w / 2)
        x = min(max(x, 0), src_w - crop_w)
        return x, 0, crop_w, src_h
    crop_h = min(src_h, round(src_w / out_aspect / 2) * 2)
    y = (src_h - crop_h) // 2
    return 0, y, src_w, crop_h
