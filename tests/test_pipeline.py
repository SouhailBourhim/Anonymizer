import json

import numpy as np
import pytest
from PIL import Image

from anonymizer.detectors import Detection
from anonymizer.pipeline import anonymize, process_file
from anonymizer.policy import load_policy


class FakeDetector:
    """Renvoie des détections fixes ; `only_if_visible` imite un détecteur qui ne voit plus une
    région une fois qu'elle est noire."""

    def __init__(self, dets, name="fake", only_if_visible=False):
        self.dets, self.name, self.only_if_visible = dets, name, only_if_visible

    def detect(self, img):
        out = []
        for category, (x, y, w, h), score in self.dets:
            if self.only_if_visible and not img[y : y + h, x : x + w].any():
                continue
            out.append(Detection(category, (x, y, w, h), score, self.name))
        return out


def white(h=100, w=100):
    return np.full((h, w, 3), 255, np.uint8)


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
