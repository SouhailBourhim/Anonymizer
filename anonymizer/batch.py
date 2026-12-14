"""Lots ZIP (EF1). Un ZIP est une entrée hostile : traversée de chemins, bombes, milliers de fichiers."""

import re
import zipfile
from pathlib import Path

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
MAX_FILES = 500
MAX_TOTAL_BYTES = 500 * 2**20
MAX_RATIO = 100  # taille décompressée / compressée, au-delà : bombe probable
CHUNK = 2**20


class UnsafeArchive(ValueError):
    pass


def _safe_name(index: int, name: str) -> str:
    # On ne garde que le nom de base, nettoyé, préfixé d'un index : aucun chemin de l'archive n'est suivi.
    base = re.sub(r"[^\w.-]", "_", name.replace("\\", "/").rsplit("/", 1)[-1])
    return f"{index:04d}_{base}"


def extract_images(
    archive: Path,
    dest: Path,
    max_files: int = MAX_FILES,
    max_total: int = MAX_TOTAL_BYTES,
    max_ratio: int = MAX_RATIO,
) -> tuple[list[Path], int]:
    """Extrait les images JPEG/PNG à plat dans `dest`. Renvoie (fichiers, nombre d'entrées ignorées)."""
    dest.mkdir(parents=True, exist_ok=True)
    try:
        zf = zipfile.ZipFile(archive)
    except zipfile.BadZipFile as e:
        raise UnsafeArchive("archive ZIP illisible") from e
    with zf:
        entries = [i for i in zf.infolist() if not i.is_dir()]
        images = [i for i in entries if Path(i.filename).suffix.lower() in IMAGE_EXTENSIONS]
        if len(images) > max_files:
            raise UnsafeArchive(f"trop de fichiers (> {max_files})")
        if any(i.flag_bits & 0x1 for i in images):
            raise UnsafeArchive("archive chiffrée non supportée")
        out, total = [], 0
        for index, info in enumerate(images):
            if info.compress_size and info.file_size / info.compress_size > max_ratio:
                raise UnsafeArchive("taux de compression suspect")
            target = dest / _safe_name(index, info.filename)
            # On compte les octets réellement lus : l'en-tête du ZIP peut mentir sur la taille.
            with zf.open(info) as src, target.open("wb") as dst:
                while chunk := src.read(CHUNK):
                    total += len(chunk)
                    if total > max_total:
                        raise UnsafeArchive(f"contenu décompressé trop gros (> {max_total // 2**20} Mo)")
                    dst.write(chunk)
            out.append(target)
    return out, len(entries) - len(images)
