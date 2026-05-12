FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/code/.hf_cache \
    TRANSFORMERS_OFFLINE=0

WORKDIR /code

RUN apt-get update && apt-get install -y --no-install-recommends \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --upgrade pip

# Torch CPU-only — nhẹ hơn ~1.5GB so với default CUDA build
RUN pip install --index-url https://download.pytorch.org/whl/cpu \
        "torch==2.4.1"

# App deps
RUN pip install \
    "fastapi>=0.115.0" \
    "uvicorn[standard]>=0.32.0" \
    "python-telegram-bot>=21.6" \
    "openai>=1.50.0" \
    "sqlmodel>=0.0.22" \
    "asyncpg>=0.30.0" \
    "pydantic>=2.9.0" \
    "pydantic-settings>=2.6.0" \
    "python-dotenv>=1.0.1" \
    "httpx>=0.27.0" \
    "structlog>=24.4.0" \
    "apscheduler>=3.10.4" \
    "tzdata>=2024.2" \
    "pgvector>=0.3.6" \
    "sentence-transformers>=3.1.1" \
    "numpy>=1.26.0" \
    "google-auth>=2.35.0" \
    "google-auth-oauthlib>=1.2.1" \
    "google-api-python-client>=2.149.0"

# Pre-download embedding model (skip download lần đầu user chat)
ARG EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('${EMBEDDING_MODEL}')"

COPY app /code/app

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
