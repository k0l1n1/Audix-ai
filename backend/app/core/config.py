"""Application settings. Every value comes from environment variables."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


def _default_upload_dir() -> str:
    return str((BACKEND_DIR / "data" / "uploads").resolve())


def _default_database_url() -> str:
    db_path = (BACKEND_DIR / "data" / "voxai.db").resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{db_path.as_posix()}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Core ---
    app_name: str = "VoxAI"
    environment: str = "development"
    api_prefix: str = "/api"
    frontend_origin: str = "http://localhost:3000"

    # --- Database ---
    database_url: str = ""

    # --- Auth ---
    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7

    # --- Supabase (optional) ---
    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_service_role_key: str | None = None
    supabase_jwt_secret: str | None = None
    supabase_storage_bucket: str = "recordings"

    # --- Storage ---
    storage_backend: str = "local"  # local | supabase
    upload_dir: str = ""
    max_upload_mb: int = 200
    allowed_extensions: str = "mp3,wav,m4a,mp4,webm,ogg,oga,flac,mpeg,mpga"
    rate_limit_per_minute: int = 120

    # --- Speech recognition ---
    whisper_provider: str = "faster_whisper"  # faster_whisper | openai
    whisper_model: str = "base"
    whisper_device: str = "auto"
    whisper_compute_type: str = "int8"
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    transcription_model: str = "whisper-1"

    # --- LLM ---
    llm_provider: str = "openai"  # openai (OpenAI-compatible) | none
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.2

    # --- Embeddings ---
    embedding_provider: str = "auto"  # auto | openai | sentence_transformers | none
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    sentence_transformer_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # --- Diarization ---
    diarization_provider: str = "pyannote"  # pyannote | none
    huggingface_token: str | None = None
    pyannote_model: str = "pyannote/speaker-diarization-3.1"
    max_speakers: int = 10

    # --- Processing ---
    sync_processing: bool = False
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"

    def model_post_init(self, __context: object) -> None:  # noqa: D401
        if not self.database_url:
            self.database_url = _default_database_url()
        if not self.upload_dir:
            self.upload_dir = _default_upload_dir()

    @property
    def allowed_extension_set(self) -> set[str]:
        return {ext.strip().lower().lstrip(".") for ext in self.allowed_extensions.split(",") if ext.strip()}

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def cors_origins(self) -> list[str]:
        origins = {self.frontend_origin.rstrip("/"), "http://127.0.0.1:3000", "http://localhost:3000"}
        return sorted(o for o in origins if o)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
