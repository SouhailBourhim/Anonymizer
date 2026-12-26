"""Tests d'attaque sur les sorties : un masque doit résister à un attaquant, pas seulement à l'œil.

Pour chaque visage d'un jeu d'images réelles et chaque méthode (box, pixelate, blur) :
- redétection : YuNet retrouve-t-il un visage à cet endroit, avant et après attaque ?
- réidentification : SFace rapproche-t-il le visage masqué (puis attaqué) de l'original ?
  Seuil cosinus 0,363 (celui publié avec SFace) ; les repères faciaux de l'original sont donnés
  à l'attaquant : c'est le cas le plus favorable pour lui, donc une borne prudente.
Attaques : renforcement de netteté (contre le flou) et lissage bicubique (contre la pixellisation).

    anonymize-attack data/faces/ -o metrics/robustness.json
"""

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from .inputs import load_image
from .methods import METHODS, padded_box
from .models import MODELS_DIR, SFACE, YUNET, fetch
from .policy import DEFAULT
from .video import iou

REID_THRESHOLD = 0.363  # cosinus, SFace (OpenCV Zoo)
FACE_MIN_SCORE = 0.6


def sharpen(img: np.ndarray) -> np.ndarray:
    """Masque flou inverse, fort : ce qu'on tente d'abord contre un flou gaussien."""
    soft = cv2.GaussianBlur(img, (0, 0), 3)
    return cv2.addWeighted(img, 2.5, soft, -1.5, 0)


def smooth(img: np.ndarray) -> np.ndarray:
    """Lissage des blocs : la dépixellisation la plus simple (les blocs redeviennent des dégradés)."""
    h, w = img.shape[:2]
    small = cv2.resize(img, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


ATTACKS = {"none": lambda img: img, "sharpen": sharpen, "smooth": smooth}


def _light_blur(roi: np.ndarray) -> None:
    roi[:] = cv2.GaussianBlur(np.ascontiguousarray(roi), (9, 9), 0)


# Témoins : prouvent que le test sait voir une fuite (un visage en clair doit être réidentifié).
CONTROLS = {"clear": lambda roi: None, "light-blur": _light_blur}


class Faces:
    """YuNet (lignes de 15 valeurs : boîte, 5 repères, score) + SFace."""

    def __init__(self, models_dir: Path = MODELS_DIR):
        self.det = cv2.FaceDetectorYN.create(str(fetch(YUNET, models_dir)), "", (320, 320), 0.3)
        self.rec = cv2.FaceRecognizerSF.create(str(fetch(SFACE, models_dir)), "")

    def detect(self, img: np.ndarray) -> np.ndarray:
        self.det.setInputSize((img.shape[1], img.shape[0]))
        faces = self.det.detect(img)[1]
        return faces if faces is not None else np.empty((0, 15))

    def embed(self, img: np.ndarray, face: np.ndarray) -> np.ndarray:
        return self.rec.feature(self.rec.alignCrop(img, face))


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a.ravel(), b.ravel()
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def evaluate(images: list[Path], faces, methods=(*METHODS, *CONTROLS), pad: float = DEFAULT["padding"]["face"]) -> dict:
    masks = {**METHODS, **CONTROLS}
    stats = {m: {a: {"faces": 0, "redetected": 0, "reidentified": 0, "cos": []} for a in ATTACKS}
             for m in methods}
    for path in images:
        img, _ = load_image(path)
        truth = [f for f in faces.detect(img) if f[-1] >= FACE_MIN_SCORE]
        if not truth:
            continue
        refs = [faces.embed(img, f) for f in truth]
        for method in methods:
            masked = img.copy()
            for f in truth:
                x0, y0, x1, y1 = padded_box(tuple(int(v) for v in f[:4]), img.shape, pad)
                masks[method](masked[y0:y1, x0:x1])
            for name, attack in ATTACKS.items():
                out = np.ascontiguousarray(attack(masked))
                found = [tuple(g[:4]) for g in faces.detect(out)]
                s = stats[method][name]
                for f, ref in zip(truth, refs, strict=True):
                    s["faces"] += 1
                    s["redetected"] += any(iou(tuple(f[:4]), g) >= 0.3 for g in found)
                    c = cosine(ref, faces.embed(out, f))
                    s["cos"].append(c)
                    s["reidentified"] += c >= REID_THRESHOLD
    for per_attack in stats.values():
        for s in per_attack.values():
            cos = s.pop("cos")
            s["mean_cos"] = round(float(np.mean(cos)), 3) if cos else None
            for k in ("redetected", "reidentified"):
                s[f"{k}_rate"] = round(s[k] / s["faces"], 3) if s["faces"] else None
    return stats


def worst(stats: dict, method: str) -> float:
    """Pire taux de réidentification d'une méthode, toutes attaques confondues."""
    return max((s["reidentified_rate"] or 0.0) for s in stats[method].values())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="anonymize-attack", description=__doc__.splitlines()[0])
    ap.add_argument("images", type=Path, help="dossier d'images contenant des visages")
    ap.add_argument("-o", "--output", type=Path, default=Path("metrics/robustness.json"))
    ap.add_argument("--models", type=Path, default=MODELS_DIR)
    ap.add_argument("--require", default="box", help="méthodes qui doivent résister (0 réidentification)")
    args = ap.parse_args(argv)

    images = sorted(p for p in args.images.rglob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    stats = evaluate(images, Faces(args.models))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(json.dumps({m: {a: s["reidentified_rate"] for a, s in v.items()} for m, v in stats.items()}))
    leaks = [m for m in args.require.split(",") if m and worst(stats, m) > 0]
    if leaks:
        print(f"ÉCHEC : réidentification possible avec {', '.join(leaks)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
