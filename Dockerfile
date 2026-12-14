FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    ANON_MODELS_DIR=/app/models ANON_STORAGE_DIR=/data/storage

# upgrade : correctifs de sécurité de l'image de base (Trivy bloque les failles corrigibles).
# libgl1 : RapidOCR installe opencv-python (non headless), qui en a besoin.
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app

WORKDIR /app
COPY pyproject.toml README.md ./
COPY anonymizer ./anonymizer
COPY configs ./configs
RUN pip install --no-cache-dir --upgrade pip "setuptools>=84.1" \
    && pip install --no-cache-dir ".[service,ocr,ner]" \
    # Poids téléchargés et vérifiés (SHA-256) au build : rien à télécharger au démarrage.
    && python -m anonymizer.models /app/models \
    && mkdir -p /data/storage && chown -R app /data \
    # pip ne sert pas à l'exécution ; son SBOM embarqué déclare un setuptools 70.3.0 vulnérable.
    && python -m pip uninstall -y pip

USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uvicorn", "anonymizer.service.app:app", "--host", "0.0.0.0", "--port", "8000"]
