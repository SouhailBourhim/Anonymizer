"""Récupère les poids des modèles (hors Git) et vérifie leur empreinte. Usage : python -m anonymizer.models"""

import hashlib
import sys
import urllib.request
from pathlib import Path

MODELS_DIR = Path("models")
YUNET = {
    "file": "face_detection_yunet_2023mar.onnx",
    "url": "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
    "face_detection_yunet_2023mar.onnx",
    # Empreinte = oid LFS publié par OpenCV Zoo.
    "sha256": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
}

# YOLOv11n fine-tuné plaques (licence AGPL-3.0). Révision Hub figée ; empreinte = oid LFS publié.
PLATE = {
    "file": "license-plate-finetune-v1n.onnx",
    "url": "https://huggingface.co/morsetechlab/yolov11-license-plate-detection/resolve/"
    "251a30d7daedca065f56e04b0af04052c907c68f/license-plate-finetune-v1n.onnx",
    "sha256": "693133a1db97a3ba1e90068986f80afb72c3fcddb681e57181a89a9a3dc351d6",
}
ALL = (YUNET, PLATE)

# Reconnaissance faciale, pour l'évaluation seulement (tests de réidentification) : pas dans l'image.
SFACE = {
    "file": "face_recognition_sface_2021dec.onnx",
    "url": "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/"
    "face_recognition_sface_2021dec.onnx",
    "sha256": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}


def _check(path: Path, spec: dict) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != spec["sha256"]:
        raise RuntimeError(f"empreinte inattendue pour {path} : {digest}")


def fetch(spec: dict = YUNET, dest_dir: Path = MODELS_DIR) -> Path:
    """Télécharge le modèle s'il manque ; dans tous les cas vérifie son empreinte."""
    dest = Path(dest_dir) / spec["file"]
    if dest.is_file():
        _check(dest, spec)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    # URL https constante, jamais fournie par l'utilisateur.
    urllib.request.urlretrieve(spec["url"], tmp)  # nosec B310
    try:
        _check(tmp, spec)
    except RuntimeError:
        tmp.unlink()
        raise
    tmp.replace(dest)
    return dest


if __name__ == "__main__":
    for spec in ALL:
        path = fetch(spec, Path(sys.argv[1]) if len(sys.argv) > 1 else MODELS_DIR)
        print(f"{path} ({hashlib.sha256(path.read_bytes()).hexdigest()})")
