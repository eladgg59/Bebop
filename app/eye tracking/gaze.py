"""Turns a face into a spot on the screen. No cameras and no windows here, so it can be tested alone.

Each camera learns its own link between how the eyes look and where they look. With two cameras, the one
that made smaller mistakes during calibration counts more, and either one can carry on alone.
"""
import json
from collections import deque

import cv2
import numpy as np

EYES = (dict(ends=(33, 133), top=(159, 158, 160), low=(145, 144, 153), iris=range(468, 473)),
        dict(ends=(362, 263), top=(386, 385, 387), low=(374, 373, 380), iris=range(473, 478)))
PATCH_W, PATCH_H = 48, 24    # the picture of an eye, before it is made smaller for learning
SHAPE = 14                   # how many numbers come before the eye pictures in Look.numbers
MIN_DOTS = 5


class Look:
    """What one camera saw in one picture."""
    __slots__ = ("at", "numbers", "open")

    def __init__(self, at, numbers, open_):
        self.at, self.numbers, self.open = at, numbers, open_


def eye_picture(gray, a, b):
    """The eye, turned level and cut out at a fixed size. a and b are its corners."""
    middle, along = (a + b) / 2, (b - a) * 1.5
    down = np.array([-along[1], along[0]]) * PATCH_H / PATCH_W
    corner = middle - along / 2 - down / 2
    m = cv2.getAffineTransform(np.float32([corner, corner + along, corner + down]), np.float32([[0, 0], [PATCH_W, 0], [0, PATCH_H]]))
    return cv2.warpAffine(gray, m, (PATCH_W, PATCH_H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def look_at(gray, marks, matrix, now):
    """marks: 478 x 2 places in pixels. matrix: the head's place and turn (4 x 4). Returns (Look, two eye pictures)."""
    shape, pictures, opened = [], [], []
    for e in EYES:
        a, b = marks[e["ends"][0]], marks[e["ends"][1]]
        width = max(float(np.linalg.norm(b - a)), 1e-3)
        along = (b - a) / width
        down, middle = np.array([-along[1], along[0]]), (a + b) / 2
        iris, top, low = (marks[list(e[k])].mean(0) - middle for k in ("iris", "top", "low"))
        shape += [iris @ along / width, iris @ down / width, top @ down / width, low @ down / width]
        opened.append((low - top) @ down / width)
        pictures.append(eye_picture(gray, a, b))
    head = [matrix[0, 2], matrix[1, 2], matrix[1, 0], *(matrix[:3, 3] / 10)]
    small = np.stack(pictures).astype(np.float32).reshape(2, 8, PATCH_H // 8, 16, PATCH_W // 16).mean((2, 4))
    small = (small - small.mean((1, 2), keepdims=True)) / (small.std((1, 2), keepdims=True) + 4)    # so room light matters less
    return Look(now, np.concatenate([np.float32(shape + head), small.ravel()]), float(np.mean(opened))), pictures


class Blinks:
    """Knows how open this person's eyes normally are, and so when they are closed.

    The limit is low, because looking down at the bottom of the screen also half closes the eyes."""

    def __init__(self):
        self.seen = deque(maxlen=300)

    def __call__(self, opened):
        self.seen.append(opened)
        return len(self.seen) > 10 and opened < .45 * float(np.percentile(self.seen, 70))


class Eye:
    """What one camera learned. Fits smoothly through the calibration dots (a Gaussian process)."""

    TRY = [(w, wide, noise) for w in (.5, 1.5) for wide in (1.0, 2.0) for noise in (.01, .03, .1, .3)]

    def __init__(self, numbers, spots, dots):
        """numbers: what was seen. spots: where the dot was. dots: which dot each row belongs to."""
        self.x, self.y, self.dots = np.asarray(numbers, float), np.asarray(spots, float), np.asarray(dots)
        self.mean, self.spread = self.x.mean(0), self.x.std(0)
        # a number that hardly changed while calibrating must not become huge later, for example when the chair moves
        floor = np.r_[np.full(8, .004), np.full(3, .02), np.full(3, .1), np.full(self.x.shape[1] - SHAPE, .15)]
        self.spread = np.maximum(self.spread, floor)
        self.z, self.middle = self.scale(self.x), self.y.mean(0)
        best = None
        for way in self.TRY:
            miss = self.left_out(way)
            size = float(np.sqrt((miss ** 2).sum(1)).mean())
            if best is None or size < best[0]:
                best = size, way, miss
        self.error, self.way, self.miss = best
        self.weights = np.linalg.solve(self.alike(self.z, self.z, self.way) + self.way[2] * np.eye(len(self.z)), self.y - self.middle)

    def scale(self, x):
        return np.clip((x - self.mean) / self.spread, -6, 6)

    @staticmethod
    def alike(a, b, way):
        weight, wide, _ = way
        s, t, p, q = a[:, :SHAPE], b[:, :SHAPE], a[:, SHAPE:], b[:, SHAPE:]
        far = np.maximum((p ** 2).sum(1)[:, None] + (q ** 2).sum(1)[None] - 2 * p @ q.T, 0) / p.shape[1]
        return 1 + s @ t.T / SHAPE + weight * (np.exp(-far / (2 * wide ** 2)) + .5 * p @ q.T / p.shape[1])

    def left_out(self, way):
        """How wrong each dot would be if it had not been used for learning. An honest guess of the real mistakes."""
        inverse = np.linalg.inv(self.alike(self.z, self.z, way) + way[2] * np.eye(len(self.z)))
        a, out = inverse @ (self.y - self.middle), np.zeros_like(self.y)
        for d in np.unique(self.dots):
            i = np.where(self.dots == d)[0]
            out[i] = np.linalg.solve(inverse[np.ix_(i, i)], a[i])
        return out

    def where(self, numbers):
        return self.alike(self.scale(np.asarray(numbers, float)[None]), self.z, self.way)[0] @ self.weights + self.middle


class Gaze:
    """All cameras together. Spots are in screen heights: x from 0 to the screen's width / height, y from 0 to 1."""

    def __init__(self, rows):
        """rows: list of (camera, dot, spot, numbers)."""
        self.rows, self.eyes, self.offset = rows, {}, np.zeros(2)
        for cam in sorted({r[0] for r in rows}):
            mine = [r for r in rows if r[0] == cam]
            if len({r[1] for r in mine}) >= MIN_DOTS:
                self.eyes[cam] = Eye([r[3] for r in mine], [r[2] for r in mine], [r[1] for r in mine])
        if not self.eyes:
            raise ValueError("no camera saw your eyes on enough dots")
        self.share = self.shares()

    @classmethod
    def careful(cls, rows):
        """Learns, then leaves out the few dots that fit badly (the eyes were elsewhere) and learns again."""
        first = cls(rows)
        misses = {}
        for cam in first.eyes:
            for d, m in first.dot_misses(cam).items():
                misses.setdefault(d, []).append(float(np.linalg.norm(m)))
        size = {d: min(m) for d, m in misses.items()}    # bad only when no camera could explain it
        limit = max(3 * float(np.median(list(size.values()))), .15)
        bad = sorted((d for d in size if size[d] > limit), key=size.get)[-len(size) // 6:]
        return cls([r for r in rows if r[1] not in bad]) if bad else first

    def dot_misses(self, cam):
        e = self.eyes[cam]
        return {d: e.miss[e.dots == d].mean(0) for d in np.unique(e.dots)}

    def shares(self):
        """How much each camera counts, sideways and up-down. Mistakes that both make at once can't cancel out."""
        cams = list(self.eyes)
        if len(cams) < 2:
            return {cams[0]: np.ones(2)}
        misses = [self.dot_misses(c) for c in cams]
        both = sorted(set.intersection(*(set(m) for m in misses)))
        out = {c: np.zeros(2) for c in cams}
        for axis in (0, 1):
            if len(both) >= MIN_DOTS:
                m = np.array([[k[d][axis] for d in both] for k in misses])
                c = m @ m.T / len(both)
            else:
                c = np.diag([self.eyes[k].error ** 2 for k in cams])
            c = c * .7 + np.diag(np.diag(c)) * .3 + np.eye(len(cams)) * 1e-6
            w = np.maximum(np.linalg.solve(c, np.ones(len(cams))), 0)
            for k, v in zip(cams, w / w.sum()):
                out[k][axis] = v
        return out

    def where(self, seen):
        """seen: {camera: numbers}. Returns the spot, or None when no camera that learned has your eyes."""
        spots = {c: self.eyes[c].where(n) for c, n in seen.items() if c in self.eyes}
        if not spots:
            return None
        w = np.array([self.share[c] for c in spots]) + 1e-6
        return (np.array(list(spots.values())) * w).sum(0) / w.sum(0) + self.offset

    def nudge(self, spot, truth, most, much=.2):
        """Someone clicked at truth while spot was the guess. Moves later guesses a little that way. Far misses are ignored:
        then the eyes were probably somewhere else."""
        gap = np.asarray(truth, float) - spot
        if np.linalg.norm(gap) > most:
            return False
        self.offset = np.clip(self.offset + much * gap, -.1, .1)
        return True

    def text(self):
        return json.dumps([[c, int(d), [round(float(v), 5) for v in s], [round(float(v), 4) for v in n]] for c, d, s, n in self.rows])

    @classmethod
    def read(cls, text):
        return cls([(c, d, tuple(s), np.float32(n)) for c, d, s, n in json.loads(text)])


def chunks(looks, parts=3):
    """Averages the pictures of one dot into a few steadier ones, without the odd ones out."""
    if len(looks) < 4:
        return []
    x = np.stack([k.numbers for k in looks])
    far = np.abs(x[:, :8] - np.median(x[:, :8], 0)).mean(1)
    x = x[far <= np.percentile(far, 85)]
    return [c.mean(0) for c in np.array_split(x, min(parts, len(x))) if len(c)]


class Steady:
    """Holds still while the eyes rest and jumps at once when they jump."""

    def __init__(self, jump=.08, memory=.7):
        self.jump, self.memory, self.kept, self.recent, self.spot = jump, memory, deque(), deque(maxlen=3), None

    def clear(self):
        self.kept.clear()
        self.recent.clear()
        self.spot = None

    def __call__(self, spot, now):
        if self.recent and now - self.recent[-1][0] > .5:
            self.clear()
        self.recent.append((now, np.asarray(spot, float)))
        lately = np.median([s for _, s in self.recent], 0)
        if self.spot is None or (len(self.recent) == 3 and np.linalg.norm(lately - self.spot) > self.jump):
            self.kept = deque(self.recent if self.spot is None else list(self.recent)[-2:])
            self.spot = lately if self.spot is not None else self.recent[-1][1]
            return self.spot
        self.kept.append(self.recent[-1])
        while now - self.kept[0][0] > self.memory:
            self.kept.popleft()
        self.spot = np.median([s for _, s in self.kept], 0)    # the middle one, so an odd picture doesn't pull
        return self.spot
