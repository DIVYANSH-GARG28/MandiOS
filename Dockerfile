# Stage 1: Build Vite/React production bundle
FROM node:22-alpine AS frontend-builder

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
RUN npm run build

# Stage 2: FastAPI + Local CPU Whisper/RapidOCR runtime for Hugging Face Spaces
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/user \
    PORT=7860 \
    HOST=0.0.0.0 \
    APP_ENV=development \
    ALLOW_DEMO_SEED=true \
    DATABASE_URL=sqlite:////app/data/mandiflow.db \
    TALLY_SIMULATION_MODE=true \
    WHISPER_MODEL_SIZE=base \
    WHISPER_CACHE_DIR=/home/user/.cache/mandiflow/whisper \
    SEMANTIC_CACHE_DIR=/home/user/.cache/mandiflow/semantic \
    OMP_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=2 \
    MKL_NUM_THREADS=2 \
    FRONTEND_DIST_DIR=/app/frontend/dist

# Runtime shared libraries required by opencv-python (RapidOCR), onnxruntime, ctranslate2 (faster-whisper)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces enforces non-root UID 1000
RUN useradd -m -u 1000 user

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend/ /app/backend/
COPY --from=frontend-builder /build/frontend/dist /app/frontend/dist
COPY docker-entrypoint.sh /app/docker-entrypoint.sh

RUN mkdir -p /app/data /home/user/.cache/mandiflow/whisper /home/user/.cache/mandiflow/semantic \
    && chmod +x /app/docker-entrypoint.sh \
    && chown -R user:user /app /home/user

USER user
WORKDIR /app/backend

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT:-7860}/health" || exit 1

ENTRYPOINT ["/app/docker-entrypoint.sh"]
