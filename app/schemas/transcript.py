import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class WordTimestamp(BaseModel):
    word: str
    start: float
    end: float
    confidence: float


class TranscriptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    video_id: uuid.UUID
    full_text: str
    words: list[WordTimestamp]
    model_used: str
    language: str
    created_at: datetime
