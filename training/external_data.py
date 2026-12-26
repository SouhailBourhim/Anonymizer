"""Convertit des jeux synthétiques publics, déjà annotés, au format de `anonymize-eval`.

python training/external_data.py faces  BRUT/faces  data/ext    # Face Synthetics (Microsoft, R-UDA)
python training/external_data.py plates BRUT/plates data/ext    # plaques marocaines générées
python training/external_data.py plates-train BRUT/plates-all data/plates_ma   # pour train_plates.py
python training/external_data.py photos BRUT/plates-photos data/ext          # vraies photos (CC BY 4.0)
python training/external_data.py invoices BRUT/fatura data/ext  # factures FATURA (CC BY 4.0)
python training/external_data.py mrz BRUT/docxpand data/ext     # MRZ de DocXPand (CC BY-NC-SA)

Mesurer avec `--classes face,plate,text,email,telephone,nom,adresse,mrz` : le type
de champ remplace « text », pour voir lequel est manqué.

Aucune image n'est redistribuée ici : les licences (recherche non commerciale) ne le permettent
pas toutes. Sources et conditions : docs/jeux-externes.md.
"""

import json
import random
import re
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

CLASSES = ["face", "plate", "text", "email", "telephone", "nom", "adresse", "mrz"]
# Classes de segmentation Face Synthetics formant le visage visible (sans oreilles, cou, cheveux).
FACE_PARTS = [1, 2, 3, 4, 5, 6, 9, 10, 11, 14]
NOSE = 2


def face_boxes(seg: np.ndarray, min_px: int = 400) -> list[tuple[int, int, int, int]]:
    """Une boîte par visage : région du visage contenant un nez (écarte les mains, classées « peau »)."""
    mask = np.isin(seg, FACE_PARTS).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    noses = set(np.unique(labels[seg == NOSE])) - {0}
    return [tuple(int(v) for v in stats[i][:4]) for i in range(1, n) if i in noses and stats[i][4] >= min_px]


def write(root: Path, name: str, img: np.ndarray, boxes: list[tuple[str, tuple]]) -> None:
    (root / "images").mkdir(parents=True, exist_ok=True)
    (root / "labels").mkdir(exist_ok=True)
    h, w = img.shape[:2]
    cv2.imwrite(str(root / "images" / f"{name}.png"), img)
    (root / "labels" / f"{name}.txt").write_text("".join(
        f"{CLASSES.index(c)} {(x + bw / 2) / w:.6f} {(y + bh / 2) / h:.6f} {bw / w:.6f} {bh / h:.6f}\n"
        for c, (x, y, bw, bh) in boxes), encoding="utf-8")


def faces(raw: Path, out: Path) -> None:
    """Les mêmes visages à trois tailles : tels quels (512 px), puis en mosaïques de 192 et 96 px.
    Seulement les 160 derniers du lot de 1000 : les autres ont servi à régler la marge."""
    ids = sorted(p.stem for p in raw.rglob("*.png") if not p.stem.endswith("_seg"))[840:1000]
    root = next(raw.rglob(f"{ids[0]}.png")).parent
    data = [(cv2.imread(str(root / f"{i}.png")),
             face_boxes(cv2.imread(str(root / f"{i}_seg.png"), cv2.IMREAD_GRAYSCALE))) for i in ids]
    for i, (img, boxes) in zip(ids, data, strict=True):
        write(out / "faces-grands", i, img, [("face", b) for b in boxes])
    for split, grid, tile in (("faces-moyens", 4, 192), ("faces-petits", 8, 96)):
        per = grid * grid
        for k in range(len(data) // per):
            canvas, boxes = np.zeros((grid * tile, grid * tile, 3), np.uint8), []
            for j, (img, bs) in enumerate(data[k * per: (k + 1) * per]):
                s, ox, oy = tile / img.shape[1], (j % grid) * tile, (j // grid) * tile
                canvas[oy:oy + tile, ox:ox + tile] = cv2.resize(img, (tile, tile), interpolation=cv2.INTER_AREA)
                # Sous 10 px de haut, un visage d'arrière-plan n'est plus identifiable : non compté.
                boxes += [("face", (ox + x * s, oy + y * s, w * s, h * s)) for x, y, w, h in bs if h * s >= 10]
            write(out / split, f"mosaique_{k:02d}", canvas, boxes)


def plates(raw: Path, out: Path) -> None:
    """Annotation d'origine : « Plate,ymin,xmin,ymax,xmax,H,W »."""
    for p in sorted((raw / "imgs").glob("*.png")):
        boxes = []
        for line in (raw / "anns" / f"{p.stem}.txt").read_text().splitlines():
            y0, x0, y1, x1 = (int(v) for v in line.split(",")[1:5])
            boxes.append(("plate", (x0, y0, x1 - x0, y1 - y0)))
        write(out / "plaques-ma", p.stem, cv2.imread(str(p)), boxes)


def plates_train(raw: Path, out: Path) -> None:
    """Jeu d'entraînement Ultralytics (classe unique). Validation = les 200 plaques de réglage (graine 0),
    test = les 200 plaques de mesure (graine 1) : aucune des deux ne sert à entraîner."""
    names = sorted(p.stem for p in (raw / "imgs").glob("*.png"))
    val = set(random.Random(0).sample(names, 200))
    test = set(random.Random(1).sample([n for n in names if n not in val], 200))
    for n in names:
        split = "val" if n in val else "test" if n in test else "train"
        for sub in ("images", "labels"):
            (out / sub / split).mkdir(parents=True, exist_ok=True)
        shutil.copy(raw / "imgs" / f"{n}.png", out / "images" / split)
        rows = []
        for line in (raw / "anns" / f"{n}.txt").read_text().splitlines():
            y0, x0, y1, x1, h, w = (int(v) for v in line.split(",")[1:7])
            rows.append(f"0 {(x0 + x1) / 2 / w:.6f} {(y0 + y1) / 2 / h:.6f} {(x1 - x0) / w:.6f} {(y1 - y0) / h:.6f}\n")
        (out / "labels" / split / f"{n}.txt").write_text("".join(rows))
    (out / "data.yaml").write_text(
        f"path: {out.resolve().as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\nnames: [plate]\n",
        encoding="utf-8")


def photos(raw: Path, out: Path) -> None:
    """Vraies photos (partie « test » au format COCO, décompressée) : 300 images tirées au sort."""
    coco = json.loads((raw / "_annotations.coco.json").read_text(encoding="utf-8"))
    for im in random.Random(0).sample(coco["images"], 300):
        name = Path(im["file_name"]).name
        boxes = [("plate", a["bbox"]) for a in coco["annotations"] if a["image_id"] == im["id"]]
        write(out / "plaques-photos", Path(name).stem, cv2.imread(str(raw / name)), boxes)


def line_boxes(lines: list[str], x0: float, y0: float, w: float, h: float):
    """FATURA annote des blocs : on les redécoupe en lignes, largeur au prorata du texte (Arial)."""
    from PIL import ImageFont

    font = ImageFont.truetype("arial.ttf", 20)
    widths = [font.getlength(t) for t in lines]
    for i, (t, tw) in enumerate(zip(lines, widths, strict=True)):
        yield t, (x0, y0 + i * h / len(lines), w * tw / max(widths), h / len(lines))


def invoices(raw: Path, out: Path) -> None:
    """Coordonnées de personnes dans les blocs client, livraison et vendeur (y depuis le bas)."""
    for p in sorted(raw.glob("*.json")):
        img, boxes = cv2.imread(str(p.with_suffix(".jpg"))), []
        for key, v in json.loads(p.read_text(encoding="utf-8")).items():
            if key not in {"BUYER", "BILL_TO", "SEND_TO", "SELLER_ADDRESS", "SELLER_EMAIL"} or not v:
                continue
            (xa, ya), (xb, yb) = v["bbox"]
            lines = [t for t in v["text"].split("\n") if t.strip()]
            top = img.shape[0] - max(ya, yb)
            named = False
            for t, box in line_boxes(lines, min(xa, xb), top, abs(xb - xa), abs(yb - ya)):
                if "@" in t:
                    kind = "email"
                elif re.match(r"(?i)tel", t):
                    kind = "telephone"
                elif re.match(r"(?i)site|https?:|(bill|ship)_?\s?to\s*:?\s*$|gstin", t):
                    continue
                elif key in {"BUYER", "BILL_TO", "SEND_TO"} and not named:
                    kind, named = "nom", True
                else:
                    kind = "adresse"
                boxes.append((kind, box))
        write(out / "factures", p.stem, img, boxes)


def mrz(raw: Path, out: Path) -> None:
    """Zones lisibles par machine de DocXPand (chaînes valides), rendues ici : les photos annotées du
    jeu pèsent 17 Go. La police n'est pas OCR-B : mesure la règle et l'OCR, pas une photo réelle."""
    from PIL import Image, ImageDraw, ImageFont

    docs = json.loads((raw / "DocXPand-25k_test.json").read_text(encoding="utf-8"))["documents"]
    values = [f["mrz"]["value"] for d in docs for f in d["annotations"][0]["fields"].values() if f.get("mrz")]
    for i, lines in enumerate(values[:: len(values) // 100][:100]):
        img = Image.new("RGB", (1000, 320), (236, 240, 244))
        d, boxes = ImageDraw.Draw(img), []
        d.text((30, 30), "Document valable dix ans", font=ImageFont.truetype("arial.ttf", 26), fill=(40, 40, 40))
        font = ImageFont.truetype("consola.ttf", 34)
        for k, t in enumerate(lines):
            x0, y0, x1, y1 = d.textbbox((30, 130 + 55 * k), t, font=font)
            d.text((30, 130 + 55 * k), t, font=font, fill=(20, 20, 20))
            boxes.append(("mrz", (x0, y0, x1 - x0, y1 - y0)))
        write(out / "mrz", f"{i:03d}", np.array(img)[:, :, ::-1], boxes)


if __name__ == "__main__":
    {"faces": faces, "plates": plates, "plates-train": plates_train, "photos": photos, "invoices": invoices, "mrz": mrz}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
