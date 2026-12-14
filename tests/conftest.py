import numpy as np

from anonymizer.detectors import Detection


class FakeDetector:
    """Renvoie des détections fixes ; `only_if_visible` imite un détecteur qui ne voit plus une
    région une fois qu'elle est noire."""

    def __init__(self, dets, name="fake", only_if_visible=False):
        self.dets, self.name, self.only_if_visible = dets, name, only_if_visible

    def detect(self, img):
        out = []
        for category, (x, y, w, h), score in self.dets:
            if self.only_if_visible and not img[y : y + h, x : x + w].any():
                continue
            out.append(Detection(category, (x, y, w, h), score, self.name))
        return out


def white(h=100, w=100):
    return np.full((h, w, 3), 255, np.uint8)
