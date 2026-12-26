import time
from pathlib import Path

import numpy as np

from .detectors import Detection, Detector
from .inputs import load_image
from .metadata import save_clean, sensitive_metadata
from .methods import apply, padded_box
from .policy import status_for
from .report import build_report, write_report


def _blacked_out(img, box, share: float = 0.9) -> bool:
    """Une boîte noire ne cache rien : un vérificateur qui la prend pour une plaque n'est pas une fuite.
    Un flou ou une pixellisation ne sont jamais noirs : eux restent contrôlés."""
    x0, y0, x1, y1 = padded_box(box, img.shape, 0.0)
    roi = img[y0:y1, x0:x1]
    return roi.size == 0 or float((roi == 0).all(axis=2).mean()) >= share


def verify(img, verifiers: list[Detector], policy: dict) -> list[Detection]:
    return [
        d
        for v in verifiers
        for d in v.detect(img)
        if d.score >= policy["thresholds"][d.category]["low"] and not _blacked_out(img, d.box)
    ]


def anonymize(img: np.ndarray, detectors: list[Detector], verifiers: list[Detector], policy: dict):
    """Renvoie (image anonymisée, détections, rattrapées par la vérification, résidu final)."""
    out = img.copy()
    detections = [d for det in detectors for d in det.detect(img)]
    for d in detections:
        d.status = status_for(d.score, d.category, policy)
        if d.status != "ignored":  # la zone grise est masquée aussi, puis signalée pour revue
            d.method = policy["methods"][d.category]
            apply(out, d.box, d.method, policy["padding"][d.category])

    # Vérification croisée : ce qu'un détecteur voit encore est recouvert d'une boîte noire.
    caught = verify(out, verifiers, policy)
    for d in caught:
        d.status, d.method = "remasked", "box"
        apply(out, d.box, "box", policy["padding"][d.category])
    residual = verify(out, verifiers, policy) if caught else []
    return out, detections, caught, residual


def process_file(
    src: Path,
    dst: Path,
    detectors: list[Detector],
    verifiers: list[Detector],
    policy: dict,
) -> dict:
    t0 = time.perf_counter()
    img, kind = load_image(src)
    meta_before = sensitive_metadata(src)
    out, detections, caught, residual = anonymize(img, detectors, verifiers, policy)
    dst.parent.mkdir(parents=True, exist_ok=True)
    save_clean(out, dst, kind)
    report = build_report(
        src=src,
        dst=dst,
        shape=img.shape,
        kind=kind,
        models=sorted({d.name for d in [*detectors, *verifiers]}),
        policy=policy,
        detections=detections,
        caught=caught,
        residual=residual,
        meta_before=meta_before,
        meta_after=sensitive_metadata(dst),
        duration_ms=(time.perf_counter() - t0) * 1000,
    )
    write_report(report, dst.with_name(dst.stem.removesuffix(".anon") + ".report.json"))
    return report
