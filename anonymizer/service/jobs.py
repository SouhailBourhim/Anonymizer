"""Traitement d'un job, appelé par le worker Celery (ou dans l'API en mode eager)."""

import logging
import shutil
import zipfile
from pathlib import Path

from ..batch import UnsafeArchive, extract_images
from ..inputs import InvalidInput
from ..pipeline import process_file
from .context import Context
from .db import Job, Media, audit

log = logging.getLogger(__name__)


def job_dir(ctx: Context, job_id: str) -> Path:
    return ctx.settings.storage_dir / "jobs" / job_id


def run_job(job_id: str, ctx: Context) -> None:
    with ctx.Session() as s:
        job = s.get(Job, job_id)
        # "running" : le worker précédent est tombé en cours de route (Celery relivre la tâche).
        if job is None or job.status not in ("queued", "running"):
            return
        job.status = "running"
        s.commit()

        root = job_dir(ctx, job_id)
        src = root / f"input{job.input_ext}"
        out = root / "out"
        try:
            if job.kind == "zip":
                files, skipped = extract_images(src, root / "in")
            else:
                files, skipped = [src], 0
            detectors, verifiers = ctx.models()
            media, rejected = [], 0
            with ctx.lock:
                for f in files:
                    name = f"{f.stem}.anon{f.suffix.lower()}"
                    try:
                        r = process_file(f, out / name, detectors, verifiers, ctx.policy)
                    except InvalidInput:
                        rejected += 1
                        continue
                    media.append(
                        Media(
                            job_id=job_id,
                            output_name=name,
                            input_sha256=r["input"]["sha256"],
                            output_sha256=r["output"]["sha256"],
                            report=r,
                        )
                    )
            if job.kind == "zip":
                with zipfile.ZipFile(root / "result.zip", "w", zipfile.ZIP_DEFLATED) as zf:
                    for f in sorted(out.iterdir()):
                        zf.write(f, f.name)
            residual = sum(m.report["verification"]["residual"] for m in media)
            s.add_all(media)
            job.summary = {
                "files": len(files),
                "processed": len(media),
                "rejected": rejected,
                "skipped": skipped,
                "needs_review": any(m.report["summary"]["needs_review"] for m in media),
                "residual": residual,
            }
            if not media:
                job.status, job.error = "failed", "aucune image valide"
            else:
                # Un résidu après remasquage = fuite possible : le résultat est bloqué.
                job.status = "blocked" if residual else "done"
        except (InvalidInput, UnsafeArchive) as e:
            job.status, job.error = "failed", str(e)
        except Exception as e:  # noqa: BLE001 - le job doit finir dans un état connu
            log.error("job %s : %s", job_id, type(e).__name__)  # pas de message : il peut citer un fichier
            job.status, job.error = "failed", "erreur interne"
        finally:
            # Minimisation : les originaux ne sont pas conservés (EF8 optionnel, plus tard).
            src.unlink(missing_ok=True)
            shutil.rmtree(root / "in", ignore_errors=True)
        audit(s, None, "job.process", job_id, job.status)
        s.commit()
