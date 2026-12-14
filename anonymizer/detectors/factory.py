"""Détecteurs par défaut, partagés par la CLI et le service."""

import logging
from pathlib import Path

from ..models import YUNET, fetch
from .face import HaarFaceDetector, YuNetFaceDetector
from .text import OcrTextDetector, rapid_ocr

log = logging.getLogger(__name__)


def build_detectors(models_dir: Path, policy: dict, ocr: bool = True):
    """Renvoie (détecteurs, vérificateurs). L'OCR sert aux deux : une ligne sensible encore lisible
    après masquage est rattrapée."""
    face = YuNetFaceDetector(fetch(YUNET, models_dir), policy["thresholds"]["face"]["low"])
    detectors, verifiers = [face], [face, HaarFaceDetector()]
    if ocr:
        try:
            text = OcrTextDetector(rapid_ocr(), "rapidocr+regex")
        except ImportError:
            log.warning("OCR non installé (pip install -e '.[ocr]') : texte sensible non détecté")
        else:
            detectors.append(text)
            verifiers.append(text)
    return detectors, verifiers
