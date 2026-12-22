"""Provider registry: picks concrete AI providers from settings. Easy to extend or mock."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from importlib.util import find_spec

from app.core.config import settings
from app.services.diarization.base import SingleSpeakerDiarizer, SpeakerDiarizationProvider
from app.services.diarization.pyannote_provider import PyannoteDiarizer
from app.services.embeddings.base import (
    EmbeddingProvider,
    OpenAIEmbeddingProvider,
    SentenceTransformerEmbeddingProvider,
)
from app.services.llm.base import LLMProvider
from app.services.llm.openai_compat import OpenAICompatibleLLM
from app.services.transcription.base import TranscriptionProvider
from app.services.transcription.faster_whisper_provider import FasterWhisperProvider
from app.services.transcription.openai_provider import OpenAIWhisperProvider


@dataclass
class Providers:
    transcriber: TranscriptionProvider
    diarizer: SpeakerDiarizationProvider
    llm: LLMProvider | None
    embedder: EmbeddingProvider | None


@lru_cache(maxsize=1)
def get_transcription_provider() -> TranscriptionProvider:
    provider = settings.whisper_provider.lower()
    if provider == "openai":
        return OpenAIWhisperProvider(
            api_key=settings.openai_api_key or "",
            base_url=settings.openai_base_url,
            model=settings.transcription_model,
        )
    return FasterWhisperProvider(
        model_name=settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
    )


@lru_cache(maxsize=1)
def get_diarizer() -> SpeakerDiarizationProvider:
    if settings.diarization_provider.lower() == "none":
        return SingleSpeakerDiarizer()
    if find_spec("pyannote") is None or not settings.huggingface_token:
        # No local pyannote install or token: use the honest single-speaker fallback.
        return SingleSpeakerDiarizer()
    return PyannoteDiarizer(
        model_name=settings.pyannote_model,
        token=settings.huggingface_token,
        max_speakers=settings.max_speakers,
    )


@lru_cache(maxsize=1)
def get_llm() -> LLMProvider | None:
    if settings.llm_provider.lower() in {"none", "off", ""}:
        return None
    if not settings.openai_api_key:
        return None
    return OpenAICompatibleLLM(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        model=settings.llm_model,
        temperature=settings.llm_temperature,
    )


@lru_cache(maxsize=1)
def get_embedder() -> EmbeddingProvider | None:
    provider = settings.embedding_provider.lower()
    if provider == "none":
        return None
    if provider == "openai":
        if not settings.openai_api_key:
            return None
        return OpenAIEmbeddingProvider(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
        )
    if provider == "sentence_transformers":
        if find_spec("sentence_transformers") is None:
            return None
        return SentenceTransformerEmbeddingProvider(settings.sentence_transformer_model)
    # auto
    if settings.openai_api_key:
        return OpenAIEmbeddingProvider(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
        )
    if find_spec("sentence_transformers") is not None:
        return SentenceTransformerEmbeddingProvider(settings.sentence_transformer_model)
    return None


def get_providers() -> Providers:
    return Providers(
        transcriber=get_transcription_provider(),
        diarizer=get_diarizer(),
        llm=get_llm(),
        embedder=get_embedder(),
    )


def reset_registry() -> None:
    for fn in (get_transcription_provider, get_diarizer, get_llm, get_embedder):
        fn.cache_clear()
