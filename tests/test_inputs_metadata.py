import numpy as np
import pytest
from PIL import Image

from anonymizer.inputs import InvalidInput, load_image
from anonymizer.metadata import EXIF_IFD, GPS_IFD, save_clean, sensitive_metadata


def jpeg_with_exif(path):
    im = Image.fromarray(np.full((40, 60, 3), 128, np.uint8))
    exif = Image.Exif()
    exif[271] = "FakeCam"  # Make
    exif[272] = "Model X"  # Model
    exif.get_ifd(EXIF_IFD)[42033] = "SN-0001"  # BodySerialNumber
    exif.get_ifd(GPS_IFD)[2] = (33.0, 35.0, 0.0)  # GPSLatitude
    im.save(path, "JPEG", exif=exif)


def test_metadata_detected_then_removed(tmp_path):
    src, dst = tmp_path / "in.jpg", tmp_path / "out.jpg"
    jpeg_with_exif(src)
    found = sensitive_metadata(src)
    assert {"GPSInfo", "Make", "Model", "BodySerialNumber"} <= set(found)

    img, kind = load_image(src)
    save_clean(img, dst, kind)
    assert sensitive_metadata(dst) == []


def test_png_roundtrip_has_no_metadata(tmp_path):
    dst = tmp_path / "out.png"
    save_clean(np.zeros((10, 10, 3), np.uint8), dst, "png")
    assert sensitive_metadata(dst) == []


def test_rejects_fake_extension(tmp_path):
    fake = tmp_path / "evil.jpg"
    fake.write_bytes(b"#!/bin/sh\necho pwned\n")
    with pytest.raises(InvalidInput, match="type réel"):
        load_image(fake)


def test_rejects_oversized_dimensions(tmp_path):
    src = tmp_path / "big.png"
    Image.new("RGB", (300, 300)).save(src)
    with pytest.raises(InvalidInput, match="dimensions"):
        load_image(src, max_pixels=100 * 100)


def test_rejects_oversized_file(tmp_path):
    src = tmp_path / "a.png"
    Image.new("RGB", (50, 50)).save(src)
    with pytest.raises(InvalidInput, match="trop gros"):
        load_image(src, max_bytes=10)
