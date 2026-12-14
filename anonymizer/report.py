"""EF7 : rapport d'audit JSON. Ne contient ni nom de fichier ni texte reconnu, seulement des empreintes."""

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from . import __version__


def sha256(path: Path) -> str:
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _detection(d) -> dict:
    return {
        "category": d.category,
        "label": d.label,
        "box": list(d.box),
        "score": round(d.score, 3),
        "status": d.status,
        "method": d.method,
        "model": d.source,
    }


def build_report(
    *, src, dst, shape, kind, models, policy, detections, caught, residual,
    meta_before, meta_after, duration_ms,
) -> dict:
    all_dets = [*detections, *caught]
    return {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tool": {"name": "anonymizer", "version": __version__},
        "models": models,
        "policy": policy,
        "input": {"sha256": sha256(src), "format": kind, "width": shape[1], "height": shape[0]},
        "output": {"sha256": sha256(dst)},
        "metadata": {"found_in_input": meta_before, "remaining_in_output": meta_after},
        "summary": {
            "by_category": dict(Counter(d.category for d in all_dets if d.status != "ignored")),
            "by_status": dict(Counter(d.status for d in all_dets)),
            "needs_review": any(d.status == "review" for d in detections),
        },
        "verification": {"remasked": len(caught), "residual": len(residual)},
        "detections": [_detection(d) for d in all_dets],
        "duration_ms": round(duration_ms, 1),
    }


def write_report(report: dict, path: Path) -> None:
    Path(path).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
