"""Worker Celery. Lancer : celery -A anonymizer.service.worker worker --loglevel=info"""

import os
from functools import cache

from celery import Celery

from .context import Context
from .jobs import run_job
from .settings import from_env

celery_app = Celery("anonymizer", broker=os.environ.get("ANON_BROKER_URL", "redis://localhost:6379/0"))
celery_app.conf.update(task_acks_late=True, worker_prefetch_multiplier=1)


@cache
def _ctx() -> Context:
    return Context(from_env())


@celery_app.task(name="process_job")
def process_job(job_id: str) -> None:
    run_job(job_id, _ctx())
