"""Traitement d'un job, appelé par le worker Celery (ou dans l'API en mode eager)."""

import copy
import logging
import shutil
import zipfile
from pathlib import Path

import cv2
import numpy as np

from ..batch import UnsafeArchive, extract_images
from ..inputs import InvalidInput, load_image
from ..metadata import save_clean
from ..methods import apply
from ..pipeline import process_file
from ..report import sha256, write_report
from ..video import anonymize_video
from .context import Context
from .db import Job, Media, audit, now
from .vault import seal

log = logging.getLogger(__name__)


def job_dir(ctx: Context, job_id: str) -> Path:
    return ctx.settings.storage_dir / "jobs" / job_id


def original_path(root: Path, output_name: str) -> Path:
    return root / "originals" / f"{output_name}.enc"


def original_aad(job_id: str, output_name: str) -> str:
    return f"{job_id}/{output_name}"


def write_zip(root: Path) -> None:
    with zipfile.ZipFile(root / "result.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted((root / "out").iterdir()):
            zf.write(f, f.name)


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
                    process = anonymize_video if job.kind == "video" else process_file
                    try:
                        r = process(f, out / name, detectors, verifiers, ctx.policy)
                    except InvalidInput:
                        rejected += 1
                        continue
                    key = ctx.settings.originals_key
                    if key and job.kind != "video":  # la revue vidéo n'ajoute pas de zone
                        enc = original_path(root, name)
                        enc.parent.mkdir(exist_ok=True)
                        # PNG réencodé : pixels intacts, métadonnées (GPS, appareil) laissées dehors.
                        png = cv2.imencode(".png", load_image(f)[0])[1].tobytes()
                        enc.write_bytes(seal(key, png, original_aad(job_id, name)))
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
                write_zip(root)
            residual = sum(m.report["verification"]["residual"] for m in media)
            needs_review = any(m.report["summary"]["needs_review"] for m in media)
            s.add_all(media)
            job.summary = {
                "files": len(files),
                "processed": len(media),
                "rejected": rejected,
                "skipped": skipped,
                "needs_review": needs_review,
                "residual": residual,
            }
            if not media:
                job.status, job.error = "failed", "aucun fichier valide"
            else:
                # Résidu après remasquage = fuite possible : bloqué. Zone grise : revue humaine (EF6).
                job.status = "blocked" if residual else "review" if needs_review else "done"
        except (InvalidInput, UnsafeArchive) as e:
            job.status, job.error = "failed", str(e)
        except Exception as e:  # noqa: BLE001 - le job doit finir dans un état connu
            log.error("job %s : %s", job_id, type(e).__name__)  # pas de message : il peut citer un fichier
            job.status, job.error = "failed", "erreur interne"
        finally:
            # Minimisation : aucun original en clair ne reste. Chiffrés (EF8), ils ne survivent que
            # le temps de la revue. La revue ne peut qu'ajouter des masques, jamais en retirer.
            src.unlink(missing_ok=True)
            shutil.rmtree(root / "in", ignore_errors=True)
            if job.status != "review":
                shutil.rmtree(root / "originals", ignore_errors=True)
        audit(s, None, "job.process", job_id, job.status)
        s.commit()


MAX_REVIEW_BOXES = 200


def apply_review(job: Job, media: list[Media], decision: str, add: dict[int, list], user_id: int,
                 root: Path) -> int:
    """EF6 : le relecteur valide ou rejette, et peut masquer des zones oubliées (boîte noire).

    Renvoie le nombre de zones ajoutées. Lève ValueError si une boîte ne vise pas une image du job.
    """
    by_id = {m.id: m for m in media}
    if not set(add) <= set(by_id):
        raise ValueError("média inconnu pour ce job")
    if sum(len(b) for b in add.values()) > MAX_REVIEW_BOXES:
        raise ValueError(f"au plus {MAX_REVIEW_BOXES} zones")
    # Tout est validé avant d'écrire : pas de job à moitié modifié sur disque.
    for mid, boxes in add.items():
        r = by_id[mid].report
        if boxes and "tracks" in r:
            # shortcut: pas d'ajout de zone sur vidéo (il faudrait la suivre) ; le relecteur rejette.
            raise ValueError("ajout de zone non supporté sur une vidéo : rejeter le job")
        w, h = r["input"]["width"], r["input"]["height"]
        for x, y, bw, bh in boxes:
            if bw <= 0 or bh <= 0 or x >= w or y >= h or x + bw <= 0 or y + bh <= 0:
                raise ValueError("zone hors de l'image")
    added = 0
    at = now().isoformat(timespec="seconds")
    for m in media:
        boxes = add.get(m.id, []) if decision == "approve" else []
        report = copy.deepcopy(m.report)  # colonne JSON : réaffecter pour que SQLAlchemy la sauve
        if boxes:
            path = root / "out" / m.output_name
            img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
            for x, y, bw, bh in boxes:
                apply(img, (x, y, bw, bh), "box")
                report["detections"].append({
                    "category": "manual", "label": "", "box": [x, y, bw, bh], "score": 1.0,
                    "status": "masked", "method": "box", "model": f"revue:{user_id}"})
            save_clean(img, path, report["input"]["format"])
            report["summary"]["by_status"]["masked"] = (
                report["summary"]["by_status"].get("masked", 0) + len(boxes))
            report["output"]["sha256"] = m.output_sha256 = sha256(path)
            added += len(boxes)
        report["review"] = {"decision": decision, "by": user_id, "at": at, "added": len(boxes)}
        write_report(report, root / "out" / f"{Path(m.output_name).stem.removesuffix('.anon')}.report.json")
        m.report = report
    if job.kind == "zip":
        write_zip(root)
    shutil.rmtree(root / "originals", ignore_errors=True)  # EF8 : la revue est close
    job.status = "done" if decision == "approve" else "rejected"
    job.summary = {**job.summary, "review": decision, "review_added": added}
    return added
