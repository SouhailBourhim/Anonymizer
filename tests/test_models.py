import pytest

from anonymizer.models import fetch


def test_existing_model_with_wrong_hash_is_refused(tmp_path):
    spec = {"file": "m.onnx", "url": "https://invalid.example/m.onnx", "sha256": "0" * 64}
    (tmp_path / "m.onnx").write_bytes(b"poids trafiques")
    with pytest.raises(RuntimeError, match="empreinte inattendue"):
        fetch(spec, tmp_path)
