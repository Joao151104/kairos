import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, Integer, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.video import Video


class SegmentStatus(str, enum.Enum):
    PENDING_SCORING = "pending_scoring"
    FILTERED_OUT = "filtered_out"  # removido pelos filtros básicos locais (etapa 300->150)
    SENT_TO_CLAUDE = "sent_to_claude"  # sobreviveu até os ~30 candidatos finais
    SCORED = "scored"  # legado, não gerado mais pelo pipeline atual
    SELECTED = "selected"
    DISCARDED = "discarded"
    SCORING_FAILED = "scoring_failed"


class Segment(Base):
    __tablename__ = "segments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    video_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("videos.id"), nullable=False)

    start_time: Mapped[float] = mapped_column(Float, nullable=False)
    end_time: Mapped[float] = mapped_column(Float, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)

    score_llm: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    score_audio: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_final: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Etapa 3 (local scoring): score 0-1 calculado localmente, sem LLM.
    local_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    local_score_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Por que o segmento foi descartado em alguma etapa do funil (qualquer uma) —
    # ver app/pipeline/rank.py para os valores possíveis. Usado só para
    # observabilidade/calibração, nunca para lógica.
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Etapa 6 (Claude comparativo): preenchido só para os ~30 SENT_TO_CLAUDE.
    claude_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    claude_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    claude_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    claude_title: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[SegmentStatus] = mapped_column(
        Enum(SegmentStatus, name="segment_status"), nullable=False, default=SegmentStatus.PENDING_SCORING
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    video: Mapped["Video"] = relationship(back_populates="segments")
