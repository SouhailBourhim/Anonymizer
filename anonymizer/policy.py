import copy
from pathlib import Path

import yaml

from .methods import METHODS

CATEGORIES = ("face", "plate", "text")
DEFAULT = {
    "thresholds": {c: {"low": 0.3, "high": 0.6} for c in CATEGORIES},
    "methods": {c: "box" for c in CATEGORIES},
    "padding": {"face": 0.4, "plate": 0.25, "text": 0.15},
    "extra_plate_model": None,  # second modèle de plaques (.onnx), en plus de celui par défaut
}


def load_policy(path: Path | None = None) -> dict:
    policy = copy.deepcopy(DEFAULT)
    if path:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        for key in ("thresholds", "methods"):
            policy[key].update(data.get(key, {}))
        pad = data.get("padding", {})
        policy["padding"].update(pad if isinstance(pad, dict) else dict.fromkeys(CATEGORIES, pad))
        policy["extra_plate_model"] = data.get("extra_plate_model")
    for c in CATEGORIES:
        t, m = policy["thresholds"][c], policy["methods"][c]
        if not 0 <= t["low"] <= t["high"] <= 1:
            raise ValueError(f"seuils invalides pour {c} : {t}")
        if m not in METHODS:
            raise ValueError(f"méthode inconnue pour {c} : {m}")
        if not 0 <= policy["padding"][c] <= 1:
            raise ValueError(f"padding de {c} : doit être entre 0 et 1")
    return policy


def status_for(score: float, category: str, policy: dict) -> str:
    t = policy["thresholds"][category]
    return "masked" if score >= t["high"] else "review" if score >= t["low"] else "ignored"
