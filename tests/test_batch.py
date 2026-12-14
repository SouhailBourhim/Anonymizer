import io
import zipfile

import pytest

from anonymizer.batch import UnsafeArchive, extract_images


def make_zip(path, files: dict[str, bytes], compression=zipfile.ZIP_STORED):
    with zipfile.ZipFile(path, "w", compression) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return path


def test_extracts_images_flat_and_skips_others(tmp_path):
    z = make_zip(tmp_path / "a.zip", {"x/a.jpg": b"1", "b.PNG": b"2", "notes.txt": b"3"})
    files, skipped = extract_images(z, tmp_path / "out")
    assert [f.name for f in files] == ["0000_a.jpg", "0001_b.PNG"]
    assert skipped == 1


def test_path_traversal_stays_inside_dest(tmp_path):
    z = make_zip(tmp_path / "evil.zip", {"../../evil.jpg": b"x", "C:\\Windows\\win.png": b"y"})
    dest = tmp_path / "out"
    files, _ = extract_images(z, dest)
    assert all(f.parent == dest for f in files)
    assert not (tmp_path / "evil.jpg").exists()


def test_zip_bomb_ratio_rejected(tmp_path):
    z = make_zip(tmp_path / "bomb.zip", {"a.jpg": b"\0" * 2_000_000}, zipfile.ZIP_DEFLATED)
    with pytest.raises(UnsafeArchive, match="compression"):
        extract_images(z, tmp_path / "out")


def test_total_size_limit(tmp_path):
    z = make_zip(tmp_path / "big.zip", {"a.jpg": b"1" * 3000, "b.jpg": b"2" * 3000})
    with pytest.raises(UnsafeArchive, match="trop gros"):
        extract_images(z, tmp_path / "out", max_total=4000)


def test_too_many_files(tmp_path):
    z = make_zip(tmp_path / "many.zip", {f"{i}.jpg": b"x" for i in range(4)})
    with pytest.raises(UnsafeArchive, match="trop de fichiers"):
        extract_images(z, tmp_path / "out", max_files=3)


def test_not_a_zip(tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(io.BytesIO(b"pas un zip").getvalue())
    with pytest.raises(UnsafeArchive, match="illisible"):
        extract_images(bad, tmp_path / "out")
