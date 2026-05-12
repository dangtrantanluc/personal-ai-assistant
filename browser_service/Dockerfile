FROM mcr.microsoft.com/playwright/python:v1.49.0-noble

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /code

RUN pip install --no-cache-dir \
    "fastapi>=0.115.0" \
    "uvicorn[standard]>=0.32.0" \
    "playwright>=1.49.0" \
    "pydantic>=2.9.0" \
    "pydantic-settings>=2.6.0" \
    "structlog>=24.4.0" \
    "trafilatura>=1.12.0" \
    "httpx>=0.27.0" \
    "openai>=1.50.0" \
    "browser-use>=0.2.0" \
    "playwright-stealth>=1.0.6"

COPY app /code/app

EXPOSE 8001

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
