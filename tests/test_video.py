import json

import cv2
import numpy as np
import pytest

from anonymizer.detectors import Detection
from anonymizer.inputs import InvalidInput
from anonymizer.policy import load_policy
from anonymizer.video import anonymize_video, build_tracks, track_boxes

N, W, H, SIDE = 30, 160, 120, 24


def square_x(i):
    return 10 + 3 * i  # le « visage » (carré rouge) traverse l'image


def write_video(path, n=N):
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (W, H))
    for i in range(n):
        frame = np.full((H, W, 3), 255, np.uint8)
        frame[40 : 40 + SIDE, square_x(i) : square_x(i) + SIDE] = (0, 0, 255)  # BGR rouge
        w.write(frame)
    w.release()
    return path


class ScriptedDetector:
    """Détecteur principal : voit le carré seulement aux images listées (simule les ratés)."""

    name = "scripted"

    def __init__(self, seen: set[int]):
        self.seen, self.calls = seen, 0

    def detect(self, img):
        i, self.calls = self.calls, self.calls + 1
        if i in self.seen:
            return [Detection("face", (square_x(i), 40, SIDE, SIDE), 0.9, self.name)]
        return []


class RedDetector:
    """Vérificateur indépendant : trouve tout carré rouge encore visible."""

    name = "red"

    def detect(self, img):
        mask = ((img[:, :, 2] > 150) & (img[:, :, 1] < 90) & (img[:, :, 0] < 90)).astype(np.uint8)
        if mask.sum() < 20:
            return []
        x, y, w, h = cv2.boundingRect(mask)
        return [Detection("face", (x, y, w, h), 0.9, self.name)]


def red_frames(path):
    cap, out, i = cv2.VideoCapture(str(path)), [], 0
    while True:
        ok, frame = cap.read()
        if not ok:
            return out
        if RedDetector().detect(frame):
            out.append(i)
        i += 1


# Le détecteur rate les images 0-4 (avant la 1re détection), 10-12 (trou) et 26-29 (après).
SEEN = set(range(5, 10)) | set(range(13, 26))


def test_tracking_covers_misses_without_verifier(tmp_path):
    src, dst = write_video(tmp_path / "in.mp4"), tmp_path / "out" / "in.anon.mp4"
    report = anonymize_video(src, dst, [ScriptedDetector(SEEN)], [], load_policy(), hold=5)
    assert red_frames(dst) == []  # interpolation (10-12) + prolongation (0-4, 26-29)
    assert report["input"]["frames"] == N
    assert report["summary"]["by_status"] == {"masked": 1}
    assert len(report["tracks"]) == 1


def test_without_hold_the_edges_leak(tmp_path):
    src, dst = write_video(tmp_path / "in.mp4"), tmp_path / "out" / "in.anon.mp4"
    anonymize_video(src, dst, [ScriptedDetector(SEEN)], [], load_policy(), hold=0)
    leaked = red_frames(dst)
    assert set(leaked) == set(range(5)) | set(range(26, 30))  # le trou 10-12 reste couvert


def test_verifier_catches_what_tracking_missed(tmp_path):
    src, dst = write_video(tmp_path / "in.mp4"), tmp_path / "out" / "in.anon.mp4"
    report = anonymize_video(src, dst, [ScriptedDetector(SEEN)], [RedDetector()], load_policy(), hold=0)
    assert red_frames(dst) == []
    assert report["verification"]["frames_caught"] == 9
    assert report["verification"]["residual"] == 0
    saved = json.loads((tmp_path / "out" / "in.report.json").read_text(encoding="utf-8"))
    assert saved["output"]["audio"] == "supprimée"


def test_tracks_split_by_distance_and_category():
    def det(cat, x):
        return Detection(cat, (x, 0, 20, 20), 0.9, "m")

    per_frame = [[det("face", 0), det("face", 100)], [det("face", 2), det("plate", 0)], []]
    tracks = build_tracks(per_frame)
    assert sorted((t.category, sorted(t.boxes)) for t in tracks) == [
        ("face", [0]), ("face", [0, 1]), ("plate", [1])
    ]


def test_track_boxes_interpolate_and_extrapolate():
    t = build_tracks([[], [Detection("face", (10, 0, 20, 20), 0.9, "m")], [], [],
                      [Detection("face", (16, 0, 20, 20), 0.9, "m")]])[0]
    boxes = track_boxes(t, hold=1, n_frames=10)
    assert boxes[2] == (12, 0, 20, 20) and boxes[3] == (14, 0, 20, 20)  # interpolées
    # Extrapolées d'une image, mouvement de +2 px/image prolongé, boîte agrandie de 5 %
    assert boxes[0] == (8, 0, 21, 21) or boxes[0] == (7, 0, 21, 21)
    assert boxes[5][0] in (17, 18) and boxes[5][2] == 21
    assert 6 not in boxes


def test_rejects_non_mp4_and_too_long(tmp_path):
    fake = tmp_path / "x.mp4"
    fake.write_bytes(b"pas une video")
    with pytest.raises(InvalidInput, match="MP4"):
        anonymize_video(fake, tmp_path / "o.mp4", [], [], load_policy())
    src = write_video(tmp_path / "in.mp4")
    with pytest.raises(InvalidInput, match="trop longue"):
        anonymize_video(src, tmp_path / "o.mp4", [], [], load_policy(), max_frames=10)
