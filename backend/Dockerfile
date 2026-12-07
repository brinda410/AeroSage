FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# Set LOCAL_MODELS=0 to skip PyTorch when using hosted embeddings.
ARG LOCAL_MODELS=1
# BACKUP_EMBEDDINGS=1 adds the backup embedding model (FastEmbed/ONNX, about 160 MB, no PyTorch).
ARG BACKUP_EMBEDDINGS=1
ARG BACKUP_MODEL=BAAI/bge-small-en-v1.5
COPY pyproject.toml ./
RUN pip install --upgrade pip \
 && if [ "$LOCAL_MODELS" = "1" ]; then pip install torch --index-url https://download.pytorch.org/whl/cpu; fi \
 && pip install ".[openai,anthropic]" $( [ "$LOCAL_MODELS" = "1" ] && echo "sentence-transformers>=3.0" ) \
 && if [ "$BACKUP_EMBEDDINGS" = "1" ]; then pip install "fastembed>=0.9" \
    && python -c "from fastembed import TextEmbedding; TextEmbedding('$BACKUP_MODEL', cache_dir='/opt/models')"; fi
ENV AEROSAGE_BACKUP_EMBEDDING_CACHE=/opt/models

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
RUN useradd --create-home --uid 10001 aerosage && mkdir -p /data/storage && chown -R aerosage /data /app \
 && if [ -d /opt/models ]; then chown -R aerosage /opt/models; fi
USER aerosage
ENV AEROSAGE_STORAGE_DIR=/data/storage HF_HOME=/data/hf
EXPOSE 8000
# The API is only reachable from nginx on the compose network, which overwrites X-Forwarded-For,
# so the forwarded client address can be trusted. No --reload, no debug.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
