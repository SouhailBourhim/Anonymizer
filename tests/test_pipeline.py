import json

import pytest
from conftest import FakeDetector, white
from PIL import Image

from anonymizer.pipeline import anonymize, process_file
from anonymizer.policy import load_policy


def test_statuses_follow_thresholds():
    policy = load_policy()
    det = FakeDetector(
        [("face", (0, 0, 10, 10), 0.9), ("face", (20, 0, 10, 10), 0.4), ("face", (40, 0, 10, 10), 0.1)]
    )
    out, dets, _caught, _residual = anonymize(white(), [det], [], policy)
    assert [d.status for d in dets] == ["masked", "review", "ignored"]
    assert not out[0:10, 0:10].any()  # sûr : masqué
    assert not out[0:10, 20:30].any()  # zone grise : masquée aussi, jamais laissée en clair
    assert out[0:10, 40:50].all()  # sous le seuil bas : intact


def test_cross_check_remasks_what_primary_missed():
    policy = load_policy()
    primary = FakeDetector([])  # le détecteur principal rate le visage
    second = FakeDetector([("face", (50, 50, 20, 20), 0.8)], "second", only_if_visible=True)
    out, _dets, caught, residual = anonymize(white(), [primary], [second], policy)
    assert len(caught) == 1 and caught[0].status == "remasked"
    assert residual == []
    assert not out[50:70, 50:70].any()


def test_policy_rejects_unknown_method(tmp_path):
    bad = tmp_path / "p.yaml"
    bad.write_text("methods: {face: sepia}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="méthode inconnue"):
        load_policy(bad)


def test_process_file_writes_clean_image_and_report(tmp_path):
    src = tmp_path / "photo.png"
    Image.fromarray(white(60, 80)).save(src)
    dst = tmp_path / "out" / "photo.anon.png"
    det = FakeDetector([("face", (10, 10, 20, 20), 0.95)], "fake-face", only_if_visible=True)

    report = process_file(src, dst, [det], [det], load_policy())

    saved = json.loads((tmp_path / "out" / "photo.report.json").read_text(encoding="utf-8"))
    assert saved == report
    assert report["summary"]["by_status"] == {"masked": 1}
    assert report["metadata"]["remaining_in_output"] == []
    assert report["input"]["sha256"] != report["output"]["sha256"]
    assert "photo" not in json.dumps(report)  # pas de nom de fichier dans le rapport


def test_verifier_seeing_a_black_box_is_not_a_leak():
    # Un vérificateur qui « voit » une plaque dans le rectangle noir ne doit ni remasquer ni bloquer.
    from anonymizer.pipeline import anonymize
    from anonymizer.policy import load_policy

    det = FakeDetector([("plate", (20, 20, 40, 15), 0.9)])
    sees_black = FakeDetector([("plate", (22, 21, 36, 13), 0.8)])  # voit toujours, même masqué
    _, _, caught, residual = anonymize(white(), [det], [sees_black], load_policy())
    assert caught == [] and residual == []
