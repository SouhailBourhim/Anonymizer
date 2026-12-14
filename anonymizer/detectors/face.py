from pathlib import Path

import cv2
import numpy as np

from . import Detection


class YuNetFaceDetector:
    """Détecteur principal du MVP (OpenCV Zoo). RetinaFace le remplacera au sprint 5."""

    name = "yunet-2023mar"

    def __init__(self, model_path: Path, min_score: float = 0.3):
        if not Path(model_path).is_file():
            raise FileNotFoundError(f"{model_path} absent : lancez `python -m anonymizer.models`")
        self._net = cv2.FaceDetectorYN.create(str(model_path), "", (320, 320), min_score, 0.3, 5000)

    def detect(self, img: np.ndarray) -> list[Detection]:
        h, w = img.shape[:2]
        self._net.setInputSize((w, h))
        _, faces = self._net.detect(img)
        if faces is None:
            return []
        return [
            Detection("face", tuple(round(v) for v in f[:4]), float(f[-1]), self.name)
            for f in faces
        ]


class HaarFaceDetector:
    """Second avis indépendant pour la vérification croisée (livré avec OpenCV, rien à télécharger)."""

    name = "haar-frontalface-default"

    def __init__(self):
        self._cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )

    def detect(self, img: np.ndarray) -> list[Detection]:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        boxes = self._cascade.detectMultiScale(gray, 1.1, 5, minSize=(16, 16))
        return [Detection("face", tuple(int(v) for v in b), 1.0, self.name) for b in boxes]
