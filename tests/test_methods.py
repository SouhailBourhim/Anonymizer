import numpy as np
import pytest

from anonymizer.methods import METHODS, apply, padded_box


def noisy(h=100, w=100):
    return np.random.default_rng(0).integers(0, 256, (h, w, 3), dtype=np.uint8)


def test_box_blacks_region_and_keeps_rest():
    img = noisy()
    before = img.copy()
    assert apply(img, (10, 10, 20, 20), "box")
    assert not img[10:30, 10:30].any()
    assert np.array_equal(img[50:, 50:], before[50:, 50:])


@pytest.mark.parametrize("method", ["pixelate", "blur"])
def test_methods_destroy_detail(method):
    img = noisy()
    roi_before = img[20:80, 20:80].astype(float)
    apply(img, (20, 20, 60, 60), method)
    # Le détail fin (écart entre pixels voisins) doit chuter fortement.
    detail = lambda a: np.abs(np.diff(a, axis=1)).mean()
    assert detail(img[20:80, 20:80].astype(float)) < 0.5 * detail(roi_before)


def test_padding_is_clipped_to_image():
    assert padded_box((90, 90, 20, 20), (100, 100, 3), 0.5) == (80, 80, 100, 100)
    assert padded_box((0, 0, 10, 10), (100, 100, 3), 0.5) == (0, 0, 15, 15)


def test_box_outside_image_is_skipped():
    img = noisy()
    assert not apply(img, (200, 200, 10, 10), "box")


def test_all_methods_registered():
    assert set(METHODS) == {"box", "pixelate", "blur"}
