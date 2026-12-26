"""Mesure du rappel d'anonymisation sur un jeu annoté (objectif du projet : > 98 %).

anonymize-eval DOSSIER [--classes face,plate,text] [--min-recall 0.98] [-o metrics.json]
               [--mlflow EXPÉRIENCE]

DOSSIER/images/*.jpg|png et DOSSIER/labels/<nom>.txt au format YOLO : « classe cx cy l h »
(normalisés 0-1). Une vérité terrain compte comme protégée si au moins `--cover` (90 %) de sa
surface est masquée, quel que soit le détecteur qui l'a masquée : c'est ce qui compte pour la vie
privée. Code de sortie 1 si le rappel global est sous `--min-recall` (porte qualité de la CI).
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from .detectors import Detector
from .inputs import InvalidInput, load_image
from .methods import padded_box
from .models import ALL, MODELS_DIR
from .pipeline import anonymize
from .policy import load_policy


def read_labels(path: Path, classes: list[str], w: int, h: int):
    out = []
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        c, cx, cy, bw, bh = line.split()[:5]
        cx, cy, bw, bh = float(cx) * w, float(cy) * h, float(bw) * w, float(bh) * h
        out.append((classes[int(c)], (round(cx - bw / 2), round(cy - bh / 2), round(bw), round(bh))))
    return out


def coverage(mask: np.ndarray, box) -> float:
    x0, y0, x1, y1 = padded_box(box, mask.shape, 0.0)
    return float(mask[y0:y1, x0:x1].mean()) if x1 > x0 and y1 > y0 else 1.0


def evaluate(root: Path, detectors: list[Detector], verifiers: list[Detector], policy: dict,
             classes: list[str], cover: float = 0.9) -> dict:
    total, protected = Counter(), Counter()
    masked_px = gt_px = over_px = 0
    misses = []
    images = sorted(p for p in (root / "images").iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    for img_path in images:
        try:
            img, _ = load_image(img_path)
        except InvalidInput:
            continue
        _, detections, caught, _ = anonymize(img, detectors, verifiers, policy)
        h, w = img.shape[:2]
        mask = np.zeros((h, w), bool)
        for d in [*detections, *caught]:
            if d.status != "ignored":
                x0, y0, x1, y1 = padded_box(d.box, mask.shape, policy["padding"][d.category])
                mask[y0:y1, x0:x1] = True
        gt_mask = np.zeros((h, w), bool)
        for category, box in read_labels(root / "labels" / f"{img_path.stem}.txt", classes, w, h):
            total[category] += 1
            x0, y0, x1, y1 = padded_box(box, mask.shape, 0.0)
            gt_mask[y0:y1, x0:x1] = True
            if coverage(mask, box) >= cover:
                protected[category] += 1
            else:
                misses.append({"image": img_path.name, "category": category, "box": list(box)})
        masked_px += int(mask.sum())
        gt_px += int(gt_mask.sum())
        over_px += int((mask & ~gt_mask).sum())
    n, ok = sum(total.values()), sum(protected.values())
    return {
        "images": len(images),
        "cover_threshold": cover,
        "recall": round(ok / n, 4) if n else None,
        "by_category": {c: {"n": total[c], "protected": protected[c],
                            "recall": round(protected[c] / total[c], 4)} for c in sorted(total)},
        # Part de la surface masquée hors vérité terrain : coût en utilité (faux positifs).
        "over_masking": round(over_px / masked_px, 4) if masked_px else 0.0,
        "misses": misses,
    }


def dataset_fingerprint(root: Path) -> str:
    """Empreinte du jeu (noms et contenus) : relie une mesure à la version exacte des données."""
    h = hashlib.sha256()
    for f in sorted(p for p in root.rglob("*") if p.is_file()):
        h.update(f.relative_to(root).as_posix().encode())
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def log_mlflow(experiment: str, metrics: dict, policy: dict, dataset: Path, report: Path) -> None:
    """Suivi des évaluations (MLOps) : paramètres, empreintes des modèles et du jeu, métriques."""
    import os

    import mlflow  # extra `mlops`

    # Base SQLite locale par défaut (MLflow n'accepte plus le dossier ./mlruns) ; un serveur MLflow
    # partagé se configure avec MLFLOW_TRACKING_URI.
    if not os.environ.get("MLFLOW_TRACKING_URI"):
        mlflow.set_tracking_uri("sqlite:///mlflow.db")
    mlflow.set_experiment(experiment)
    with mlflow.start_run():
        mlflow.log_params({
            "dataset": dataset.name, "dataset_sha256": dataset_fingerprint(dataset),
            "cover": metrics["cover_threshold"],
            **{f"padding_{c}": v for c, v in policy["padding"].items()},
            **{f"{c}_{k}": v for c, t in policy["thresholds"].items() for k, v in t.items()},
            **{f"method_{c}": m for c, m in policy["methods"].items()},
            **{f"model_{spec['file']}": spec["sha256"][:16] for spec in ALL},
        })
        mlflow.log_metrics({
            "recall": metrics["recall"] or 0.0, "over_masking": metrics["over_masking"],
            "images": metrics["images"],
            **{f"recall_{c}": m["recall"] for c, m in metrics["by_category"].items()},
        })
        mlflow.log_artifact(str(report))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="anonymize-eval", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dataset", type=Path)
    p.add_argument("--classes", default="face,plate,text")
    p.add_argument("--policy", type=Path)
    p.add_argument("--models-dir", type=Path, default=MODELS_DIR)
    p.add_argument("--no-ocr", action="store_true")
    p.add_argument("--cover", type=float, default=0.9)
    p.add_argument("--min-recall", type=float, default=0.98)
    p.add_argument("-o", "--out", type=Path, default=Path("metrics.json"))
    p.add_argument("--mlflow", metavar="EXPÉRIENCE", help="enregistrer la mesure dans MLflow")
    args = p.parse_args(argv)

    from .detectors.factory import build_detectors

    policy = load_policy(args.policy)
    detectors, verifiers = build_detectors(args.models_dir, policy, ocr=not args.no_ocr)
    metrics = evaluate(args.dataset, detectors, verifiers, policy, args.classes.split(","), args.cover)
    text = json.dumps(metrics, indent=2, ensure_ascii=False)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)
    if args.mlflow:
        log_mlflow(args.mlflow, metrics, policy, args.dataset, args.out)
    recall = metrics["recall"]
    if recall is None or recall < args.min_recall:
        print(f"ÉCHEC : rappel {recall} < {args.min_recall}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
