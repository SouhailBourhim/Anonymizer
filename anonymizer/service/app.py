"""API FastAPI (EF1, EF4, EF6, EF7, EF9). Lancer : uvicorn anonymizer.service.app:app"""

import hmac
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__
from ..inputs import EXTENSION, sniff
from ..pdf import render_pdf
from .context import Context
from .db import ROLES, Job, Media, User, audit, now
from .jobs import MAX_REVIEW_BOXES, apply_review, job_dir, original_aad, original_path, run_job
from .metrics import DbCollector
from .security import LoginThrottle, hash_password, make_token, read_token, verify_password
from .settings import Settings, from_env
from .vault import unseal

CHUNK = 2**20
JOB_KIND = {"jpeg": "image", "png": "image", "zip": "zip", "mp4": "video"}
STATIC = Path(__file__).parent / "static"
# Sur toutes les réponses : les fichiers servis sont des données, jamais à mettre en cache.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
# Page de revue : aucun script ni style externe, aucun cadre.
UI_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; media-src 'self' blob:; "
                               "frame-ancestors 'none'; form-action 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class UserIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    password: str = Field(min_length=12)
    role: Literal[ROLES]


class ReviewIn(BaseModel):
    decision: Literal["approve", "reject"]
    # média -> zones (x, y, l, h) à masquer en plus ; seulement avec "approve".
    add: dict[int, list[tuple[int, int, int, int]]] = Field(default_factory=dict,
                                                           max_length=MAX_REVIEW_BOXES)


class JobOut(BaseModel):
    id: str
    status: str
    kind: str
    error: str | None
    summary: dict | None


def create_app(settings: Settings | None = None, ctx: Context | None = None) -> FastAPI:
    settings = settings or from_env()
    ctx = ctx or Context(settings)
    app = FastAPI(title="Anonymizer", version=__version__,
                  **({} if settings.docs else {"docs_url": None, "redoc_url": None, "openapi_url": None}))

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)  # la page de revue garde sa propre CSP
        return response
    oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/token")
    throttle = LoginThrottle()

    def db():
        with ctx.Session() as s:
            yield s

    DB = Annotated[Session, Depends(db)]

    def current_user(s: DB, token: Annotated[str, Depends(oauth2)]) -> User:
        uid = read_token(token, settings.jwt_secret)
        user = s.get(User, uid) if uid is not None else None
        if user is None:
            raise HTTPException(401, "jeton invalide", headers={"WWW-Authenticate": "Bearer"})
        return user

    def require(*roles: str):
        def dep(user: Annotated[User, Depends(current_user)]) -> User:
            if user.role not in roles:
                raise HTTPException(403, "rôle insuffisant")
            return user

        return dep

    def owned_job(job_id: str, user: User, s: Session) -> Job:
        job = s.get(Job, job_id)
        # 404 plutôt que 403 : on ne révèle pas l'existence du job d'un autre.
        if job is None or (job.owner_id != user.id and user.role not in ("admin", "dpo")):
            raise HTTPException(404, "job introuvable")
        return job

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    registry = CollectorRegistry(auto_describe=False)
    registry.register(DbCollector(ctx.Session))

    @app.get("/metrics", include_in_schema=False)
    def metrics(request: Request):
        # 404 dans tous les cas d'échec : la route ne se révèle pas sans le bon jeton.
        given = request.headers.get("authorization", "").encode()
        if not settings.metrics_token or not hmac.compare_digest(given, f"Bearer {settings.metrics_token}".encode()):
            raise HTTPException(404)
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.post("/auth/token")
    def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], s: DB, request: Request):
        email, ip = form.username.lower(), request.client.host if request.client else "?"
        user = s.scalar(select(User).where(User.email == email))
        if wait := throttle.retry_after(email, ip):  # avant Argon2 : ne coûte rien à l'attaquant
            audit(s, user.id if user else None, "auth.login", outcome="throttled")
            s.commit()
            raise HTTPException(429, "trop de tentatives, réessayer plus tard",
                                headers={"Retry-After": str(wait)})
        ok = verify_password(form.password, user.password_hash if user else None)
        audit(s, user.id if user else None, "auth.login", outcome="ok" if ok else "denied")
        s.commit()
        if not ok:
            throttle.failed(email, ip)
            raise HTTPException(401, "identifiants invalides", headers={"WWW-Authenticate": "Bearer"})
        throttle.succeeded(email)
        token = make_token(user.id, settings.jwt_secret, settings.token_minutes)
        # Type de jeton OAuth2, pas un secret.
        token_type = "bearer"  # nosec B105
        return {"access_token": token, "token_type": token_type}

    @app.post("/users", status_code=201)
    def create_user(body: UserIn, s: DB, admin: Annotated[User, Depends(require("admin"))]):
        email = body.email.lower()
        if s.scalar(select(User).where(User.email == email)):
            raise HTTPException(409, "utilisateur existant")
        user = User(email=email, password_hash=hash_password(body.password), role=body.role)
        s.add(user)
        s.flush()
        audit(s, admin.id, "user.create", str(user.id))
        s.commit()
        return {"id": user.id, "email": user.email, "role": user.role}

    @app.post("/jobs", status_code=202, response_model=JobOut)
    def create_job(
        file: UploadFile,
        s: DB,
        tasks: BackgroundTasks,
        user: Annotated[User, Depends(require("operator", "admin"))],
    ):
        job = Job(owner_id=user.id, kind="", input_ext="",
                  expires_at=now() + timedelta(days=settings.retention_days))
        s.add(job)
        s.flush()  # attribue l'id
        root = job_dir(ctx, job.id)
        root.mkdir(parents=True)
        tmp, size = root / "upload.part", 0
        with tmp.open("wb") as f:
            while chunk := file.file.read(CHUNK):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    f.close()
                    tmp.unlink()
                    root.rmdir()
                    raise HTTPException(413, "fichier trop gros")
                f.write(chunk)
        real = sniff(tmp)
        if real is None:
            tmp.unlink()
            root.rmdir()
            raise HTTPException(415, "type réel non supporté (JPEG, PNG, MP4 ou ZIP)")
        job.kind, job.input_ext = JOB_KIND[real], EXTENSION[real]
        tmp.replace(root / f"input{job.input_ext}")
        audit(s, user.id, "job.create", job.id)
        s.commit()
        if settings.eager:
            tasks.add_task(run_job, job.id, ctx)
        else:
            from .worker import celery_app

            celery_app.send_task("process_job", args=[job.id])
        return JobOut(id=job.id, status=job.status, kind=job.kind, error=None, summary=None)

    @app.get("/jobs/{job_id}", response_model=JobOut)
    def get_job(job_id: str, s: DB, user: Annotated[User, Depends(current_user)]):
        job = owned_job(job_id, user, s)
        return JobOut(id=job.id, status=job.status, kind=job.kind, error=job.error,
                      summary=job.summary)

    def job_media(s: Session, job: Job) -> list[Media]:
        return list(s.scalars(select(Media).where(Media.job_id == job.id).order_by(Media.id)))

    def report_of(s: Session, job: Job, user: User) -> dict:
        if job.status not in ("review", "done", "blocked", "rejected", "expired"):
            raise HTTPException(409, f"job {job.status}")
        media = job_media(s, job)
        audit(s, user.id, "job.report", job.id)
        s.commit()
        if job.kind != "zip":
            return media[0].report
        return {"summary": job.summary, "files": [{"name": m.output_name, "report": m.report}
                                                  for m in media]}

    @app.get("/jobs/{job_id}/report")
    def get_report(job_id: str, s: DB, user: Annotated[User, Depends(current_user)]):
        return report_of(s, owned_job(job_id, user, s), user)

    @app.get("/jobs/{job_id}/report.pdf")
    def get_report_pdf(job_id: str, s: DB, user: Annotated[User, Depends(current_user)]):
        job = owned_job(job_id, user, s)
        pdf = render_pdf(report_of(s, job, user), job.id)
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{job.id}.pdf"'})

    # --- Revue manuelle (EF6) : DPO ou admin, jamais sur ses propres jobs. ---
    reviewer = Depends(require("dpo", "admin"))

    def reviewable(job_id: str, s: Session, user: User) -> Job:
        job = owned_job(job_id, user, s)
        if job.status != "review":
            raise HTTPException(409, f"job {job.status}")
        if job.owner_id == user.id:  # séparation des tâches : pas d'auto-validation
            raise HTTPException(403, "on ne relit pas son propre job")
        return job

    @app.get("/review/jobs")
    def review_queue(s: DB, user: Annotated[User, reviewer]):
        jobs = s.scalars(select(Job).where(Job.status == "review", Job.owner_id != user.id)
                         .order_by(Job.created_at)).all()
        return [{
            "id": j.id, "kind": j.kind, "created_at": j.created_at.isoformat(timespec="seconds"),
            "media": [{
                "id": m.id, "video": "tracks" in m.report,
                "width": m.report["input"]["width"], "height": m.report["input"]["height"],
                # Les pistes vidéo n'ont pas de boîte unique : seules les images montrent des zones.
                "detections": m.report.get("detections", []),
                "tracks": m.report.get("tracks", []),
                "original": original_path(job_dir(ctx, j.id), m.output_name).is_file(),
            } for m in job_media(s, j)],
        } for j in jobs]

    @app.get("/review/jobs/{job_id}/media/{media_id}")
    def review_media(job_id: str, media_id: int, s: DB, user: Annotated[User, reviewer]):
        job = reviewable(job_id, s, user)
        m = s.get(Media, media_id)
        if m is None or m.job_id != job.id:
            raise HTTPException(404, "média introuvable")
        audit(s, user.id, "review.view", job.id)
        s.commit()
        # Sortie déjà anonymisée : le relecteur ne voit jamais l'original (supprimé).
        return FileResponse(job_dir(ctx, job.id) / "out" / m.output_name,
                            headers={"Cache-Control": "no-store"})

    @app.get("/review/jobs/{job_id}/media/{media_id}/original")
    def review_original(job_id: str, media_id: int, s: DB, user: Annotated[User, reviewer]):
        """EF8 : l'original, déchiffré en mémoire, pour comparer. Chaque consultation est journalisée."""
        job = reviewable(job_id, s, user)
        m = s.get(Media, media_id)
        enc = original_path(job_dir(ctx, job.id), m.output_name) if m and m.job_id == job.id else None
        if enc is None or not enc.is_file() or settings.originals_key is None:
            raise HTTPException(404, "original non conservé")
        audit(s, user.id, "review.original", job.id)
        s.commit()
        data = unseal(settings.originals_key, enc.read_bytes(), original_aad(job.id, m.output_name))
        return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/review/jobs/{job_id}")
    def review_job(job_id: str, body: ReviewIn, s: DB, user: Annotated[User, reviewer]):
        job = reviewable(job_id, s, user)
        try:
            added = apply_review(job, job_media(s, job), body.decision, body.add, user.id,
                                 job_dir(ctx, job.id))
        except ValueError as e:
            s.rollback()
            raise HTTPException(422, str(e)) from None
        audit(s, user.id, f"review.{body.decision}", job.id)
        s.commit()
        return {"id": job.id, "status": job.status, "added": added}

    @app.get("/review", include_in_schema=False)
    def review_page():
        return FileResponse(STATIC / "review.html", headers=UI_HEADERS)

    @app.get("/review/app.css", include_in_schema=False)
    def review_style():
        return FileResponse(STATIC / "review.css", media_type="text/css", headers=UI_HEADERS)

    @app.get("/review/app.js", include_in_schema=False)
    def review_script():
        return FileResponse(STATIC / "review.js", media_type="text/javascript", headers=UI_HEADERS)

    @app.get("/jobs/{job_id}/result")
    def get_result(job_id: str, s: DB, user: Annotated[User, Depends(current_user)]):
        job = owned_job(job_id, user, s)
        if job.status == "expired":
            raise HTTPException(410, "fichiers supprimés à l'échéance de rétention")
        if job.status != "done":
            detail = {"blocked": "résidu détecté après remasquage",
                      "review": "en attente de revue manuelle",
                      "rejected": "rejeté à la revue"}.get(job.status, f"job {job.status}")
            raise HTTPException(409, detail)
        root = job_dir(ctx, job.id)
        audit(s, user.id, "job.download", job.id)
        s.commit()
        if job.kind == "zip":
            return FileResponse(root / "result.zip", filename=f"{job.id}.zip")
        name = s.scalar(select(Media.output_name).where(Media.job_id == job.id))
        return FileResponse(root / "out" / name, filename=f"{job.id}{job.input_ext}")

    return app


def __getattr__(name: str):
    # `uvicorn anonymizer.service.app:app` : l'app n'est construite qu'à ce moment-là (lit l'env).
    if name == "app":
        return create_app()
    raise AttributeError(name)
