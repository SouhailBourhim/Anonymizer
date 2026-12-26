from pathlib import Path

import cv2
import numpy as np
import pytest
from conftest import FakeDetector, white

from anonymizer.detectors.plate import decode, letterbox, tiles
from anonymizer.detectors.text import OcrTextDetector, plate_ma
from anonymizer.evaluate import evaluate
from anonymizer.models import PLATE
from anonymizer.policy import load_policy


@pytest.mark.parametrize("text", [
    "12345 | 1 | 6", "12345|6", "12345 - ب - 6", "1234 I 26", "12345-6", "8765 A 1",
    "WW 123456", "123456WW", "12 CD 34", "123-CMD-1",
])
def test_moroccan_plate_formats(text):
    assert plate_ma(text)


@pytest.mark.parametrize("text", [
    "14/12/2026", "Tel: 06 12 34 56 78", "2026", "Reunion budget mardi", "12345", "AB123456",
    "Facture 12345 - 6 articles",
])
def test_not_a_plate(text):
    assert not plate_ma(text)


def test_ocr_detector_tags_plates_and_text():
    def ocr(img):
        return [("12345 | 1 | 6", (5, 5, 50, 12), 0.9), ("a@b.ma", (5, 30, 50, 12), 0.9),
                ("Bonjour", (5, 50, 50, 12), 0.9)]

    dets = OcrTextDetector(ocr).detect(white())
    assert [(d.category, d.label) for d in dets] == [("plate", "plaque-ma"), ("text", "email")]


def test_letterbox_and_decode_round_trip():
    img = np.zeros((300, 1200, 3), np.uint8)
    blob, r, dx, dy = letterbox(img)
    assert blob.shape == (1, 3, 640, 640) and dx == 0 and dy > 0
    # Une plaque à (600, 150) de 200 x 50 dans l'image d'origine, telle que le modèle la sortirait.
    cx, cy, w, h = 600 * r + dx, 150 * r + dy, 200 * r, 50 * r
    out = np.zeros((1, 5, 3), np.float32)
    out[0, :, 0] = [cx, cy, w, h, 0.8]
    out[0, :, 1] = [10, 10, 5, 5, 0.1]  # sous le seuil
    boxes, scores = decode(out, r, dx, dy, 0.3)
    assert scores == [pytest.approx(0.8)]
    assert np.allclose(boxes[0], [500, 125, 200, 50], atol=1)


def test_tiles_cover_the_whole_image():
    h, w, size = 2400, 3300, 1280
    covered = np.zeros((h, w), bool)
    for x, y, tw, th in tiles(h, w, size):
        assert tw <= size and th <= size and x + tw <= w and y + th <= h
        covered[y : y + th, x : x + tw] = True
    assert covered.all()


def _dataset(root: Path, n: int = 3):
    (root / "images").mkdir(parents=True)
    (root / "labels").mkdir()
    for i in range(n):
        cv2.imwrite(str(root / "images" / f"{i}.png"), white(100, 100))
        # face à (10, 10, 20, 20) et plaque à (60, 70, 30, 10), format YOLO normalisé
        (root / "labels" / f"{i}.txt").write_text("0 0.2 0.2 0.2 0.2\n1 0.75 0.75 0.3 0.1\n")


def test_padding_number_or_per_type(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text("padding: 0.1")
    assert load_policy(f)["padding"] == {"face": 0.1, "plate": 0.1, "text": 0.1}
    f.write_text("padding: {face: 0.5}")
    assert load_policy(f)["padding"] == {**load_policy()["padding"], "face": 0.5}
    f.write_text("padding: {text: 2}")
    with pytest.raises(ValueError, match="padding de text"):
        load_policy(f)


def test_evaluate_recall_and_misses(tmp_path):
    _dataset(tmp_path)
    face_only = FakeDetector([("face", (10, 10, 20, 20), 0.9)], only_if_visible=True)
    m = evaluate(tmp_path, [face_only], [face_only], load_policy(), ["face", "plate"])
    assert m["by_category"]["face"] == {"n": 3, "protected": 3, "recall": 1.0}
    assert m["by_category"]["plate"]["recall"] == 0.0
    assert m["recall"] == 0.5 and len(m["misses"]) == 3

    both = FakeDetector([("face", (10, 10, 20, 20), 0.9), ("plate", (60, 70, 30, 10), 0.45)],
                        only_if_visible=True)
    m = evaluate(tmp_path, [both], [both], load_policy(), ["face", "plate"])
    assert m["recall"] == 1.0  # la zone grise est masquée : elle compte comme protégée
    assert 0 < m["over_masking"] < 0.7  # la marge (40 % pour un visage) déborde


def test_extra_plate_model_is_added(tmp_path):
    from anonymizer.detectors.factory import build_detectors

    f = tmp_path / "p.yaml"
    f.write_text("extra_plate_model: absent.onnx")
    if not (Path("models") / PLATE["file"]).is_file():
        pytest.skip("modèle de plaques absent (python -m anonymizer.models)")
    with pytest.raises(FileNotFoundError, match="extra_plate_model"):
        build_detectors(Path("models"), load_policy(f), ocr=False)
    f.write_text(f"extra_plate_model: {(Path('models') / PLATE['file']).as_posix()}")
    detectors, verifiers = build_detectors(Path("models"), load_policy(f), ocr=False)
    name = f"{Path(PLATE['file']).stem}@{PLATE['sha256'][:8]}"
    assert name in [d.name for d in detectors] and name in [d.name for d in verifiers]
    assert "yolov11n-plate-morsetechlab" in [d.name for d in detectors]  # en plus, pas à la place


def test_real_plate_model_if_present():
    path = Path("models") / PLATE["file"]
    if not path.is_file():
        pytest.skip("modèle de plaques absent (python -m anonymizer.models)")
    from anonymizer.detectors.plate import YoloPlateDetector

    img = np.full((480, 640, 3), 90, np.uint8)
    cv2.rectangle(img, (220, 300), (420, 345), (255, 255, 255), -1)
    cv2.rectangle(img, (220, 300), (420, 345), (0, 0, 0), 2)
    cv2.putText(img, "12345 | 6", (238, 334), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    dets = YoloPlateDetector(path).detect(img)
    assert len(dets) == 1 and dets[0].score > 0.5
    x, y, w, h = dets[0].box
    assert abs(x - 220) < 15 and abs(y - 300) < 15 and abs(w - 200) < 25 and abs(h - 45) < 15


def test_mlflow_run_records_params_and_metrics(tmp_path, monkeypatch):
    mlflow = pytest.importorskip("mlflow")
    from anonymizer.evaluate import log_mlflow

    _dataset(tmp_path / "ds")
    det = FakeDetector([("face", (10, 10, 20, 20), 0.9)], only_if_visible=True)
    metrics = evaluate(tmp_path / "ds", [det], [det], load_policy(), ["face", "plate"])
    report = tmp_path / "metrics.json"
    report.write_text("{}")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}")
    log_mlflow("test", metrics, load_policy(), tmp_path / "ds", report)

    run = mlflow.search_runs(experiment_names=["test"], output_format="list")[0]
    assert run.data.metrics["recall_face"] == 1.0 and run.data.metrics["recall_plate"] == 0.0
    assert len(run.data.params["dataset_sha256"]) == 64
    assert run.data.params["model_license-plate-finetune-v1n.onnx"] == PLATE["sha256"][:16]


def test_address_identity_and_names():
    from anonymizer.detectors.text import OcrTextDetector, find_sensitive

    def labels(t, ner=None):
        return {lab for lab, _ in find_sensitive(t, ner)}

    assert "adresse" in labels("12, rue Ibn Sina, Agdal")
    assert "adresse" in labels("HAY RIAD Rabat")
    assert "identite" in labels("Nom : EL AMRANI")
    assert "identite" in labels("Née le : 12.03.1990")
    assert not labels("Total TTC 120,00 DH")
    assert not labels("Bonne route, à bientôt")
    # « Rue barrée » est masqué comme une adresse : indiscernable en capitales, sur-masquage accepté.
    assert labels("Signé par Youssef Alaoui", ner=lambda t: ["Youssef Alaoui"]) == {"personne"}

    ocr = lambda img: [("Signé par Youssef Alaoui", (0, 0, 10, 5), 0.9), ("Bonne journée", (0, 9, 10, 5), 0.9)]
    dets = OcrTextDetector(ocr, ner=lambda t: ["Youssef Alaoui"] if "Alaoui" in t else []).detect(None)
    assert [(d.box, d.label) for d in dets] == [((0, 0, 10, 5), "personne")]


def test_spacy_ner_if_installed():
    pytest = __import__("pytest")
    try:
        from anonymizer.detectors.text import spacy_ner
        ner = spacy_ner()
    except (ImportError, OSError):
        pytest.skip("extra ner non installé")
    assert "Mohamed Bennani" in ner("M. Mohamed Bennani demeure à Casablanca")
    assert ner("Total TTC 120,00 DH") == []
    assert ner("Salle B2") == [] and ner("Livraison prevue") == []  # faux positifs du petit modèle
    assert ner("Mme Khadija Tazi") != []
