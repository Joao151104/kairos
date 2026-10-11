import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.video import VideoStatus


class VideoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    status: VideoStatus
    duration_seconds: float | None
    width: int | None
    height: int | None
    fps: float | None
    error_message: str | None
    transcription_progress: float | None
    created_at: datetime


class VideoDetailOut(VideoOut):
    transcript_preview: str | None = None
    selection_funnel: dict | None = None
    pipeline_metrics: dict | None = None
