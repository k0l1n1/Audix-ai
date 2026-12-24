"""Application settings. Every value comes from environment variables."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


def _is_local_url(url: str | None) -> bool:
    if not url:
        return False
    lower = url.strip().lower()
    return lower.startswith(("http://localhost", "http://127.0.0.1", "http://[::1]", "http://host.docker.internal"))


def _is_official_openai_url(url: str | None) -> bool:
    if not url:
        return True
    return "api.openai.com" in url.lower()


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
    # Sign-in and sign-up are limited separately per client IP to slow password guessing.
    auth_rate_limit_per_minute: int = 20

    # --- Speech recognition ---
    whisper_provider: str = "faster_whisper"  # faster_whisper | openai
    # English accuracy profile: distil-large-v3 is an English-only distilled large-v3 model.
    # It is the most accurate model that fits this machine (8 GB RAM, ~1.5 GB disk, ~1 GB RAM
    # at int8). For a CUDA GPU set WHISPER_MODEL=large-v3 (~3.1 GB disk, ~4 GB VRAM at float16),
    # WHISPER_DEVICE=cuda and WHISPER_COMPUTE_TYPE=float16. See docs/ACCURACY.md.
    # Smaller options: small.en, base.en.
    whisper_model: str = "distil-large-v3"
    # Live transcription must keep up with 4s windows, so it uses a faster English model.
    whisper_live_model: str = "base.en"
    # Default spoken language when the client sends "auto". Empty string = auto-detect.
    # English-only models (.en, distil-*) always run as English.
    whisper_language: str = "en"
    # auto = CUDA when CTranslate2 or torch sees a GPU, else CPU. cuda forces the GPU and fails
    # if CUDA is missing. cpu forces CPU.
    whisper_device: str = "auto"
    # int8 is for CPU; on CUDA int8 becomes float16. Use int8_float16 on a 4 GB GPU.
    whisper_compute_type: str = "int8"
    # Full-file transcription uses beam search for accuracy; live windows use greedy decoding for speed.
    whisper_beam_size: int = 5
    whisper_live_beam_size: int = 1
    whisper_condition_on_previous_text: bool = True
    whisper_cpu_threads: int = 0  # 0 = library default
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    transcription_model: str = "whisper-1"

    # --- LLM ---
    llm_provider: str = "openai"  # openai (OpenAI-compatible) | none
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.2

    # --- Embeddings ---
    embedding_provider: str = "auto"  # auto | openai | onnx | sentence_transformers | none
    embedding_api_key: str | None = None
    embedding_base_url: str | None = None
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    onnx_embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    sentence_transformer_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # --- Diarization ---
    diarization_provider: str = "pyannote"  # pyannote | none
    huggingface_token: str | None = None
    pyannote_model: str = "pyannote/speaker-diarization-3.1"
    max_speakers: int = 10
    parallel_diarization: str = "auto"  # auto | true | false

    # --- Processing ---
    sync_processing: bool = False
    enable_llm_proofread: bool = False
    audio_preprocess: bool = True
    audio_denoise: bool = False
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

    @property
    def effective_llm_api_key(self) -> str:
        raw = self.llm_api_key if self.llm_api_key is not None else self.openai_api_key
        return (raw or "").strip()

    @property
    def effective_llm_base_url(self) -> str:
        return (self.llm_base_url or self.openai_base_url or "https://api.openai.com/v1").strip().rstrip("/")

    @property
    def llm_is_configured(self) -> bool:
        if self.llm_provider.lower() in {"none", "off", ""}:
            return False
        return bool(self.effective_llm_api_key) or _is_local_url(self.llm_base_url)

    @property
    def effective_embedding_api_key(self) -> str:
        raw = self.embedding_api_key if self.embedding_api_key is not None else self.openai_api_key
        return (raw or "").strip()

    @property
    def effective_embedding_base_url(self) -> str:
        return (self.embedding_base_url or self.openai_base_url or "https://api.openai.com/v1").strip().rstrip("/")

    @property
    def openai_embeddings_configured(self) -> bool:
        """True when OpenAI-compatible embeddings are configured without hijacking custom chat URLs."""
        key = self.effective_embedding_api_key
        if self.embedding_api_key is not None or self.embedding_base_url is not None:
            return bool(key) or _is_local_url(self.embedding_base_url)
        return bool(key) and _is_official_openai_url(self.openai_base_url)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
