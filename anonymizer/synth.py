"""Jeu d'évaluation synthétique, reproductible, sans donnée personnelle réelle.

python -m anonymizer.synth data/synth --n 30 --seed 0

Plaques (format marocain) et lignes de texte sensible (email, téléphone, CIN, IBAN) annotées au
format YOLO (classes face,plate,text), plus des lignes neutres non annotées qui mesurent le
sur-masquage. Les visages ne peuvent pas être synthétisés ici : ils viennent du jeu réel (DVC).

shortcut: rendu OpenCV (polices Hershey, fonds unis bruités), bien plus facile que des photos ;
le rappel mesuré ici est un garde-fou de non-régression, pas la mesure finale.
"""

import argparse
import random
from pathlib import Path

import cv2
import numpy as np

CLASSES = ["face", "plate", "text"]
FONT = cv2.FONT_HERSHEY_SIMPLEX
NEUTRAL = ["Rapport mensuel", "Reunion budget mardi", "Salle B2", "Total 1250 DH",
           "Livraison prevue", "Page 3 sur 7", "Version 2.1", "Merci de votre visite"]
FIRST = ["amine", "salma", "youssef", "khadija", "omar", "nadia", "karim", "laila"]
LAST = ["BENNANI", "EL AMRANI", "TAZI", "ALAOUI", "BERRADA", "CHRAIBI", "IDRISSI", "FASSI"]
STREETS = ["Ibn Sina", "Mohammed V", "Al Massira", "Hassan II", "Riad", "Zerktouni"]


def _iban(rng: random.Random) -> str:
    # IBAN marocain fictif mais valide (clé mod 97 calculée) : MA + clé + 24 chiffres.
    bban = "".join(str(rng.randint(0, 9)) for _ in range(24))
    digits = "".join(str(int(c, 36)) for c in bban + "MA00")
    key = 98 - int(digits) % 97
    return f"MA{key:02d}{bban}"


def sensitive_line(rng: random.Random) -> str:
    kind = rng.choice(["email", "phone", "cin", "iban", "nom", "adresse"])
    if kind == "email":
        return f"Contact: {rng.choice(FIRST)}.{rng.randint(1, 99)}@exemple.ma"
    if kind == "phone":
        digits = f"0{rng.choice('67')}{rng.randint(10_000_000, 99_999_999)}"
        return "Tel: " + " ".join([digits[:2], digits[2:4], digits[4:6], digits[6:8], digits[8:]])
    if kind == "cin":
        return f"CIN {rng.choice(['AB', 'BE', 'K', 'J'])}{rng.randint(10_000, 999_999)}"
    if kind == "nom":  # en capitales, comme sur une pièce d'identité : le NER seul les rate
        return f"Nom : {rng.choice(LAST)} {rng.choice(FIRST).upper()}"
    if kind == "adresse":
        return f"{rng.randint(1, 250)}, {rng.choice(['rue', 'avenue', 'Hay', 'Bd'])} {rng.choice(STREETS)}"
    return f"IBAN {_iban(rng)}"


def plate_text(rng: random.Random) -> str:
    if rng.random() < 0.15:
        return f"WW {rng.randint(100_000, 999_999)}"
    return f"{rng.randint(1, 99_999)} | {rng.choice('ABDHWT')} | {rng.randint(1, 89)}"


def _free(box, taken) -> bool:
    x, y, w, h = box
    return all(x + w + 8 < a or a + c + 8 < x or y + h + 8 < b or b + d + 8 < y for a, b, c, d in taken)


def render(rng: random.Random, w: int = 800, h: int = 600):
    """Renvoie (image BGR, [(classe, (x, y, l, h))])."""
    base = np.array([rng.randint(60, 230) for _ in range(3)], np.uint8)
    img = np.empty((h, w, 3), np.uint8)
    img[:] = base
    img = cv2.add(img, np.random.default_rng(rng.randint(0, 2**31)).integers(0, 18, img.shape, np.uint8))
    labels, taken = [], []

    def place(bw, bh):
        for _ in range(50):
            box = (rng.randint(5, w - bw - 5), rng.randint(5, h - bh - 5), bw, bh)
            if bw < w - 10 and bh < h - 10 and _free(box, taken):
                taken.append(box)
                return box
        return None

    for _ in range(rng.randint(0, 2)):  # plaques
        text, scale = plate_text(rng), rng.uniform(0.6, 1.1)
        (tw, th), _ = cv2.getTextSize(text, FONT, scale, 2)
        box = place(tw + 24, th + 22)
        if box:
            x, y, bw, bh = box
            cv2.rectangle(img, (x, y), (x + bw, y + bh), (250, 250, 250), -1)
            cv2.rectangle(img, (x, y), (x + bw, y + bh), (20, 20, 20), 2)
            cv2.putText(img, text, (x + 12, y + bh - 11), FONT, scale, (15, 15, 15), 2, cv2.LINE_AA)
            labels.append(("plate", box))

    lines = [(sensitive_line(rng), True) for _ in range(rng.randint(1, 3))]
    lines += [(rng.choice(NEUTRAL), False) for _ in range(rng.randint(1, 2))]
    rng.shuffle(lines)
    dark = int(base.mean()) > 128
    for text, sensitive in lines:
        scale = rng.uniform(0.6, 1.0)
        (tw, th), baseline = cv2.getTextSize(text, FONT, scale, 2)
        box = place(tw + 6, th + baseline + 6)
        if box:
            x, y, bw, bh = box
            color = (20, 20, 20) if dark else (240, 240, 240)
            cv2.putText(img, text, (x + 3, y + th + 3), FONT, scale, color, 2, cv2.LINE_AA)
            if sensitive:  # boîte serrée sur les glyphes (jambages compris), comme un annotateur
                labels.append(("text", (x + 3, y + 3, tw, th + baseline)))
    if rng.random() < 0.3:
        img = cv2.GaussianBlur(img, (3, 3), 0)
    return img, labels


def write_dataset(root: Path, n: int, seed: int) -> None:
    # Aléa graine fixe pour un jeu reproductible : aucun usage de sécurité.
    rng = random.Random(seed)  # nosec B311
    (root / "images").mkdir(parents=True, exist_ok=True)
    (root / "labels").mkdir(parents=True, exist_ok=True)
    for i in range(n):
        img, labels = render(rng)
        h, w = img.shape[:2]
        cv2.imwrite(str(root / "images" / f"{i:04d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        rows = [f"{CLASSES.index(c)} {(x + bw / 2) / w:.6f} {(y + bh / 2) / h:.6f} {bw / w:.6f} {bh / h:.6f}"
                for c, (x, y, bw, bh) in labels]
        (root / "labels" / f"{i:04d}.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out", type=Path)
    p.add_argument("--n", type=int, default=30)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    write_dataset(a.out, a.n, a.seed)
    print(f"{a.n} images dans {a.out}")
