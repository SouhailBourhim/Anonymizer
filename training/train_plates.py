"""Fine-tuning du détecteur de plaques sur des plaques marocaines (à lancer sur une machine avec GPU).

    pip install "ultralytics>=8.3"          # AGPL-3.0, hors dépendances du service
    python training/train_plates.py data/plates_ma/data.yaml --epochs 100

data.yaml au format Ultralytics, une seule classe `plate`. Un jeu d'images réelles reste hors Git :
il est versionné avec DVC sur un remote privé.

Attention à l'oubli : entraîné sur les seules plaques générées, le modèle passe de 98,4 % à 61,2 %
sur des photos (docs/jeux-externes.md). L'ajouter au modèle par défaut (`extra_plate_model` dans la
politique), ne pas le remplacer, sauf si le jeu contient aussi des photos variées.

Le script part des poids publics (morsetechlab, YOLOv11n), entraîne, exporte en ONNX et affiche
l'entrée PLATE à coller dans anonymizer/models.py. Mesurer ensuite le rappel sur le jeu de test
avec `anonymize-eval` avant de changer le modèle par défaut.
"""

import argparse
import hashlib
from pathlib import Path

# Poids de départ conseillés (déjà spécialisés plaques), à télécharger puis passer avec --base :
BASE = ("https://huggingface.co/morsetechlab/yolov11-license-plate-detection/resolve/"
        "251a30d7daedca065f56e04b0af04052c907c68f/license-plate-finetune-v1n.pt")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("data", type=Path, help="data.yaml Ultralytics (classe unique : plate)")
    p.add_argument("--base", default="yolo11n.pt", help=f"poids de départ (.pt) ; conseillé : {BASE}")
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--name", default="plates-ma")
    args = p.parse_args()

    from ultralytics import YOLO

    model = YOLO(args.base)
    model.train(data=str(args.data), epochs=args.epochs, imgsz=args.imgsz, name=args.name,
                # Rappel avant tout : on ne retourne pas les images (le texte d'une plaque n'est
                # pas symétrique) mais on varie lumière, échelle et flou de mouvement.
                fliplr=0.0, hsv_v=0.5, scale=0.6, degrees=5)
    metrics = model.val(data=str(args.data), split="test")
    print(f"test : rappel {metrics.box.mr:.4f}, précision {metrics.box.mp:.4f}, mAP50 {metrics.box.map50:.4f}")
    onnx = Path(model.export(format="onnx", imgsz=args.imgsz, dynamic=True))
    digest = hashlib.sha256(onnx.read_bytes()).hexdigest()
    print(f'PLATE = {{"file": "{onnx.name}", "url": "<URL du modèle publié>", "sha256": "{digest}"}}')


if __name__ == "__main__":
    main()
