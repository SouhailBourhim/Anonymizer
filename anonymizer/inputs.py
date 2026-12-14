"""Chargement contrôlé des fichiers entrants : taille, type réel, dimensions (volet DevSecOps)."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

MAGIC = {b"\xff\xd8\xff": "jpeg", b"\x89PNG\r\n\x1a\n": "png", b"PK\x03\x04": "zip"}
EXTENSION = {"jpeg": ".jpg", "png": ".png", "zip": ".zip", "mp4": ".mp4"}
MAX_BYTES = 20 * 2**20
MAX_PIXELS = 8000 * 8000


class InvalidInput(ValueError):
    pass


def sniff(path: Path) -> str | None:
    """Type réel d'après les premiers octets : jpeg | png | zip | mp4 | None. L'extension est ignorée."""
    with Path(path).open("rb") as f:
        head = f.read(12)
    if head[4:8] == b"ftyp":  # MP4/MOV : la signature est à l'octet 4
        return "mp4"
    return next((k for magic, k in MAGIC.items() if head.startswith(magic)), None)


def load_image(path: Path, max_bytes: int = MAX_BYTES, max_pixels: int = MAX_PIXELS):
    """Renvoie (image BGR, 'jpeg'|'png'). Lève InvalidInput sans jamais décoder un fichier douteux."""
    path = Path(path)
    if path.stat().st_size > max_bytes:
        raise InvalidInput(f"fichier trop gros (> {max_bytes // 2**20} Mo)")
    kind = sniff(path)
    if kind not in ("jpeg", "png"):
        raise InvalidInput("type réel non supporté (JPEG ou PNG attendu)")
    with Image.open(path) as im:  # lit seulement l'en-tête
        w, h = im.size
    if w * h > max_pixels:
        raise InvalidInput(f"dimensions trop grandes ({w}x{h})")
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise InvalidInput("décodage impossible")
    return img, kind
