"""Plaques d'immatriculation (EF2) : YOLOv11n fine-tuné sur plaques, exporté en ONNX, lancé par
onnxruntime (OpenCV DNN ne lit pas cet export à formes dynamiques). Sortie Ultralytics :
[1, 5, N] = (cx, cy, l, h, score)."""

from pathlib import Path

import cv2
import numpy as np

from . import Detection

SIZE = 640
NMS_IOU = 0.45


def letterbox(img: np.ndarray, size: int = SIZE):
    """Redimensionne sans déformer et complète en gris ; renvoie (blob, échelle, décalage x, y)."""
    h, w = img.shape[:2]
    r = min(size / h, size / w)
    nh, nw = round(h * r), round(w * r)
    canvas = np.full((size, size, 3), 114, np.uint8)
    dx, dy = (size - nw) // 2, (size - nh) // 2
    canvas[dy : dy + nh, dx : dx + nw] = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    blob = cv2.dnn.blobFromImage(canvas, 1 / 255.0, swapRB=True)
    return blob, r, dx, dy


def decode(out: np.ndarray, r: float, dx: int, dy: int, min_score: float):
    """Sortie brute -> [(x, y, l, h), score] dans le repère de l'image d'origine, avant NMS."""
    pred = out[0].T  # [5, N] -> [N, 5]
    pred = pred[pred[:, 4] >= min_score]
    boxes = [
        [(cx - bw / 2 - dx) / r, (cy - bh / 2 - dy) / r, bw / r, bh / r]
        for cx, cy, bw, bh in pred[:, :4]
    ]
    return boxes, pred[:, 4].tolist()


def tiles(h: int, w: int, size: int, overlap: float = 0.2):
    """Fenêtres (x, y, l, h) qui couvrent l'image avec recouvrement."""
    step = int(size * (1 - overlap))
    xs = list(range(0, max(w - size, 0) + 1, step)) or [0]
    ys = list(range(0, max(h - size, 0) + 1, step)) or [0]
    if xs[-1] + size < w:
        xs.append(w - size)
    if ys[-1] + size < h:
        ys.append(h - size)
    return [(x, y, min(size, w), min(size, h)) for y in ys for x in xs]


class YoloPlateDetector:
    """Les petites plaques disparaissent quand une grande image est réduite à 640 px : au-delà de
    2 x 640, on passe aussi l'image par tuiles de 1280 px, puis on fusionne (NMS)."""

    name = "yolov11n-plate-morsetechlab"
    TILE = 2 * SIZE

    def __init__(self, model_path: Path, min_score: float = 0.3, name: str = name):
        self.name = name
        if not Path(model_path).is_file():
            raise FileNotFoundError(f"{model_path} absent : lancez `python -m anonymizer.models`")
        import onnxruntime as ort  # import tardif : seul ce détecteur en a besoin

        self._session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        self._input = self._session.get_inputs()[0].name
        self.min_score = min_score

    def _run(self, img: np.ndarray, ox: int = 0, oy: int = 0):
        blob, r, dx, dy = letterbox(img)
        out = self._session.run(None, {self._input: blob})[0]
        boxes, scores = decode(out, r, dx, dy, self.min_score)
        return [[x + ox, y + oy, bw, bh] for x, y, bw, bh in boxes], scores

    def detect(self, img: np.ndarray) -> list[Detection]:
        h, w = img.shape[:2]
        boxes, scores = self._run(img)
        # Second regard sans le bruit du capteur : le modèle seul rate les plaques sur image granuleuse.
        b, s = self._run(cv2.medianBlur(img, 5))
        boxes += b
        scores += s
        if max(h, w) > self.TILE:
            for x, y, tw, th in tiles(h, w, self.TILE):
                b, s = self._run(img[y : y + th, x : x + tw], x, y)
                boxes += b
                scores += s
        keep = cv2.dnn.NMSBoxes(boxes, scores, self.min_score, NMS_IOU) if boxes else []
        return [
            Detection("plate", tuple(round(v) for v in boxes[i]), float(scores[i]), self.name)
            for i in np.array(keep).flatten()
        ]
