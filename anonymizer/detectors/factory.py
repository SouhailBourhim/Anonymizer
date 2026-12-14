"""Détecteurs par défaut, partagés par la CLI et le service."""

import logging
from pathlib import Path

from ..models import PLATE, YUNET, fetch
from .face import HaarFaceDetector, YuNetFaceDetector
from .plate import YoloPlateDetector
from .text import OcrTextDetector, rapid_ocr, spacy_ner

log = logging.getLogger(__name__)


def build_detectors(models_dir: Path, policy: dict, ocr: bool = True):
    """Renvoie (détecteurs, vérificateurs). L'OCR sert aux deux : une ligne sensible encore lisible
    après masquage est rattrapée."""
    face = YuNetFaceDetector(fetch(YUNET, models_dir), policy["thresholds"]["face"]["low"])
    plate = YoloPlateDetector(fetch(PLATE, models_dir), policy["thresholds"]["plate"]["low"])
    # Plaques : l'OCR (format marocain) sert de second avis indépendant du YOLO.
    detectors, verifiers = [face, plate], [face, HaarFaceDetector(), plate]
    if ocr:
        try:
            ner = spacy_ner()
        except (ImportError, OSError):
            ner = None
            log.warning("NER non installé (pip install -e '.[ner]') : noms de personnes non détectés")
        try:
            text = OcrTextDetector(rapid_ocr(), "rapidocr+regex+ner" if ner else "rapidocr+regex", ner)
        except ImportError:
            log.warning("OCR non installé (pip install -e '.[ocr]') : texte sensible non détecté")
        else:
            detectors.append(text)
            verifiers.append(text)
    return detectors, verifiers
