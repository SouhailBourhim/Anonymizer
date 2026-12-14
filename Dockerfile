FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    ANON_MODELS_DIR=/app/models ANON_STORAGE_DIR=/data/storage

RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app

WORKDIR /app
COPY pyproject.toml README.md ./
COPY anonymizer ./anonymizer
COPY configs ./configs
RUN pip install --no-cache-dir ".[service,ocr]" \
    # Poids téléchargés et vérifiés (SHA-256) au build : rien à télécharger au démarrage.
    && python -m anonymizer.models /app/models \
    && mkdir -p /data/storage && chown -R app /data

USER app
EXPOSE 8000
CMD ["uvicorn", "anonymizer.service.app:app", "--host", "0.0.0.0", "--port", "8000"]
