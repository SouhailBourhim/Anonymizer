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


def make_client(tmp_path, verifier=None, dets=(FACE,), **overrides):
    settings = Settings(
        jwt_secret="x" * 32,
        database_url=f"sqlite:///{tmp_path / 'app.db'}",
        storage_dir=tmp_path / "storage",
        eager=True,
        **overrides,
    )
    det = FakeDetector(list(dets), "fake-face", only_if_visible=True)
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


class NewFindEachTime:
    """Vérificateur qui trouve à chaque passage une nouvelle région encore visible."""

    name = "cycling"

    def __init__(self, boxes):
        self.boxes = list(boxes)

    def detect(self, img):
        from anonymizer.detectors import Detection

        return [Detection("face", self.boxes.pop(0), 0.9, self.name)] if self.boxes else []


def test_residual_blocks_download(tmp_path):
    cycling = NewFindEachTime([(40, 10, 10, 10), (60, 40, 10, 10)])
    client, _ = make_client(tmp_path, verifier=cycling)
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


GREY_FACE = ("face", (10, 10, 20, 20), 0.45)  # entre les seuils bas (0.3) et haut (0.6)


def test_low_confidence_needs_review_then_approve_with_extra_box(tmp_path):
    client, ctx = make_client(tmp_path, dets=(GREY_FACE,))
    op, dpo = auth(client, "op@x.ma"), auth(client, "dpo@x.ma")
    job_id = upload(client, op, png_bytes()).json()["id"]
    assert client.get(f"/jobs/{job_id}", headers=op).json()["status"] == "review"
    r = client.get(f"/jobs/{job_id}/result", headers=op)
    assert r.status_code == 409 and "revue" in r.json()["detail"]
    assert client.get("/review/jobs", headers=op).status_code == 403  # opérateur : pas relecteur

    queue = client.get("/review/jobs", headers=dpo).json()
    assert [j["id"] for j in queue] == [job_id]
    media = queue[0]["media"][0]
    assert [d["status"] for d in media["detections"]] == ["review"]
    preview = client.get(f"/review/jobs/{job_id}/media/{media['id']}", headers=dpo)
    assert preview.status_code == 200 and preview.content.startswith(b"\x89PNG")
    assert not np.array(Image.open(io.BytesIO(preview.content)))[10:30, 10:30].any()  # déjà masqué

    body = {"decision": "approve", "add": {str(media["id"]): [[50, 40, 10, 10]]}}
    r = client.post(f"/review/jobs/{job_id}", json=body, headers=dpo)
    assert r.json() == {"id": job_id, "status": "done", "added": 1}

    img = np.array(Image.open(io.BytesIO(client.get(f"/jobs/{job_id}/result", headers=op).content)))
    assert not img[40:50, 50:60].any()  # zone ajoutée par le relecteur
    assert img[50:, :40].all()  # hors des zones et de leur marge
    report = client.get(f"/jobs/{job_id}/report", headers=op).json()
    assert report["review"]["decision"] == "approve" and report["review"]["added"] == 1
    assert report["detections"][-1]["category"] == "manual"
    pdf = client.get(f"/jobs/{job_id}/report.pdf", headers=op)
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    with ctx.Session() as s:
        assert "review.approve" in [a.action for a in s.scalars(select(AuditLog))]


def test_review_guards_and_reject(tmp_path):
    client, _ = make_client(tmp_path, dets=(GREY_FACE,))
    admin, dpo = auth(client, "admin@x.ma"), auth(client, "dpo@x.ma")
    job_id = upload(client, admin, png_bytes()).json()["id"]
    # Séparation des tâches : l'auteur du job ne le relit pas.
    assert client.get("/review/jobs", headers=admin).json() == []
    assert client.post(f"/review/jobs/{job_id}", json={"decision": "approve"},
                       headers=admin).status_code == 403

    mid = client.get("/review/jobs", headers=dpo).json()[0]["media"][0]["id"]
    for bad in ([[500, 500, 10, 10]], [[0, 0, 0, 10]]):
        r = client.post(f"/review/jobs/{job_id}", json={"decision": "approve", "add": {mid: bad}},
                        headers=dpo)
        assert r.status_code == 422
    assert client.get(f"/jobs/{job_id}", headers=dpo).json()["status"] == "review"

    r = client.post(f"/review/jobs/{job_id}", json={"decision": "reject"}, headers=dpo)
    assert r.json()["status"] == "rejected"
    assert client.get(f"/jobs/{job_id}/result", headers=admin).status_code == 409
    assert client.post(f"/review/jobs/{job_id}", json={"decision": "approve"},
                       headers=dpo).status_code == 409  # déjà décidé


def test_review_page_is_served_with_strict_headers(api):
    client, _ = api
    page = client.get("/review")
    assert page.status_code == 200 and "revue manuelle" in page.text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert client.get("/review/app.js").headers["content-type"].startswith("text/javascript")


def test_video_job(api, tmp_path):
    import cv2

    client, _ = api
    h = auth(client, "op@x.ma")
    path = tmp_path / "clip.mp4"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (80, 60))
    for _ in range(12):
        w.write(white(60, 80))
    w.release()
    job_id = upload(client, h, path.read_bytes(), "clip.mp4").json()["id"]

    job = client.get(f"/jobs/{job_id}", headers=h).json()
    assert (job["kind"], job["status"]) == ("video", "done")
    out = tmp_path / "out.mp4"
    out.write_bytes(client.get(f"/jobs/{job_id}/result", headers=h).content)
    cap = cv2.VideoCapture(str(out))
    frames = []
    while (f := cap.read())[0]:
        frames.append(f[1])
    cap.release()
    assert len(frames) == 12
    assert all(f[12:28, 12:28].max() < 40 for f in frames)  # visage masqué sur chaque image
    report = client.get(f"/jobs/{job_id}/report", headers=h).json()
    assert report["input"]["frames"] == 12 and len(report["tracks"]) == 1
    assert client.get(f"/jobs/{job_id}/report.pdf", headers=h).content.startswith(b"%PDF")


def test_login_throttle(api):
    client, ctx = api
    bad = {"username": "op@x.ma", "password": "mauvais-mot-de-passe"}
    for _ in range(5):
        assert client.post("/auth/token", data=bad).status_code == 401
    r = client.post("/auth/token", data={"username": "op@x.ma", "password": PASSWORD})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0  # même le bon mot de passe
    assert client.post("/auth/token", data={"username": "dpo@x.ma", "password": PASSWORD}).status_code == 200
    with ctx.Session() as s:
        assert "throttled" in [a.outcome for a in s.scalars(select(AuditLog))]


def test_login_throttle_by_ip_and_window():
    from anonymizer.service.security import LoginThrottle

    t = LoginThrottle(max_failures=5, max_ip_failures=3, window_s=60)
    for i in range(3):
        t.failed(f"user{i}@x.ma", "1.2.3.4", now=0)
    assert t.retry_after("autre@x.ma", "1.2.3.4", now=1) == 59  # pulvérisation depuis une IP
    assert t.retry_after("autre@x.ma", "5.6.7.8", now=1) == 0
    assert t.retry_after("autre@x.ma", "1.2.3.4", now=61) == 0  # fenêtre écoulée


def test_purge_expired_jobs(api):
    from datetime import timedelta

    from anonymizer.service.db import now
    from anonymizer.service.purge import purge_expired

    client, ctx = api
    h = auth(client, "op@x.ma")
    job_id = upload(client, h, png_bytes()).json()["id"]
    root = ctx.settings.storage_dir / "jobs" / job_id
    assert any(root.rglob("*.anon.png"))

    assert purge_expired(ctx) == 0  # pas encore échu
    assert purge_expired(ctx, now() + timedelta(days=8)) == 1
    assert not root.exists()
    assert client.get(f"/jobs/{job_id}", headers=h).json()["status"] == "expired"
    assert client.get(f"/jobs/{job_id}/result", headers=h).status_code == 410
    assert client.get(f"/jobs/{job_id}/report", headers=h).status_code == 200  # trace gardée
    assert purge_expired(ctx, now() + timedelta(days=9)) == 0


def test_security_headers_and_docs_switch(tmp_path):
    client, _ = make_client(tmp_path)
    r = client.get("/healthz")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    assert client.get("/docs").status_code == 200
    csp = client.get("/review").headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "base-uri 'none'" in csp and "unsafe-inline" not in csp

    closed, _ = make_client(tmp_path / "prod", docs=False)
    assert closed.get("/docs").status_code == 404 and closed.get("/openapi.json").status_code == 404


def test_metrics_need_token_and_count_jobs(tmp_path):
    token = "m" * 32
    client, _ = make_client(tmp_path, metrics_token=token)
    h = auth(client, "op@x.ma")
    assert upload(client, h, png_bytes()).status_code == 202
    assert client.get("/metrics").status_code == 404
    assert client.get("/metrics", headers={"Authorization": "Bearer " + "x" * 32}).status_code == 404
    body = client.get("/metrics", headers={"Authorization": f"Bearer {token}"}).text
    assert 'anonymizer_jobs{kind="image",status="done"} 1.0' in body
    assert 'anonymizer_detection_score_bucket{category="face",le="1.0"} 1.0' in body
    assert 'anonymizer_audit_events_total{action="auth.login",outcome="ok"}' in body
    assert "@" not in body  # aucune donnée personnelle (emails)

    closed, _ = make_client(tmp_path / "b")  # sans jeton configuré : pas de route
    assert closed.get("/metrics", headers={"Authorization": "Bearer "}).status_code == 404


def test_encrypted_original_lives_only_during_review(tmp_path):
    import os

    from anonymizer.service.jobs import original_path

    key = os.urandom(32)
    client, ctx = make_client(tmp_path, dets=(GREY_FACE,), originals_key=key)
    op, dpo = auth(client, "op@x.ma"), auth(client, "dpo@x.ma")
    job_id = upload(client, op, png_bytes()).json()["id"]
    media = client.get("/review/jobs", headers=dpo).json()[0]["media"][0]
    assert media["original"] is True
    root = ctx.settings.storage_dir / "jobs" / job_id
    enc = next((root / "originals").iterdir())
    assert b"PNG" not in enc.read_bytes()  # chiffré au repos

    url = f"/review/jobs/{job_id}/media/{media['id']}/original"
    assert client.get(url, headers=op).status_code == 403  # opérateur : pas relecteur
    r = client.get(url, headers=dpo)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert np.array(Image.open(io.BytesIO(r.content)))[10:30, 10:30].all()  # l'original, en clair

    # Chiffré lié à son job : déplacé ailleurs, il ne se déchiffre plus.
    from cryptography.exceptions import InvalidTag

    from anonymizer.service.vault import unseal
    with pytest.raises(InvalidTag):
        unseal(key, enc.read_bytes(), "autre-job/photo.anon.png")

    client.post(f"/review/jobs/{job_id}", json={"decision": "approve"}, headers=dpo)
    assert not (root / "originals").exists()  # détruit à la décision
    with ctx.Session() as s:
        assert "review.original" in [a.action for a in s.scalars(select(AuditLog))]
    assert not original_path(root, "photo.anon.png").exists()


def test_no_original_kept_without_review_or_key(tmp_path):
    import os

    client, ctx = make_client(tmp_path, originals_key=os.urandom(32))  # visage sûr : pas de revue
    job_id = upload(client, auth(client, "op@x.ma"), png_bytes()).json()["id"]
    assert not (ctx.settings.storage_dir / "jobs" / job_id / "originals").exists()

    plain, _ = make_client(tmp_path / "b", dets=(GREY_FACE,))  # pas de clé : rien de gardé
    job_id = upload(plain, auth(plain, "op@x.ma"), png_bytes()).json()["id"]
    dpo = auth(plain, "dpo@x.ma")
    mid = plain.get("/review/jobs", headers=dpo).json()[0]["media"][0]["id"]
    assert plain.get(f"/review/jobs/{job_id}/media/{mid}/original", headers=dpo).status_code == 404


def test_originals_key_must_be_32_bytes():
    from anonymizer.service.vault import parse_key

    assert parse_key("") is None
    with pytest.raises(RuntimeError):
        parse_key("trop-court")
