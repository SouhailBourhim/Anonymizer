"""Méthodes d'anonymisation (EF3). Chacune modifie la région en place."""

import cv2
import numpy as np


def black_box(roi: np.ndarray) -> None:
    roi[:] = 0


def pixelate(roi: np.ndarray, blocks: int = 8) -> None:
    h, w = roi.shape[:2]
    small = cv2.resize(
        np.ascontiguousarray(roi), (min(blocks, w), min(blocks, h)), interpolation=cv2.INTER_AREA
    )
    roi[:] = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)


def gaussian_blur(roi: np.ndarray) -> None:
    # Noyau à l'échelle de la région + bruit : un flou faible se défait par déconvolution.
    h, w = roi.shape[:2]
    k = max(31, max(h, w) // 2 * 2 + 1)
    blurred = cv2.GaussianBlur(np.ascontiguousarray(roi), (k, k), 0).astype(np.float32)
    noise = np.random.default_rng().normal(0, 8, roi.shape)
    roi[:] = np.clip(blurred + noise, 0, 255).astype(np.uint8)


METHODS = {"box": black_box, "pixelate": pixelate, "blur": gaussian_blur}


def padded_box(box, shape, pad: float) -> tuple[int, int, int, int]:
    """Boîte (x, y, w, h) élargie de `pad` et coupée aux bords -> (x0, y0, x1, y1)."""
    x, y, w, h = box
    px, py = int(w * pad), int(h * pad)
    return max(0, x - px), max(0, y - py), min(shape[1], x + w + px), min(shape[0], y + h + py)


def apply(img: np.ndarray, box, method: str, pad: float = 0.0) -> bool:
    x0, y0, x1, y1 = padded_box(box, img.shape, pad)
    if x1 <= x0 or y1 <= y0:
        return False
    METHODS[method](img[y0:y1, x0:x1])
    return True
