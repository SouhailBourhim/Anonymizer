"""Worker Celery. Lancer : celery -A anonymizer.service.worker worker -B --loglevel=info
(-B : planificateur intégré, pour la purge horaire)."""

import os
from functools import cache

from celery import Celery

from .context import Context
from .jobs import run_job
from .purge import purge_expired
from .settings import from_env

celery_app = Celery("anonymizer", broker=os.environ.get("ANON_BROKER_URL", "redis://localhost:6379/0"))
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={"purge": {"task": "purge_expired", "schedule": 3600.0}},
)


@cache
def _ctx() -> Context:
    return Context(from_env())


@celery_app.task(name="process_job")
def process_job(job_id: str) -> None:
    run_job(job_id, _ctx())


@celery_app.task(name="purge_expired")
def purge() -> int:
    return purge_expired(_ctx())
