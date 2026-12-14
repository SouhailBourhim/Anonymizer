"""EF5 : l'image est réencodée sans métadonnées, puis on vérifie qu'il ne reste rien."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

SENSITIVE_TAGS = {
    271: "Make",
    272: "Model",
    306: "DateTime",
    315: "Artist",
    33432: "Copyright",
    36867: "DateTimeOriginal",
    42016: "ImageUniqueID",
    42033: "BodySerialNumber",
}
EXIF_IFD, GPS_IFD = 0x8769, 0x8825


def sensitive_metadata(path: Path) -> list[str]:
    with Image.open(path) as im:
        exif = im.getexif()
        tags = set(exif) | set(exif.get_ifd(EXIF_IFD))
        found = {SENSITIVE_TAGS[t] for t in tags if t in SENSITIVE_TAGS}
        if exif.get_ifd(GPS_IFD):
            found.add("GPSInfo")
        if len(exif):
            found.add("EXIF")
        if any("xmp" in str(k).lower() for k in im.info):
            found.add("XMP")
    return sorted(found)


def save_clean(img_bgr: np.ndarray, path: Path, kind: str) -> None:
    im = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))  # image neuve : aucune métadonnée
    if kind == "jpeg":
        im.save(path, "JPEG", quality=95)
    else:
        im.save(path, "PNG")
