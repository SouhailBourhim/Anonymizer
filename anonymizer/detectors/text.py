"""Texte sensible : règles regex validées (EF2). Le moteur OCR est injecté (PaddleOCR au sprint 3)."""

import re
from collections.abc import Callable

import numpy as np

from . import Detection

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Mobile/fixe marocain : 0X XX XX XX XX ou +212 X XX XX XX XX
PHONE_MA = re.compile(r"(?<![\w+])(?:\+212[\s.-]?|0)[5-7](?:[\s.-]?\d){8}(?!\d)")
# CIN marocaine : 1 ou 2 lettres puis 5 à 6 chiffres
CIN = re.compile(r"\b[A-Z]{1,2}\d{5,6}\b")
IBAN_CANDIDATE = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){10,32}\b")


def iban_valid(s: str) -> bool:
    s = s.replace(" ", "").upper()
    if not 15 <= len(s) <= 34 or not s.isalnum():
        return False
    digits = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(digits) % 97 == 1


def find_sensitive(text: str) -> list[tuple[str, str]]:
    hits = [
        (label, m.group())
        for label, rx in (("email", EMAIL), ("phone", PHONE_MA), ("cin", CIN))
        for m in rx.finditer(text)
    ]
    for m in IBAN_CANDIDATE.finditer(text):
        compact = m.group().replace(" ", "")
        # Le candidat peut avaler un mot en majuscules qui suit : on garde le plus long préfixe valide.
        for n in range(len(compact), 14, -1):
            if iban_valid(compact[:n]):
                hits.append(("iban", compact[:n]))
                break
    return hits


OcrEngine = Callable[[np.ndarray], list[tuple[str, tuple[int, int, int, int], float]]]


class OcrTextDetector:
    """Masque toute ligne OCR qui contient une donnée sensible. ocr(img) -> [(texte, boîte, score)]."""

    def __init__(self, ocr: OcrEngine, name: str = "ocr+regex"):
        self._ocr = ocr
        self.name = name

    def detect(self, img: np.ndarray) -> list[Detection]:
        out = []
        for text, box, score in self._ocr(img):
            labels = sorted({label for label, _ in find_sensitive(text)})
            if labels:
                out.append(Detection("text", box, score, self.name, label=",".join(labels)))
        return out
