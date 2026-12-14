"""anonymize IMAGE|DOSSIER [-o out] [--policy configs/policy.yaml]  (EF1 : image ou lot)"""

import argparse
import sys
from pathlib import Path

from .detectors.face import HaarFaceDetector, YuNetFaceDetector
from .inputs import InvalidInput
from .models import MODELS_DIR, YUNET, fetch
from .pipeline import process_file
from .policy import load_policy

EXTENSIONS = {".jpg", ".jpeg", ".png"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="anonymize", description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("-o", "--out", type=Path, default=Path("out"))
    p.add_argument("--policy", type=Path, default=None)
    p.add_argument("--models-dir", type=Path, default=MODELS_DIR)
    args = p.parse_args(argv)

    policy = load_policy(args.policy)
    try:
        model = fetch(YUNET, args.models_dir)  # télécharge si absent, vérifie toujours l'empreinte
        face = YuNetFaceDetector(model, policy["thresholds"]["face"]["low"])
    except (OSError, RuntimeError) as e:  # URLError hérite d'OSError
        print(f"modèle indisponible : {e}", file=sys.stderr)
        return 2
    detectors, verifiers = [face], [face, HaarFaceDetector()]

    if args.input.is_dir():
        root = args.input
        files = sorted(f for f in root.rglob("*") if f.suffix.lower() in EXTENSIONS)
    else:
        root, files = args.input.parent, [args.input]

    rejected = residual = review = 0
    for src in files:
        rel = src.relative_to(root)
        dst = args.out / rel.with_name(f"{rel.stem}.anon{rel.suffix.lower()}")
        try:
            r = process_file(src, dst, detectors, verifiers, policy)
        except InvalidInput as e:
            rejected += 1
            print(f"REJETÉ  {rel} : {e}")
            continue
        residual += r["verification"]["residual"]
        review += r["summary"]["needs_review"]
        print(f"OK      {rel} : {r['summary']['by_status'] or 'rien détecté'}")

    print(f"{len(files)} fichier(s), {rejected} rejeté(s), {review} à revoir, résidu {residual}")
    # 3 = une région reste détectée après remasquage : le résultat ne doit pas être diffusé.
    return 3 if residual else 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
