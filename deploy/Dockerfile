# Single-service image for free hosting: the API serves the web app and runs the ingestion worker.
# Build from the repository root:  docker build -f deploy/Dockerfile .
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/pyproject.toml ./
ARG BACKUP_MODEL=BAAI/bge-small-en-v1.5
RUN pip install --upgrade pip && pip install ".[openai,anthropic,backup-embeddings]" \
 && python -c "from fastembed import TextEmbedding; TextEmbedding('$BACKUP_MODEL', cache_dir='/opt/models')"
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./
COPY --from=web /web/dist ./web
RUN useradd --create-home --uid 10001 aerosage && chown -R aerosage /app /opt/models
USER aerosage
ENV AEROSAGE_STATIC_DIR=/app/web AEROSAGE_STORAGE_BACKEND=database AEROSAGE_EMBEDDED_WORKER=true \
    AEROSAGE_BACKUP_EMBEDDING=none AEROSAGE_BACKUP_EMBEDDING_CACHE=/opt/models HF_HUB_OFFLINE=1 \
    AEROSAGE_STORAGE_DIR=/tmp/storage \
    MALLOC_ARENA_MAX=2
EXPOSE 8000
# The host's proxy sets X-Forwarded-For; the container is not reachable any other way.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
