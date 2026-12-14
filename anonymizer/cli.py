"""anonymize IMAGE|VIDEO|DOSSIER [-o out] [--policy configs/policy.yaml] [--pdf]  (EF1, EF4)"""

import argparse
import sys
from pathlib import Path

from .detectors.factory import build_detectors
from .inputs import InvalidInput
from .models import MODELS_DIR
from .pdf import render_pdf
from .pipeline import process_file
from .policy import load_policy
from .video import anonymize_video

EXTENSIONS = {".jpg", ".jpeg", ".png", ".mp4"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="anonymize", description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("-o", "--out", type=Path, default=Path("out"))
    p.add_argument("--policy", type=Path, default=None)
    p.add_argument("--models-dir", type=Path, default=MODELS_DIR)
    p.add_argument("--no-ocr", action="store_true", help="ne pas chercher de texte sensible")
    p.add_argument("--pdf", action="store_true", help="écrire aussi le rapport en PDF")
    args = p.parse_args(argv)

    policy = load_policy(args.policy)
    try:
        # Télécharge le modèle si absent, vérifie toujours son empreinte.
        detectors, verifiers = build_detectors(args.models_dir, policy, ocr=not args.no_ocr)
    except (OSError, RuntimeError) as e:  # URLError hérite d'OSError
        print(f"modèle indisponible : {e}", file=sys.stderr)
        return 2

    if args.input.is_dir():
        root = args.input
        files = sorted(f for f in root.rglob("*") if f.suffix.lower() in EXTENSIONS)
    else:
        root, files = args.input.parent, [args.input]

    rejected = residual = review = 0
    for src in files:
        rel = src.relative_to(root)
        dst = args.out / rel.with_name(f"{rel.stem}.anon{rel.suffix.lower()}")
        process = anonymize_video if src.suffix.lower() == ".mp4" else process_file
        try:
            r = process(src, dst, detectors, verifiers, policy)
        except InvalidInput as e:
            rejected += 1
            print(f"REJETÉ  {rel} : {e}")
            continue
        if args.pdf:
            dst.with_name(f"{rel.stem}.report.pdf").write_bytes(render_pdf(r))
        residual += r["verification"]["residual"]
        review += r["summary"]["needs_review"]
        print(f"OK      {rel} : {r['summary']['by_status'] or 'rien détecté'}")

    print(f"{len(files)} fichier(s), {rejected} rejeté(s), {review} à revoir, résidu {residual}")
    # 3 = une région reste détectée après remasquage : le résultat ne doit pas être diffusé.
    return 3 if residual else 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
