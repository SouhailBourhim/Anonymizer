from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass
class Detection:
    category: str  # face | plate | text
    box: tuple[int, int, int, int]  # x, y, w, h
    score: float
    source: str  # nom + version du modèle
    label: str = ""  # types d'entités pour le texte (email, iban...), jamais le texte lui-même
    status: str = ""  # rempli par le pipeline : masked | review | ignored | remasked
    method: str = ""


class Detector(Protocol):
    name: str

    def detect(self, img: np.ndarray) -> list[Detection]: ...
