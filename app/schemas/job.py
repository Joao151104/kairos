import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, computed_field

from app.models.job import JobStatus, JobType
from app.pipeline.render import ClipLayout


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: JobType
    status: JobStatus
    video_id: uuid.UUID
    segment_id: uuid.UUID | None
    params: dict
    progress: float | None
    attempts: int
    error: str | None
    result: dict | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @computed_field
    @property
    def download_url(self) -> str | None:
        if self.type == JobType.RENDER_CLIP and self.status == JobStatus.SUCCEEDED:
            return f"/jobs/{self.id}/download"
        return None


class RenderIn(BaseModel):
    layout: ClipLayout = ClipLayout.VERTICAL
    subtitles: Literal["burned", "none"] = "burned"
    title: bool = False  # cartela com o título do Claude (também exige Settings.title_enabled)
