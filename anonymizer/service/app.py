"""API FastAPI (EF1, EF7, EF9). Lancer : uvicorn anonymizer.service.app:app"""

from datetime import timedelta
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__
from .context import Context
from .db import ROLES, Job, Media, User, audit, now
from .jobs import job_dir, run_job
from .security import hash_password, make_token, read_token, verify_password
from .settings import Settings, from_env

CHUNK = 2**20
MAGIC = {b"PK\x03\x04": ("zip", ".zip"), b"\xff\xd8\xff": ("image", ".jpg"),
         b"\x89PNG\r\n\x1a\n": ("image", ".png")}


class UserIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    password: str = Field(min_length=12)
    role: Literal[ROLES]


class JobOut(BaseModel):
    id: str
    status: str
    kind: str
    error: str | None
    summary: dict | None


def create_app(settings: Settings | None = None, ctx: Context | None = None) -> FastAPI:
    settings = settings or from_env()
    ctx = ctx or Context(settings)
    app = FastAPI(title="Anonymizer", version=__version__)
    oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/token")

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

    @app.post("/auth/token")
    def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], s: DB):
        user = s.scalar(select(User).where(User.email == form.username.lower()))
        ok = verify_password(form.password, user.password_hash if user else None)
        audit(s, user.id if user else None, "auth.login", outcome="ok" if ok else "denied")
        s.commit()
        if not ok:
            raise HTTPException(401, "identifiants invalides", headers={"WWW-Authenticate": "Bearer"})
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
        with tmp.open("rb") as f:
            head = f.read(8)
        kind = next((v for m, v in MAGIC.items() if head.startswith(m)), None)
        if kind is None:
            tmp.unlink()
            root.rmdir()
            raise HTTPException(415, "type réel non supporté (JPEG, PNG ou ZIP)")
        job.kind, job.input_ext = kind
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

    @app.get("/jobs/{job_id}/report")
    def get_report(job_id: str, s: DB, user: Annotated[User, Depends(current_user)]):
        job = owned_job(job_id, user, s)
        if job.status not in ("done", "blocked"):
            raise HTTPException(409, f"job {job.status}")
        media = s.scalars(select(Media).where(Media.job_id == job.id).order_by(Media.id)).all()
        audit(s, user.id, "job.report", job.id)
        s.commit()
        if job.kind == "image":
            return media[0].report
        return {"summary": job.summary, "files": [{"name": m.output_name, "report": m.report}
                                                  for m in media]}

    @app.get("/jobs/{job_id}/result")
    def get_result(job_id: str, s: DB, user: Annotated[User, Depends(current_user)]):
        job = owned_job(job_id, user, s)
        if job.status != "done":
            detail = "résidu détecté après remasquage" if job.status == "blocked" else f"job {job.status}"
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
