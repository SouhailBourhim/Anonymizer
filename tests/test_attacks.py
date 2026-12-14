import cv2
import numpy as np

from anonymizer import attacks


class FakeFaces:
    """Un « visage » = un carré texturé. Redétecté et réidentifié tant que sa texture survit."""

    BOX = (40, 40, 60, 60)

    def __init__(self, ref):
        self.ref = ref

    def detect(self, img):
        x, y, w, h = self.BOX
        if img[y:y + h, x:x + w].std() < 5:
            return np.empty((0, 15))
        return np.array([[x, y, w, h, *[0] * 10, 0.9]], dtype=np.float32)

    def embed(self, img, face):
        x, y, w, h = self.BOX
        return img[y:y + h, x:x + w].astype(np.float32).ravel() - 127


def test_attacks_keep_shape():
    img = np.random.default_rng(0).integers(0, 255, (50, 70, 3), dtype=np.uint8)
    for attack in attacks.ATTACKS.values():
        assert attack(img).shape == img.shape


def test_box_resists_everything(tmp_path):
    img = np.full((150, 150, 3), 127, np.uint8)
    img[40:100, 40:100] = np.random.default_rng(1).integers(0, 255, (60, 60, 3), dtype=np.uint8)
    cv2.imwrite(str(tmp_path / "a.png"), img)
    stats = attacks.evaluate([tmp_path / "a.png"], FakeFaces(img), methods=("box", "pixelate"))
    assert stats["box"]["none"]["faces"] == 1
    assert attacks.worst(stats, "box") == 0
    assert stats["box"]["sharpen"]["redetected"] == 0
    assert stats["pixelate"]["none"]["mean_cos"] > stats["box"]["none"]["mean_cos"]


def test_clear_control_is_reidentified(tmp_path):
    img = np.full((150, 150, 3), 127, np.uint8)
    img[40:100, 40:100] = np.random.default_rng(3).integers(0, 255, (60, 60, 3), dtype=np.uint8)
    cv2.imwrite(str(tmp_path / "a.png"), img)
    stats = attacks.evaluate([tmp_path / "a.png"], FakeFaces(img), methods=("clear",))
    assert stats["clear"]["none"]["reidentified_rate"] == 1.0


def test_cli_fails_when_required_method_leaks(tmp_path, monkeypatch):
    img = np.full((150, 150, 3), 127, np.uint8)
    img[40:100, 40:100] = np.random.default_rng(2).integers(0, 255, (60, 60, 3), dtype=np.uint8)
    cv2.imwrite(str(tmp_path / "a.png"), img)
    monkeypatch.setattr(attacks, "Faces", lambda _: FakeFaces(img))
    monkeypatch.setattr(attacks, "REID_THRESHOLD", -1.0)  # tout « réidentifie »
    out = tmp_path / "r.json"
    assert attacks.main([str(tmp_path), "-o", str(out), "--require", "box"]) == 1
    assert out.is_file()
