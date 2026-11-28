from functools import lru_cache
from pathlib import Path
from typing import Literal

from platformdirs import user_data_dir
from pydantic_settings import BaseSettings, SettingsConfigDict


# Diretório de dados do usuário (~/Library/Application Support/Kairos no macOS,
# %APPDATA%\Kairos no Windows) — base pro storage e pro banco SQLite, independente
# do diretório de onde o servidor é iniciado. Instalações antigas (antes do projeto
# se chamar Kairos) continuam usando a pasta que já têm.
def _user_data_dir() -> Path:
    current = Path(user_data_dir("Kairos", appauthor=False))
    legacy = Path(user_data_dir("BetesdaClips", appauthor=False))
    return legacy if legacy.is_dir() and not current.exists() else current


_USER_DATA_DIR = _user_data_dir()
_DB_FILE = "betesda_clips.db" if _USER_DATA_DIR.name == "BetesdaClips" else "kairos.db"

# Raiz do repositório: assets fixos (app/assets/), alembic/ e frontend/dist.
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Worker da fila de jobs (app/jobs). Desligado nos testes, que processam a fila
    # de forma síncrona via app.jobs.worker.process_available.
    jobs_worker_enabled: bool = True
    # Roda `alembic upgrade head` na subida do app.
    auto_migrate: bool = True

    # Database
    database_url: str = f"sqlite:///{_USER_DATA_DIR / _DB_FILE}"

    # Storage (local filesystem only, no cloud for now)
    storage_dir: Path = _USER_DATA_DIR / "storage"
    videos_dir_name: str = "videos"
    audio_dir_name: str = "audio"
    transcripts_dir_name: str = "transcripts"
    clips_dir_name: str = "clips"  # cache dos cortes renderizados

    # Whisper / transcription — via mlx-whisper (acelera com Metal/ANE em Apple Silicon,
    # sem suporte a CUDA/CPU-only como faster-whisper). Repos disponíveis em
    # https://huggingface.co/mlx-community?search=whisper
    #
    # Padrão = "large-v3-turbo-8bit": mesmo encoder do large-v3 (qualidade), decoder
    # bem menor (rápido) + quantização 8-bit (~864MB de peso, cabe folgado em 8GB
    # de RAM sem swap). A variante 4-bit ("-q4") é ainda mais leve mas instável —
    # em teste real ela entrou num loop de repetição (ficou repetindo a mesma
    # palavra) e nunca se recuperou pelo resto do áudio; evite. Se tiver mais
    # RAM/quiser mais qualidade, troque via env WHISPER_MODEL para
    # "mlx-community/whisper-large-v3-turbo" (fp16) ou
    # "mlx-community/whisper-large-v3-mlx" (large-v3 completo, mais lento ainda).
    whisper_model: str = "mlx-community/whisper-large-v3-turbo-8bit"
    # Modelo usado no branch faster-whisper (Windows/Linux/Intel Mac, ver
    # app/pipeline/transcribe.py) — nomes de modelo não são intercambiáveis com mlx-whisper.
    whisper_model_faster_whisper: str = "large-v3-turbo"
    whisper_language: str = "pt"

    # Pré-processamento de reverb/ruído (afftdn + highpass/lowpass + loudnorm, ver
    # app/pipeline/ingest.py:preprocess_audio) — desligado por padrão. Em teste real
    # com um culto gravado, ele piorou a transcrição: o mesmo trecho que ficava
    # limpo com áudio bruto (575 palavras coerentes) entrou em loop de repetição
    # com o áudio pré-processado (470 palavras, terminando em "– – – – – E aí").
    # A função continua disponível; ligue via env só depois de validar.
    preprocess_audio_enabled: bool = False

    # Scoring via `claude -p` (Claude Code CLI) — ver app/pipeline/claude_ranking.py.
    # "cli" usa o login da assinatura Claude (sem crédito de API); "api" usa o SDK
    # `anthropic` com ANTHROPIC_API_KEY — necessário em servidor/Docker.
    ranker_backend: Literal["cli", "api"] = "cli"
    anthropic_model: str = "claude-sonnet-4-6"
    comparative_ranking_criteria_path: Path = (
        PROJECT_ROOT / "app" / "assets" / "prompts" / "comparative_ranking_criteria.md"
    )
    claude_ranking_timeout_seconds: int = 240

    # --- Pipeline hierárquico de seleção (300 -> 150 -> 60 -> 30 -> 5) ---
    # Ver app/pipeline/rank.py para o orquestrador.

    # Etapa 2 — filtros básicos locais (app/pipeline/basic_filters.py).
    min_segment_duration: float = 15.0
    max_segment_duration: float = 90.0
    # Fração mínima da janela que precisa ter palavra falada (cobre "excesso de
    # silêncio" / "praticamente sem fala"). Só aplicado quando os timestamps de
    # palavra da transcrição estão disponíveis.
    min_speech_ratio: float = 0.4
    # Nº máximo de palavras para um segmento poder ser removido por casar com um
    # padrão de saudação/abertura genérica pura (ver GENERIC_OPENING_PATTERNS).
    generic_opening_max_words: int = 12

    # Etapa 3 — local scoring (app/pipeline/local_scoring.py).
    candidates_after_local_scoring: int = 60
    overlap_ratio_threshold: float = 0.5  # dedup por sobreposição de tempo (também usado no corte final)

    local_score_weight_duration: float = 0.10
    local_score_weight_completeness: float = 0.20
    local_score_weight_density: float = 0.15
    local_score_weight_keyword: float = 0.10
    local_score_weight_hook: float = 0.20
    local_score_weight_question: float = 0.10
    local_score_weight_audio: float = 0.05
    local_score_weight_structure: float = 0.10

    # Etapa 4 — diversidade via embeddings + MMR (app/pipeline/diversity.py).
    embedding_model: str = "paraphrase-multilingual-MiniLM-L12-v2"
    embedding_similarity_threshold: float = 0.85  # só observabilidade, não é corte rígido
    diversity_lambda: float = 0.7  # peso de qualidade vs. diversidade no MMR (1.0 = ignora diversidade)
    candidates_after_diversity: int = 30

    # Etapa 6 — seleção final pelo Claude.
    final_clip_count: int = 5

    # --- Exportação do corte (app/pipeline/render.py) ---
    # Corte vertical 9:16 pronto para Reels/Shorts com legenda queimada palavra a
    # palavra. Tudo desenhado em Python (OpenCV +
    # Pillow) — o ffmpeg só decodifica/codifica, então não dependemos de
    # libass/drawtext no build do ffmpeg do usuário.
    vertical_width: int = 1080
    vertical_height: int = 1920
    render_fps: int = 30
    # "blur_background": a imagem da live inteira (16:9) no meio, sobre ela mesma
    #   ampliada, desfocada e escurecida preenchendo o fundo.
    # "face_crop": recorta um 9:16 seguindo o rosto do pregador (YuNet).
    vertical_style: Literal["blur_background", "face_crop"] = "blur_background"
    background_blur: float = 0.02  # raio do desfoque do fundo, fração da largura do corte
    background_opacity: float = 0.45  # 0 = fundo preto, 1 = fundo com brilho original
    # Tamanho da live sobre o fundo: 1.0 = largura exata do corte (16:9 inteiro);
    # acima disso a imagem cresce e as laterais são cortadas.
    foreground_scale: float = 1.25

    face_model_path: Path = PROJECT_ROOT / "app" / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
    face_sample_fps: float = 2.0  # amostras/segundo para detecção de rosto (o resto é interpolado)
    face_min_score: float = 0.6
    reframe_dead_zone: float = 0.06  # fração da largura: movimentos menores que isso não mexem a "câmera"
    reframe_smoothing: float = 0.35  # EMA (0-1): menor = câmera mais lenta/suave

    caption_font_path: Path = PROJECT_ROOT / "app" / "assets" / "fonts" / "Poppins-Bold.ttf"
    caption_font_weight: str = "Bold"  # só vale para fontes variáveis (nome da variação)
    caption_font_scale: float = 0.06  # tamanho da fonte como fração da largura do vídeo
    caption_max_lines: int = 2  # se a página não couber, a fonte diminui só nela
    caption_always_visible: bool = True  # a legenda nunca some (fica até a próxima página)
    caption_max_words: int = 4
    caption_max_chars: int = 24
    # Centro vertical da legenda, fração da altura. No blur_background com
    # foreground_scale 1.25 a live ocupa a faixa ~30%-70%, então 0.775 põe a
    # legenda logo abaixo dela.
    caption_position: float = 0.775
    caption_uppercase: bool = True
    caption_color: str = "#FFFFFF"
    # "box": retângulo colorido atrás da palavra falada; "text": só pinta a palavra.
    caption_highlight_style: Literal["box", "text"] = "box"
    caption_highlight_color: str = "#38BDF8"  # azul claro
    caption_highlight_text_color: str = "#FFFFFF"  # cor da palavra dentro do retângulo
    # Espessura do contorno preto das letras, fração do tamanho da fonte (0 = sem contorno).
    caption_stroke_scale: float = 0.045

    # Cartela com o título do Claude nos primeiros segundos do corte (desligada:
    # o título fica só no app, para nomear o corte).
    title_enabled: bool = False
    title_duration_seconds: float = 3.0

    # Logo opcional (PNG com transparência) no canto superior direito do corte.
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
