"""EF4 : vidéo MP4 avec suivi, pour qu'un visage manqué sur une image ne réapparaisse pas en clair.

Deux passes :
1. détection sur les images ;
2. rendu : les détections sont reliées en pistes (IoU), les trous entre deux détections sont
   interpolés, et chaque piste est prolongée de `hold` images avant sa première et après sa
   dernière détection. Puis chaque image est relue par les vérificateurs (contrôle croisé).

La piste son n'est pas recopiée : l'audio est hors périmètre, et le supprimer est le choix sûr.
"""

import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

import cv2

from . import __version__
from .detectors import Detection, Detector
from .inputs import InvalidInput, sniff
from .methods import apply
from .pipeline import verify
from .policy import status_for
from .report import sha256, write_report

MAX_VIDEO_BYTES = 500 * 2**20
MAX_FRAMES = 25 * 60 * 10  # 10 min à 25 i/s
MAX_VIDEO_PIXELS = 3840 * 2160
# Atomes MP4 qui portent lieu et appareil (©xyz = coordonnées GPS).
SENSITIVE_ATOMS = {b"\xa9xyz": "GPS", b"\xa9mak": "Make", b"\xa9mod": "Model"}


@dataclass
class Track:
    id: int
    category: str
    model: str
    label: str = ""
    boxes: dict[int, tuple[int, int, int, int]] = field(default_factory=dict)
    score: float = 0.0
    last: int = -1
    status: str = ""
    method: str = ""

    def add(self, frame: int, d: Detection) -> None:
        self.boxes[frame] = d.box
        self.score = max(self.score, d.score)
        self.last = frame
        if d.label and d.label not in self.label:
            self.label = ",".join(filter(None, [self.label, d.label]))


def iou(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    iw = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    ih = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = iw * ih
    union = aw * ah + bw * bh - inter
    return inter / union if union else 0.0


def build_tracks(per_frame: list[list[Detection]], iou_thr: float = 0.3, max_gap: int = 10):
    """Association gloutonne par IoU entre les pistes actives et les détections de l'image."""
    tracks: list[Track] = []
    active: list[Track] = []
    for f, dets in enumerate(per_frame):
        active = [t for t in active if f - t.last <= max_gap]
        pairs = sorted(
            (
                (iou(t.boxes[t.last], d.box), ti, di)
                for ti, t in enumerate(active)
                for di, d in enumerate(dets)
                if t.category == d.category
            ),
            reverse=True,
        )
        used_t, used_d = set(), set()
        for v, ti, di in pairs:
            if v < iou_thr:
                break
            if ti in used_t or di in used_d:
                continue
            active[ti].add(f, dets[di])
            used_t.add(ti)
            used_d.add(di)
        for di, d in enumerate(dets):
            if di not in used_d:
                t = Track(len(tracks), d.category, d.source)
                t.add(f, d)
                tracks.append(t)
                active.append(t)
    return tracks


GROW_PER_FRAME = 0.05  # marge ajoutée à chaque image extrapolée : l'incertitude croît avec la distance


def _extrapolate(edge, inner, gap: int, k: int):
    """Boîte à k images au-delà de `edge`, en prolongeant le mouvement observé entre `inner` et `edge`."""
    x, y, w, h = edge
    vx, vy = ((edge[0] - inner[0]) / gap, (edge[1] - inner[1]) / gap) if inner else (0.0, 0.0)
    g = 1 + GROW_PER_FRAME * k
    cx, cy = x + w / 2 + vx * k, y + h / 2 + vy * k
    return (round(cx - w * g / 2), round(cy - h * g / 2), round(w * g), round(h * g))


def track_boxes(t: Track, hold: int, n_frames: int) -> dict[int, tuple[int, int, int, int]]:
    """Boîtes de la piste sur toutes les images qu'elle couvre : détectées, interpolées entre deux
    détections, extrapolées sur `hold` images avant la première et après la dernière."""
    frames = sorted(t.boxes)
    out = dict(t.boxes)
    for a, b in pairwise(frames):
        for f in range(a + 1, b):
            k = (f - a) / (b - a)
            out[f] = tuple(round(p + (q - p) * k) for p, q in zip(t.boxes[a], t.boxes[b], strict=True))
    first, last = frames[0], frames[-1]
    second = frames[1] if len(frames) > 1 else None
    before_last = frames[-2] if len(frames) > 1 else None
    for k in range(1, hold + 1):
        if first - k >= 0:
            inner = t.boxes[second] if second is not None else None
            out[first - k] = _extrapolate(t.boxes[first], inner, (second or first) - first or 1, k)
        if last + k < n_frames:
            inner = t.boxes[before_last] if before_last is not None else None
            out[last + k] = _extrapolate(t.boxes[last], inner, last - (before_last or last) or 1, k)
    return out


def sensitive_atoms(path: Path, chunk: int = 2**20) -> list[str]:
    found, tail = set(), b""
    with Path(path).open("rb") as f:
        while block := f.read(chunk):
            data = tail + block
            found |= {name for atom, name in SENSITIVE_ATOMS.items() if atom in data}
            tail = data[-3:]
    return sorted(found)


def probe(path: Path, max_bytes=MAX_VIDEO_BYTES, max_frames=MAX_FRAMES, max_pixels=MAX_VIDEO_PIXELS):
    path = Path(path)
    if path.stat().st_size > max_bytes:
        raise InvalidInput(f"vidéo trop grosse (> {max_bytes // 2**20} Mo)")
    if sniff(path) != "mp4":
        raise InvalidInput("type réel non supporté (MP4 attendu)")
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise InvalidInput("décodage impossible")
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    finally:
        cap.release()
    if w * h > max_pixels or w <= 0 or h <= 0:
        raise InvalidInput(f"dimensions non supportées ({w}x{h})")
    if n > max_frames:
        raise InvalidInput(f"vidéo trop longue (> {max_frames} images)")
    return fps, w, h


def _frames(path: Path, max_frames: int):
    cap = cv2.VideoCapture(str(path))
    try:
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                return
            if i >= max_frames:  # FRAME_COUNT peut mentir : on compte vraiment
                raise InvalidInput(f"vidéo trop longue (> {max_frames} images)")
            yield frame
            i += 1
    finally:
        cap.release()


def anonymize_video(
    src: Path,
    dst: Path,
    detectors: list[Detector],
    verifiers: list[Detector],
    policy: dict,
    hold: int | None = None,
    stride: int = 1,
    iou_thr: float = 0.3,
    max_frames: int = MAX_FRAMES,
) -> dict:
    t0 = time.perf_counter()
    fps, w, h = probe(src, max_frames=max_frames)
    hold = round(fps / 2) if hold is None else hold  # ~0,5 s de marge par défaut

    per_frame = [
        [d for det in detectors for d in det.detect(frame)] if i % stride == 0 else []
        for i, frame in enumerate(_frames(src, max_frames))
    ]
    n = len(per_frame)
    tracks = build_tracks(per_frame, iou_thr, max_gap=max(10, 2 * stride))
    masks: dict[int, list] = defaultdict(list)
    for t in tracks:
        t.status = status_for(t.score, t.category, policy)
        if t.status == "ignored":
            continue
        t.method = policy["methods"][t.category]
        for f, box in track_boxes(t, hold, n).items():
            masks[f].append((box, t.method, policy["padding"][t.category]))

    dst.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(dst), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    caught_frames = residual_frames = caught_boxes = 0
    try:
        for i, frame in enumerate(_frames(src, max_frames)):
            for box, method, pad in masks[i]:
                apply(frame, box, method, pad)
            caught = verify(frame, verifiers, policy)
            if caught:
                caught_frames += 1
                caught_boxes += len(caught)
                for d in caught:
                    apply(frame, d.box, "box", policy["padding"][d.category])
                residual_frames += bool(verify(frame, verifiers, policy))
            writer.write(frame)
    finally:
        writer.release()

    duration = time.perf_counter() - t0
    by_status = Counter(t.status for t in tracks)
    report = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tool": {"name": "anonymizer", "version": __version__},
        "models": sorted({d.name for d in [*detectors, *verifiers]}),
        "policy": policy,
        "input": {"sha256": sha256(src), "format": "mp4", "width": w, "height": h,
                  "fps": round(fps, 3), "frames": n},
        "output": {"sha256": sha256(dst), "codec": "mp4v", "audio": "supprimée"},
        "metadata": {"found_in_input": sensitive_atoms(src), "remaining_in_output": sensitive_atoms(dst)},
        "tracking": {"method": "iou-greedy + interpolation", "hold_frames": hold,
                     "iou_threshold": iou_thr, "detection_stride": stride},
        "summary": {
            "tracks_by_category": dict(Counter(t.category for t in tracks if t.status != "ignored")),
            "by_status": dict(by_status),
            "needs_review": by_status["review"] > 0,
            "masked_frames": len([f for f in masks if masks[f]]),
        },
        # Métrique d'évaluation : images où un élément restait visible malgré le suivi.
        "verification": {"frames_caught": caught_frames, "remasked": caught_boxes,
                         "residual": residual_frames},
        "tracks": [
            {"id": t.id, "category": t.category, "label": t.label, "model": t.model,
             "first_frame": min(t.boxes), "last_frame": max(t.boxes),
             "frames_detected": len(t.boxes), "score": round(t.score, 3),
             "status": t.status, "method": t.method}
            for t in tracks
        ],
        "duration_ms": round(duration * 1000, 1),
        "ms_per_frame": round(duration * 1000 / max(n, 1), 1),
    }
    write_report(report, dst.with_name(dst.stem.removesuffix(".anon") + ".report.json"))
    return report
