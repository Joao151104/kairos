import uuid
from pathlib import Path

import pytest

from app.config import get_settings
from app.jobs import queue
from app.jobs.worker import process_available
from app.models import Job, JobStatus, JobType, Segment, SegmentStatus, Transcript, Video, VideoStatus

WORDS = [
    {"word": " Deus", "start": 10.0, "end": 10.3},
    {"word": " é", "start": 10.4, "end": 10.5},
    {"word": " fiel.", "start": 10.6, "end": 11.0},
    {"word": " Amém", "start": 30.0, "end": 30.4},
]


@pytest.fixture
def transcribed_video(db, tmp_path) -> Video:
    source = tmp_path / "culto.mp4"
    source.write_bytes(b"fake")
    video = Video(
        filename="culto.mp4",
        file_path=str(source),
        status=VideoStatus.TRANSCRIBED,
        duration_seconds=120.0,
    )
    db.add(video)
    db.flush()
    db.add(Transcript(video_id=video.id, full_text="Deus é fiel. Amém", words=WORDS, model_used="t", language="pt"))
    db.add(Segment(video_id=video.id, start_time=5.0, end_time=40.0, text="Deus é fiel. Amém"))
    db.commit()
    db.refresh(video)
    return video


def _segment(db, video: Video) -> Segment:
    return db.query(Segment).filter(Segment.video_id == video.id).one()


# ---------------------------------------------------------------- básicos


def test_health_and_system(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert "native_picker" in client.get("/system").json()


def test_unknown_video_returns_404(client, db):
    assert client.get(f"/videos/{uuid.uuid4()}").status_code == 404


def test_upload_rejects_unsupported_extension(client, db):
    response = client.post("/videos", files={"file": ("culto.avi", b"x", "video/x-msvideo")})
    assert response.status_code == 400
    assert ".avi" in response.json()["detail"]


def test_upload_enqueues_ingest_and_failure_is_recorded(client, db):
    response = client.post("/videos", files={"file": ("culto.mp4", b"not a real video", "video/mp4")})
    assert response.status_code == 201
    video_id = uuid.UUID(response.json()["id"])

    jobs = client.get("/jobs", params={"video_id": str(video_id)}).json()
    assert [(j["type"], j["status"]) for j in jobs] == [("ingest", "queued")]

    assert process_available("pipeline") == 1  # ffprobe falha com o arquivo falso

    video = client.get(f"/videos/{video_id}").json()
    assert video["status"] == "failed"
    assert video["error_message"]
    job = client.get(f"/jobs/{jobs[0]['id']}").json()
    assert job["status"] == "failed" and job["error"]


def test_stream_upload_writes_file_and_enqueues_ingest(client, db):
    body = b"\x00" * (3 * 1024 * 1024 + 7)  # vários chunks
    response = client.post("/videos/upload", content=body, headers={"X-Filename": "culto%20de%20domingo.mp4"})
    assert response.status_code == 201
    video = response.json()
    assert video["filename"] == "culto de domingo.mp4"

    stored = db.get(Video, uuid.UUID(video["id"]))
    assert Path(stored.file_path).read_bytes() == body
    jobs = client.get("/jobs", params={"video_id": video["id"]}).json()
    assert [(j["type"], j["status"]) for j in jobs] == [("ingest", "queued")]


def test_stream_upload_rejects_unsupported_extension(client):
    response = client.post("/videos/upload", content=b"x", headers={"X-Filename": "culto.avi"})
    assert response.status_code == 400


def test_retry_ingest_after_failure(client, db):
    video_id = client.post("/videos", files={"file": ("culto.mp4", b"not a real video", "video/mp4")}).json()["id"]
    assert client.post(f"/videos/{video_id}/ingest").status_code == 409  # ainda não falhou
    process_available("pipeline")
    assert client.get(f"/videos/{video_id}").json()["status"] == "failed"

    response = client.post(f"/videos/{video_id}/ingest")
    assert response.status_code == 202
    assert response.json()["type"] == "ingest" and response.json()["status"] == "queued"
    video = client.get(f"/videos/{video_id}").json()
    assert video["status"] == "uploaded" and video["error_message"] is None


# ---------------------------------------------------------------- segmentos


def test_nudge_updates_time_and_text(client, transcribed_video, db):
    seg = _segment(db, transcribed_video)
    response = client.patch(
        f"/videos/{transcribed_video.id}/segments/{seg.id}", json={"start_time": 9.0, "end_time": 12.0}
    )
    assert response.status_code == 200
    assert response.json()["text"] == "Deus é fiel."


@pytest.mark.parametrize(
    ("payload", "detail"),
    [({"start_time": 20, "end_time": 10}, "maior"), ({"start_time": 10, "end_time": 999}, "duração")],
)
def test_nudge_validation(client, transcribed_video, db, payload, detail):
    seg = _segment(db, transcribed_video)
    response = client.patch(f"/videos/{transcribed_video.id}/segments/{seg.id}", json=payload)
    assert response.status_code == 400
    assert detail in response.json()["detail"]


def test_segment_of_another_video_is_404(client, transcribed_video, db):
    other = Video(filename="x.mp4", file_path="/nao/existe.mp4", status=VideoStatus.TRANSCRIBED)
    db.add(other)
    db.commit()
    seg = _segment(db, transcribed_video)
    response = client.patch(f"/videos/{other.id}/segments/{seg.id}", json={"start_time": 1, "end_time": 2})
    assert response.status_code == 404


def test_score_is_deduplicated_and_requires_pending(client, transcribed_video, db):
    first = client.post(f"/videos/{transcribed_video.id}/score")
    second = client.post(f"/videos/{transcribed_video.id}/score")
    assert first.status_code == second.status_code == 202
    assert first.json()["job"]["id"] == second.json()["job"]["id"]

    seg = _segment(db, transcribed_video)
    seg.status = SegmentStatus.SELECTED
    db.commit()
    assert client.post(f"/videos/{transcribed_video.id}/score").status_code == 409


# ---------------------------------------------------------------- render


@pytest.fixture
def fake_render(monkeypatch):
    calls = []

    def _render(request, out_path: Path, settings, on_progress=None):
        calls.append(request)
        if on_progress:
            on_progress(0.5)
        out_path.write_bytes(b"mp4-bytes")
        return out_path

    monkeypatch.setattr("app.jobs.handlers.render_clip", _render)
    return calls


def test_render_flow_queue_progress_download_and_cache(client, transcribed_video, db, fake_render):
    seg = _segment(db, transcribed_video)
    seg.claude_title = "Deus é fiel"
    seg.claude_rank = 1
    db.commit()
    url = f"/videos/{transcribed_video.id}/segments/{seg.id}/renders"

    # A cartela de título é opcional (padrão: sem); aqui ela é pedida explicitamente.
    job = client.post(url, json={"layout": "vertical", "title": True}).json()
    assert job["status"] == "queued" and job["download_url"] is None

    assert process_available("render") == 1
    done = client.get(f"/jobs/{job['id']}").json()
    assert done["status"] == "succeeded"
    assert done["result"]["layout"] == "vertical"
    request = fake_render[0]
    assert request.title == "Deus é fiel" and request.burn_subtitles is True
    assert request.words == WORDS

    download = client.get(done["download_url"])
    assert download.status_code == 200
    assert download.content == b"mp4-bytes"
    assert "vertical" in download.headers["content-disposition"]

    # mesmo pedido de novo: novo job, mas o arquivo vem do cache (sem renderizar)
    again = client.post(url, json={"layout": "vertical", "title": True}).json()
    process_available("render")
    assert client.get(f"/jobs/{again['id']}").json()["status"] == "succeeded"
    assert len(fake_render) == 1


def test_render_requires_transcribed_video(client, transcribed_video, db):
    transcribed_video.status = VideoStatus.TRANSCRIBING
    db.commit()
    seg = _segment(db, transcribed_video)
    response = client.post(f"/videos/{transcribed_video.id}/segments/{seg.id}/renders", json={})
    assert response.status_code == 409


def test_render_failure_is_retried_then_failed(client, transcribed_video, db, monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("ffmpeg explodiu")

    monkeypatch.setattr("app.jobs.handlers.render_clip", _boom)
    seg = _segment(db, transcribed_video)
    job = client.post(f"/videos/{transcribed_video.id}/segments/{seg.id}/renders", json={}).json()

    assert process_available("render") == 2  # tentativa + 1 retry
    final = client.get(f"/jobs/{job['id']}").json()
    assert final["status"] == "failed"
    assert final["attempts"] == 2
    assert "ffmpeg explodiu" in final["error"]
    assert client.get(f"/jobs/{job['id']}/download").status_code == 409


def test_delete_video_removes_jobs_and_cached_clips(client, transcribed_video, db, fake_render):
    seg = _segment(db, transcribed_video)
    client.post(f"/videos/{transcribed_video.id}/segments/{seg.id}/renders", json={})
    process_available("render")
    assert list(get_settings().clips_dir.glob(f"{seg.id}-*.mp4"))

    assert client.delete(f"/videos/{transcribed_video.id}").status_code == 204
    assert not list(get_settings().clips_dir.glob(f"{seg.id}-*.mp4"))
    assert db.query(Job).filter(Job.video_id == transcribed_video.id).count() == 0
    assert Path(transcribed_video.file_path).exists()  # arquivo original do usuário nunca é apagado


# ---------------------------------------------------------------- fila


def test_queue_is_fifo_per_lane(db, transcribed_video):
    seg = _segment(db, transcribed_video)
    first = queue.enqueue(db, JobType.RENDER_CLIP, transcribed_video.id, segment_id=seg.id, params={"n": 1})
    second = queue.enqueue(db, JobType.RENDER_CLIP, transcribed_video.id, segment_id=seg.id, params={"n": 2})
    queue.enqueue(db, JobType.SCORE, transcribed_video.id)

    assert queue.claim_next(db, "render").id == first.id
    assert queue.claim_next(db, "render").id == second.id
    assert queue.claim_next(db, "render") is None
    assert queue.claim_next(db, "pipeline").type == JobType.SCORE


def test_interrupted_jobs_are_recovered_on_restart(db, transcribed_video):
    seg = _segment(db, transcribed_video)
    render = queue.enqueue(db, JobType.RENDER_CLIP, transcribed_video.id, segment_id=seg.id)
    score = queue.enqueue(db, JobType.SCORE, transcribed_video.id)
    queue.claim_next(db, "render")
    queue.claim_next(db, "pipeline")

    assert queue.recover_interrupted(db) == 2
    db.refresh(render)
    db.refresh(score)
    assert render.status == JobStatus.QUEUED  # ainda tem tentativa sobrando
    assert score.status == JobStatus.FAILED  # score só tem 1 tentativa
    assert "Interrompido" in score.error


# ---------------------------------------------------------------- funil e eventos


def test_funnel_groups_rejection_reasons_and_lists_selected(client, transcribed_video, db):
    seg = _segment(db, transcribed_video)
    seg.status = SegmentStatus.SELECTED
    seg.claude_rank = 1
    seg.claude_title = "Fiel"
    for reason in ["redundant_with:a", "redundant_with:b", "duration_out_of_bounds"]:
        db.add(Segment(video_id=transcribed_video.id, start_time=0, end_time=1, text="x", rejection_reason=reason))
    transcribed_video.selection_funnel = {"totalSegments": 4, "finalClips": 1}
    transcribed_video.pipeline_metrics = {"steps": {"basic_filters": 12.5}, "llm": {"cost_usd": 0.02}}
    db.commit()

    body = client.get(f"/videos/{transcribed_video.id}/funnel").json()
    assert body["rejection_reasons"] == {"redundant_with": 2, "duration_out_of_bounds": 1}
    assert [s["claude_title"] for s in body["selected"]] == ["Fiel"]
    assert body["metrics"]["llm"]["cost_usd"] == 0.02
    assert body["funnel"]["finalClips"] == 1


def test_event_snapshot_includes_video_and_jobs(client, transcribed_video, db):
    from app.api.events import snapshot

    queue.enqueue(db, JobType.SCORE, transcribed_video.id)
    snap = snapshot(transcribed_video.id)
    assert snap["video"]["status"] == "transcribed"
    assert [j["type"] for j in snap["jobs"]] == ["score"]
    assert snapshot(uuid.uuid4()) is None
    assert client.get(f"/videos/{uuid.uuid4()}/events").status_code == 404
