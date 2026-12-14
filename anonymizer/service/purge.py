"""Rétention (minimisation, RGPD / loi 09-08) : à l'échéance, les fichiers d'un job sont supprimés.

Le job, ses rapports (empreintes, boîtes, décisions, sans contenu) et le journal d'audit restent :
ils prouvent ce qui a été fait. Lancé chaque heure par Celery beat, ou à la main :

    python -m anonymizer.service.purge
"""

import shutil
from datetime import datetime

from sqlalchemy import select

from .context import Context
from .db import Job, audit, now
from .jobs import job_dir
from .settings import from_env


def purge_expired(ctx: Context, at: datetime | None = None) -> int:
    at = at or now()
    with ctx.Session() as s:
        # Un job en cours n'est pas purgé sous les pieds du worker : il le sera au passage suivant.
        jobs = s.scalars(select(Job).where(Job.expires_at < at,
                                           Job.status.not_in(("queued", "running", "expired")))).all()
        for job in jobs:
            shutil.rmtree(job_dir(ctx, job.id), ignore_errors=True)
            job.status = "expired"
            audit(s, None, "job.purge", job.id)
        s.commit()
    return len(jobs)


if __name__ == "__main__":
    print(f"{purge_expired(Context(from_env()))} job(s) purgé(s)")
