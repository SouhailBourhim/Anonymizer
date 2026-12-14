import io
import zipfile

import numpy as np
import pytest
from conftest import FakeDetector, white
from PIL import Image

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import select

from anonymizer.service.app import create_app
from anonymizer.service.context import Context
from anonymizer.service.db import AuditLog, User
from anonymizer.service.security import hash_password
from anonymizer.service.settings import Settings

PASSWORD = "mot-de-passe-de-test-1"
FACE = ("face", (10, 10, 20, 20), 0.95)


def png_bytes(h=60, w=80) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(white(h, w)).save(buf, "PNG")
    return buf.getvalue()


def make_client(tmp_path, verifier=None, **overrides):
    settings = Settings(
        jwt_secret="x" * 32,
        database_url=f"sqlite:///{tmp_path / 'app.db'}",
        storage_dir=tmp_path / "storage",
        eager=True,
        **overrides,
    )
    det = FakeDetector([FACE], "fake-face", only_if_visible=True)
    ctx = Context(settings, detectors=[det], verifiers=[verifier or det])
    with ctx.Session() as s:
        for email, role in [("op@x.ma", "operator"), ("op2@x.ma", "operator"),
                            ("dpo@x.ma", "dpo"), ("ds@x.ma", "data_scientist"),
                            ("admin@x.ma", "admin")]:
            s.add(User(email=email, password_hash=hash_password(PASSWORD), role=role))
        s.commit()
    return TestClient(create_app(settings, ctx)), ctx


def auth(client, email):
    r = client.post("/auth/token", data={"username": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def upload(client, headers, data: bytes, name="photo.png"):
    return client.post("/jobs", headers=headers, files={"file": (name, data)})


@pytest.fixture
def api(tmp_path):
    return make_client(tmp_path)


def test_login_rejects_bad_password_and_unknown_user(api):
    client, _ = api
    assert client.post("/auth/token", data={"username": "op@x.ma", "password": "faux"}).status_code == 401
    assert client.post("/auth/token", data={"username": "nobody@x.ma", "password": PASSWORD}).status_code == 401
    assert client.get("/jobs/abc").status_code == 401  # sans jeton


def test_image_job_end_to_end(api, tmp_path):
    client, _ = api
    h = auth(client, "op@x.ma")
    r = upload(client, h, png_bytes())
    assert r.status_code == 202
    job_id = r.json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=h).json()
    assert job["status"] == "done"
    assert job["summary"]["processed"] == 1

    report = client.get(f"/jobs/{job_id}/report", headers=h).json()
    assert report["summary"]["by_status"] == {"masked": 1}

    result = client.get(f"/jobs/{job_id}/result", headers=h)
    img = np.array(Image.open(io.BytesIO(result.content)))
    assert not img[10:30, 10:30].any()  # visage masqué
    assert img[50:, 60:].all()  # reste intact

    # Minimisation : l'original n'est pas conservé.
    assert not list((tmp_path / "storage" / "jobs" / job_id).glob("input*"))


def test_object_level_access_control(api):
    client, _ = api
    job_id = upload(client, auth(client, "op@x.ma"), png_bytes()).json()["id"]
    assert client.get(f"/jobs/{job_id}", headers=auth(client, "op2@x.ma")).status_code == 404
    assert client.get(f"/jobs/{job_id}/result", headers=auth(client, "op2@x.ma")).status_code == 404
    assert client.get(f"/jobs/{job_id}", headers=auth(client, "dpo@x.ma")).status_code == 200


def test_roles(api):
    client, _ = api
    assert upload(client, auth(client, "ds@x.ma"), png_bytes()).status_code == 403
    body = {"email": "new@x.ma", "password": PASSWORD, "role": "operator"}
    assert client.post("/users", json=body, headers=auth(client, "op@x.ma")).status_code == 403
    assert client.post("/users", json=body, headers=auth(client, "admin@x.ma")).status_code == 201
    assert client.post("/users", json=body, headers=auth(client, "admin@x.ma")).status_code == 409


def test_upload_type_and_size_checks(tmp_path):
    client, _ = make_client(tmp_path, max_upload_bytes=1000)
    h = auth(client, "op@x.ma")
    assert upload(client, h, b"#!/bin/sh\nrm -rf /", "x.jpg").status_code == 415
    assert upload(client, h, b"\x89PNG\r\n\x1a\n" + b"0" * 2000).status_code == 413


def test_zip_job(api):
    client, _ = api
    h = auth(client, "op@x.ma")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a/one.png", png_bytes())
        zf.writestr("two.png", png_bytes())
        zf.writestr("notes.txt", "x")
    job_id = upload(client, h, buf.getvalue(), "lot.zip").json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=h).json()
    assert job["status"] == "done"
    assert (job["summary"]["processed"], job["summary"]["skipped"]) == (2, 1)

    result = zipfile.ZipFile(io.BytesIO(client.get(f"/jobs/{job_id}/result", headers=h).content))
    assert sorted(result.namelist()) == [
        "0000_one.anon.png", "0000_one.report.json", "0001_two.anon.png", "0001_two.report.json"
    ]


def test_residual_blocks_download(tmp_path):
    always = FakeDetector([FACE], "always")  # voit encore le visage même masqué
    client, _ = make_client(tmp_path, verifier=always)
    h = auth(client, "op@x.ma")
    job_id = upload(client, h, png_bytes()).json()["id"]
    assert client.get(f"/jobs/{job_id}", headers=h).json()["status"] == "blocked"
    assert client.get(f"/jobs/{job_id}/result", headers=h).status_code == 409


def test_interrupted_job_is_reprocessed_on_redelivery(api):
    from anonymizer.service.db import Job
    from anonymizer.service.jobs import run_job

    client, ctx = api
    h = auth(client, "op@x.ma")
    job_id = upload(client, h, png_bytes()).json()["id"]
    with ctx.Session() as s:  # simule un worker tombé pendant le traitement
        job = s.get(Job, job_id)
        job.status, job.summary = "running", None
        s.commit()
    job_dir = ctx.settings.storage_dir / "jobs" / job_id
    (job_dir / "input.png").write_bytes(png_bytes())

    run_job(job_id, ctx)  # relivraison Celery

    assert client.get(f"/jobs/{job_id}", headers=h).json()["status"] == "done"
    assert not (job_dir / "input.png").exists()


def test_audit_log_has_no_file_names(api):
    client, ctx = api
    h = auth(client, "op@x.ma")
    job_id = upload(client, h, png_bytes(), "Jean_Dupont_CIN.png").json()["id"]
    client.get(f"/jobs/{job_id}/result", headers=h)
    with ctx.Session() as s:
        rows = s.scalars(select(AuditLog)).all()
    actions = [r.action for r in rows]
    assert {"auth.login", "job.create", "job.process", "job.download"} <= set(actions)
    assert not any("Dupont" in str(r.object_id) for r in rows)
