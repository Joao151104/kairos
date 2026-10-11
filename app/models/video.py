import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, Enum, Float, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.job import Job
    from app.models.segment import Segment
    from app.models.transcript import Transcript


class VideoStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    PREPROCESSING = "preprocessing"
    TRANSCRIBING = "transcribing"
    TRANSCRIBED = "transcribed"
    FAILED = "failed"


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    file_path: Mapped[str] = mapped_column(String, nullable=False)
    audio_path: Mapped[str | None] = mapped_column(String, nullable=True)

    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)

    status: Mapped[VideoStatus] = mapped_column(
        Enum(VideoStatus, name="video_status"), nullable=False, default=VideoStatus.UPLOADED
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Fração 0.0-1.0 de progresso da transcrição (ver app/pipeline/transcribe.py).
    # Só tem sentido enquanto status == TRANSCRIBING; None antes de começar.
    transcription_progress: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Contagens do funil de seleção hierárquico (ver app/pipeline/rank.py):
    # {totalSegments, afterBasicFilters, afterLocalScoring, afterDiversity,
    #  sentToClaude, finalClips}. Preenchido ao final de score_and_rank_video.
    selection_funnel: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Duração de cada etapa (ms) e uso/custo do LLM — ver app/pipeline/metrics.py.
    # {"steps": {"transcribe_audio": 812345.2, ...}, "llm": {"cost_usd": 0.03, ...}}
    pipeline_metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    transcript: Mapped["Transcript | None"] = relationship(
        back_populates="video", uselist=False, cascade="all, delete-orphan"
    )
    segments: Mapped[list["Segment"]] = relationship(back_populates="video", cascade="all, delete-orphan")
    jobs: Mapped[list["Job"]] = relationship(back_populates="video", cascade="all, delete-orphan")
