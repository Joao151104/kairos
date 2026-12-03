from functools import lru_cache
from pathlib import Path
from typing import Literal

from platformdirs import user_data_dir
from pydantic_settings import BaseSettings, SettingsConfigDict


# Instalações de antes do rename continuam na pasta BetesdaClips.
def _user_data_dir() -> Path:
    current = Path(user_data_dir("Kairos", appauthor=False))
    legacy = Path(user_data_dir("BetesdaClips", appauthor=False))
    return legacy if legacy.is_dir() and not current.exists() else current


_USER_DATA_DIR = _user_data_dir()
_DB_FILE = "betesda_clips.db" if _USER_DATA_DIR.name == "BetesdaClips" else "kairos.db"

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Nos testes a fila roda de forma síncrona (worker.process_available).
    jobs_worker_enabled: bool = True
    auto_migrate: bool = True

    database_url: str = f"sqlite:///{_USER_DATA_DIR / _DB_FILE}"

    storage_dir: Path = _USER_DATA_DIR / "storage"
    videos_dir_name: str = "videos"
    audio_dir_name: str = "audio"
    transcripts_dir_name: str = "transcripts"
    clips_dir_name: str = "clips"

    # mlx-whisper (Apple Silicon). Não usar a variante -q4: entra em loop de repetição.
    whisper_model: str = "mlx-community/whisper-large-v3-turbo-8bit"
    # faster-whisper (Linux/Docker); os nomes são diferentes dos do mlx.
    whisper_model_faster_whisper: str = "large-v3-turbo"
    whisper_language: str = "pt"

    # Desligado: nos testes o denoise piorou a transcrição.
    preprocess_audio_enabled: bool = False

    # cli = `claude -p` com o login da assinatura; api = SDK com ANTHROPIC_API_KEY.
    ranker_backend: Literal["cli", "api"] = "cli"
    anthropic_model: str = "claude-sonnet-4-6"
    comparative_ranking_criteria_path: Path = (
        PROJECT_ROOT / "app" / "assets" / "prompts" / "comparative_ranking_criteria.md"
    )
    claude_ranking_timeout_seconds: int = 240

    # Funil de seleção: ~300 -> 150 -> 60 -> 30 -> 5 (app/pipeline/rank.py)

    # filtros básicos
    min_segment_duration: float = 15.0
    max_segment_duration: float = 90.0
    min_speech_ratio: float = 0.4
    generic_opening_max_words: int = 12

    # score local
    candidates_after_local_scoring: int = 60
    overlap_ratio_threshold: float = 0.5

    local_score_weight_duration: float = 0.10
    local_score_weight_completeness: float = 0.20
    local_score_weight_density: float = 0.15
    local_score_weight_keyword: float = 0.10
    local_score_weight_hook: float = 0.20
    local_score_weight_question: float = 0.10
    local_score_weight_audio: float = 0.05
    local_score_weight_structure: float = 0.10

    # diversidade (embeddings + MMR)
    embedding_model: str = "paraphrase-multilingual-MiniLM-L12-v2"
    embedding_similarity_threshold: float = 0.85
    diversity_lambda: float = 0.7  # 1.0 ignora a diversidade
    candidates_after_diversity: int = 30

    final_clip_count: int = 5

    # Render 9:16
    vertical_width: int = 1080
    vertical_height: int = 1920
    render_fps: int = 30
    vertical_style: Literal["blur_background", "face_crop"] = "blur_background"
    background_blur: float = 0.02  # fração da largura
    background_opacity: float = 0.45
    foreground_scale: float = 1.25

    face_model_path: Path = PROJECT_ROOT / "app" / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
    face_sample_fps: float = 2.0
    face_min_score: float = 0.6
    reframe_dead_zone: float = 0.06
    reframe_smoothing: float = 0.35

    caption_font_path: Path = PROJECT_ROOT / "app" / "assets" / "fonts" / "Poppins-Bold.ttf"
    caption_font_weight: str = "Bold"  # só para fontes variáveis
    caption_font_scale: float = 0.06
    caption_max_lines: int = 2
    caption_always_visible: bool = True
    caption_max_words: int = 4
    caption_max_chars: int = 24
    caption_position: float = 0.775
    caption_uppercase: bool = True
    caption_color: str = "#FFFFFF"
    caption_highlight_style: Literal["box", "text"] = "box"
    caption_highlight_color: str = "#38BDF8"
    caption_highlight_text_color: str = "#FFFFFF"
    caption_stroke_scale: float = 0.045

    title_enabled: bool = False
    title_duration_seconds: float = 3.0

    clip_logo_path: Path | None = None

    @property
    def videos_dir(self) -> Path:
        return self.storage_dir / self.videos_dir_name

    @property
    def audio_dir(self) -> Path:
        return self.storage_dir / self.audio_dir_name

    @property
    def transcripts_dir(self) -> Path:
        return self.storage_dir / self.transcripts_dir_name

    @property
    def clips_dir(self) -> Path:
        return self.storage_dir / self.clips_dir_name

    def ensure_storage_dirs(self) -> None:
        for d in (self.videos_dir, self.audio_dir, self.transcripts_dir, self.clips_dir):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_storage_dirs()
    return settings
