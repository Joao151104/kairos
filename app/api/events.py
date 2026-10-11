"""Server-Sent Events: o front abre um EventSource por vídeo e recebe um
snapshot {video, jobs} sempre que algo muda (status, progresso da
transcrição, progresso de render) — substitui o polling a cada 3 s."""

import asyncio
import json
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.database import SessionLocal
from app.models.job import Job
from app.models.video import Video
from app.schemas.job import JobOut
from app.schemas.video import VideoOut

router = APIRouter(tags=["events"])

POLL_SECONDS = 1.0
HEARTBEAT_SECONDS = 15.0
RECENT_JOBS = 20


def snapshot(video_id: uuid.UUID) -> dict | None:
    db = SessionLocal()
    try:
        video = db.get(Video, video_id)
        if video is None:
            return None
        jobs = db.scalars(
            select(Job).where(Job.video_id == video_id).order_by(Job.created_at.desc()).limit(RECENT_JOBS)
        ).all()
        return {
            "video": VideoOut.model_validate(video).model_dump(mode="json"),
            "jobs": [JobOut.model_validate(job).model_dump(mode="json") for job in jobs],
        }
    finally:
        db.close()


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/videos/{video_id}/events")
async def video_events(video_id: uuid.UUID, request: Request):
    if await run_in_threadpool(snapshot, video_id) is None:
        raise HTTPException(status_code=404, detail="Vídeo não encontrado")

    async def stream():
        last_payload = None
        idle = 0.0
        yield "retry: 3000\n\n"
        while not await request.is_disconnected():
            current = await run_in_threadpool(snapshot, video_id)
            if current is None:
                yield _sse("deleted", {"video_id": str(video_id)})
                return
            if current != last_payload:
                last_payload = current
                idle = 0.0
                yield _sse("snapshot", current)
            elif idle >= HEARTBEAT_SECONDS:
                idle = 0.0
                yield ": heartbeat\n\n"
            await asyncio.sleep(POLL_SECONDS)
            idle += POLL_SECONDS

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
