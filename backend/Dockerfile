# syntax=docker/dockerfile:1
# VoxAI backend image (FastAPI + ffmpeg). Build with AI extras:
#   docker build --build-arg INSTALL_AI=1 -t voxai-backend ./backend
# GPU host: build on a CUDA 12 runtime image with cuDNN 9, for example
# nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04. Then set WHISPER_MODEL=large-v3,
# WHISPER_DEVICE=cuda and WHISPER_COMPUTE_TYPE=float16. See docs/ACCURACY.md.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# ffmpeg is required to decode uploaded audio and to feed Whisper
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-ai.txt requirements-supabase.txt ./
RUN pip install -r requirements.txt -r requirements-supabase.txt

# Local speech models (faster-whisper + sentence-transformers) are optional at
# build time. Set INSTALL_AI=1 on hosts where you want local transcription.
ARG INSTALL_AI=0
RUN if [ "$INSTALL_AI" = "1" ]; then pip install -r requirements-ai.txt; fi

# Pre-download the upload and live Whisper models into the image when AI extras are enabled.
ARG WHISPER_MODEL=distil-large-v3
ARG WHISPER_LIVE_MODEL=base.en
ENV WHISPER_MODEL=${WHISPER_MODEL} \
    WHISPER_LIVE_MODEL=${WHISPER_LIVE_MODEL}
RUN if [ "$INSTALL_AI" = "1" ]; then python -c "from faster_whisper import WhisperModel; [WhisperModel(name, device='cpu', compute_type='int8') for name in ('${WHISPER_MODEL}', '${WHISPER_LIVE_MODEL}') if name]"; fi

COPY app ./app

# Writable location for local storage / SQLite fallback
RUN mkdir -p /app/data/uploads
ENV UPLOAD_DIR=/app/data/uploads \
    PORT=8000

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:${PORT}/api/health || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
