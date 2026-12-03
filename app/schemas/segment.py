import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.segment import SegmentStatus


class ClaudeClipRank(BaseModel):
    # id é o índice do candidato no prompt (1..N), não o UUID

    id: int
    rank: int = Field(ge=1, description="Posição do clip (1 = melhor)")
    score: float = Field(ge=0, le=10, description="Avaliação editorial consolidada")
    reason: str = Field(default="", description="Por que esse candidato foi selecionado nessa posição")
    title: str = Field(
        default="",
        max_length=40,
        description="Sugestão de título curto (até 5-6 palavras, 40 caracteres) para o Reels, no contexto do corte",
    )


class ClaudeRankResult(BaseModel):
    clips: list[ClaudeClipRank]


class SegmentTimeUpdate(BaseModel):
    start_time: float = Field(ge=0)
    end_time: float = Field(gt=0)


class SegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    video_id: uuid.UUID
    start_time: float
    end_time: float
    text: str

    local_score: float | None
    local_score_breakdown: dict | None
    rejection_reason: str | None

    claude_rank: int | None
    claude_score: float | None
    claude_reason: str | None
    claude_title: str | None

    status: SegmentStatus
    created_at: datetime
