"""Configuration par variables d'environnement : aucun secret dans le code (volet DevSecOps)."""

import os
from dataclasses import dataclass
from pathlib import Path

from .vault import parse_key


@dataclass(frozen=True)
class Settings:
    jwt_secret: str
    database_url: str = "sqlite:///var/app.db"
    storage_dir: Path = Path("var/storage")
    models_dir: Path = Path("models")
    policy_path: Path | None = None
    broker_url: str = "redis://localhost:6379/0"
    eager: bool = False  # exécute les jobs dans le processus de l'API (tests, démo sans Redis)
    token_minutes: int = 30
    max_upload_bytes: int = 200 * 2**20
    retention_days: int = 7
    docs: bool = True  # /docs et /openapi.json ; désactivés dans le conteneur (surface réduite)
    metrics_token: str = ""  # jeton Bearer de /metrics (Prometheus) ; vide = route absente
    originals_key: bytes | None = None  # EF8 : originaux chiffrés pendant la revue ; None = supprimés


def from_env() -> Settings:
    secret = os.environ.get("ANON_JWT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("ANON_JWT_SECRET doit être défini (au moins 32 caractères)")
    metrics_token = os.environ.get("ANON_METRICS_TOKEN", "")
    if metrics_token and len(metrics_token) < 32:
        raise RuntimeError("ANON_METRICS_TOKEN : au moins 32 caractères")
    env = os.environ.get
    policy = env("ANON_POLICY")
    return Settings(
        jwt_secret=secret,
        database_url=env("ANON_DATABASE_URL", Settings.database_url),
        storage_dir=Path(env("ANON_STORAGE_DIR", str(Settings.storage_dir))),
        models_dir=Path(env("ANON_MODELS_DIR", str(Settings.models_dir))),
        policy_path=Path(policy) if policy else None,
        broker_url=env("ANON_BROKER_URL", Settings.broker_url),
        eager=env("ANON_EAGER", "0") == "1",
        token_minutes=int(env("ANON_TOKEN_MINUTES", "30")),
        max_upload_bytes=int(env("ANON_MAX_UPLOAD_MB", "200")) * 2**20,
        retention_days=int(env("ANON_RETENTION_DAYS", "7")),
        docs=env("ANON_DOCS", "1") == "1",
        metrics_token=metrics_token,
        originals_key=parse_key(env("ANON_ORIGINALS_KEY", "")),
    )
