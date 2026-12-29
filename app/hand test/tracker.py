"""The camera and the hands: finds 21 points on each hand and tells when a hand pinches.

Pictures from the camera are only looked at. They are never saved and never sent anywhere.
"""
import math
import os
import threading
import time
from pathlib import Path

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

MODEL = Path(__file__).parent / "hand_landmarker.task"
PINCH_ON, PINCH_OFF = .33, .50    # gap between thumb and index finger, compared to the palm. Two numbers, so it doesn't flicker
OPEN = .08                        # seconds the fingers must stay open to let go, so one bad picture doesn't drop a box
KEEP = .25                        # seconds a hand may vanish (fast moves blur) before it counts as gone
CAMERAS = 5


class Smooth:
    """One Euro filter: steady when the hand is still, quick when it moves."""

    def __init__(self, still=1.4, quick=6.0):
        self.still, self.quick, self.at, self.x, self.speed = still, quick, None, None, 0.0

    @staticmethod
    def share(cut, dt):
        r = 2 * math.pi * cut * dt
        return r / (r + 1)

    def __call__(self, x, now):
        if self.at is None or now <= self.at:
            self.at, self.x = now, x if self.x is None else self.x
            return self.x
        dt, self.at = now - self.at, now
        self.speed += self.share(1.0, dt) * ((x - self.x) / dt - self.speed)
        self.x += self.share(self.still + self.quick * abs(self.speed), dt) * (x - self.x)
        return self.x


class Hand:
    def __init__(self, ident):
        self.ident, self.points, self.gap = ident, [], 1.0
        self.pinch, self.seen, self.x, self.y, self.shut = False, 0.0, 0.0, 0.0, 0.0
        self.fx, self.fy = Smooth(), Smooth()

    def update(self, points, gap, now):
        self.points, self.gap, self.seen = points, gap, now
        if gap < (PINCH_OFF if self.pinch else PINCH_ON):
            self.pinch, self.shut = True, now
        elif now - self.shut > OPEN:
            self.pinch = False
        self.x = self.fx((points[4][0] + points[8][0]) / 2, now)
        self.y = self.fy((points[4][1] + points[8][1]) / 2, now)

    def copy(self):
        h = Hand.__new__(Hand)
        h.__dict__.update(self.__dict__)
        return h


def gap_of(world, flat, wide):
    """Thumb tip to index tip, divided by the length of the palm. In 3D, so a turned hand works too.

    The depth is a guess of the model and often a bit off, so fingers that touch in the flat picture count as closer.
    wide is the width of the picture divided by its height.
    """
    d = lambda a, b: math.dist((world[a].x, world[a].y, world[a].z), (world[b].x, world[b].y, world[b].z))
    f = lambda a, b: math.hypot((flat[a].x - flat[b].x) * wide, flat[a].y - flat[b].y)
    gap = d(4, 8) / max(d(0, 9), 1e-6)
    return gap * .72 if f(4, 8) < .2 * f(0, 9) else gap


class Hands:
    """Keeps each hand the same hand from one picture to the next."""

    def __init__(self):
        self.hands, self.count = [], 0

    def update(self, found, now):
        """found: list of (points, gap), points from 0 to 1 across the picture."""
        self.hands = [h for h in self.hands if now - h.seen <= KEEP]
        pairs = sorted((math.dist(h.points[0], p[0]), i, j) for i, h in enumerate(self.hands) for j, (p, _) in enumerate(found))
        used_h, used_f = set(), set()
        for far, i, j in pairs:
            if far < .35 and i not in used_h and j not in used_f:
                used_h.add(i)
                used_f.add(j)
                self.hands[i].update(*found[j], now)
        for j, (points, gap) in enumerate(found):
            if j not in used_f and len(self.hands) < 2:
                self.count += 1
                self.hands.append(Hand(self.count))
                self.hands[-1].update(points, gap, now)
        return [h.copy() for h in self.hands]


GOOD_SPEED = 24    # pictures a second
BEST = {}          # the way that was fastest for each camera, so switching back is quick


def ways():
    """Ways to ask a camera for pictures. Many only reach full speed with one of them."""
    if os.name != "nt":
        return [("any", cv2.CAP_ANY, 1280, 720, True)]
    return [("DirectShow", cv2.CAP_DSHOW, 1280, 720, True), ("Media Foundation", cv2.CAP_MSMF, 1280, 720, True),
            ("DirectShow", cv2.CAP_DSHOW, 640, 480, True), ("DirectShow", cv2.CAP_DSHOW, 640, 480, False)]


def open_way(n, way):
    """Opens a camera one way. Returns (camera, pictures a second) or None."""
    _, api, w, h, packed = way
    cam = cv2.VideoCapture(n, api)
    if cam.isOpened():
        cam.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        cam.set(cv2.CAP_PROP_FPS, 30)
        if packed:    # after the size: setting the size can switch back to unpacked pictures, which are slow over USB
            cam.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cam.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        good = sum(cam.read()[0] for _ in range(10))    # the first pictures are often missing or late
        if good:
            start = time.perf_counter()
            got = sum(cam.read()[0] for _ in range(12))
            if got:
                return cam, got / (time.perf_counter() - start)
    cam.release()
    return None


def open_camera(n, log=lambda line: None):
    if n in BEST:
        got = open_way(n, BEST[n])
        if got:
            return got[0]
    speeds = []
    for way in ways():
        got = open_way(n, way)
        if not got:
            if not speeds and way[1] != cv2.CAP_DSHOW:
                break    # neither system can open it, so there is no such camera
            continue
        cam, speed = got
        kind = int(cam.get(cv2.CAP_PROP_FOURCC))
        kind = "".join(chr(kind >> 8 * i & 255) for i in range(4)) if kind > 0 else "?"
        log(f"camera {n}: {way[0]} {way[2]}x{way[3]} {kind if kind.isprintable() else '?'}, {speed:.0f} pictures a second")
        speeds.append((speed, way))
        if speed >= GOOD_SPEED:
            BEST[n] = way
            return cam
        cam.release()
    if not speeds:
        return None
    BEST[n] = max(speeds, key=lambda s: s[0])[1]
    got = open_way(n, BEST[n])
    return got[0] if got else None


class Tracker(threading.Thread):
    """Reads the camera and finds the hands, away from the window so that it stays smooth.

    show(picture, hands, facts) gets every picture. say(text) gets problems, or "" when all is fine. log(line) goes to the check file.
    """

    def __init__(self, show, say, log, opener=open_camera):
        super().__init__(daemon=True)
        self.show, self.say, self.log, self.opener = show, say, log, opener
        self.over, self.switch, self.number = threading.Event(), threading.Event(), 0

    def next_camera(self):
        self.switch.set()

    def stop(self):
        self.over.set()

    def run(self):
        try:
            self.work()
        except Exception as e:
            self.log(f"stopped: {type(e).__name__}: {e}")
            self.say(f"Hand tracking stopped: {e}")

    def find_camera(self, first):
        for step in range(CAMERAS):
            n = (first + step) % CAMERAS
            if self.over.is_set():
                return None
            cam = self.opener(n, self.log)
            if cam is not None:
                self.number = n
                return cam
        return None

    def work(self):
        self.say("Starting hand tracking...")
        start = time.perf_counter()
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=MODEL.read_bytes()), running_mode=vision.RunningMode.VIDEO, num_hands=2,
            min_hand_detection_confidence=.6, min_hand_presence_confidence=.5, min_tracking_confidence=.5)
        with vision.HandLandmarker.create_from_options(options) as finder:
            self.log(f"hand model: ready after {time.perf_counter() - start:.1f} s")
            first = 0
            while not self.over.is_set():
                self.say("Opening the camera...")
                cam = self.find_camera(first)
                if cam is None:
                    if self.over.is_set():
                        return
                    self.log("camera: none found, or another program uses it")
                    self.say("I can't open a camera. Plug one in, or close other programs that use it.")
                    self.over.wait(3)
                    continue
                try:
                    self.watch(cam, finder)
                finally:
                    cam.release()
                first = (self.number + 1) % CAMERAS if self.switch.is_set() else self.number
                self.switch.clear()

    def watch(self, cam, finder):
        hands, stats, since, missed, told = Hands(), [], time.perf_counter(), 0, False
        facts = {"camera": self.number, "fps": 0, "ms": 0}
        most, gaps, total, begun = 0, [], 0, since
        while not self.over.is_set() and not self.switch.is_set():
            ok, frame = cam.read()
            if not ok:
                missed += 1
                if missed > 30:
                    self.log(f"camera {self.number}: stopped sending pictures")
                    self.say("The camera stopped sending pictures. Trying again...")
                    self.over.wait(1)
                    return
                time.sleep(.01)
                continue
            missed = 0
            h, w = frame.shape[:2]
            if h * 16 > w * 9 + 16:    # a squarer picture loses its top and bottom, so nothing looks stretched
                cut = (h - w * 9 // 16) // 2
                frame = frame[cut:cut + w * 9 // 16]
            rgb = cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)    # flipped, like a mirror
            now = time.perf_counter()
            small = rgb if rgb.shape[1] <= 640 else cv2.resize(rgb, (640, round(rgb.shape[0] * 640 / rgb.shape[1])), interpolation=cv2.INTER_AREA)
            self.stamp = max(getattr(self, "stamp", 0) + 1, int(now * 1000))    # the model needs times that only go up
            got = finder.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=small), self.stamp)
            took = time.perf_counter() - now
            found = [([(p.x, p.y) for p in marks], gap_of(world, marks, small.shape[1] / small.shape[0])) for marks, world in zip(got.hand_landmarks, got.hand_world_landmarks)]
            seen = hands.update(found, now)
            stats.append(took)
            total += 1
            most, gaps = max(most, len(found)), gaps + [g for _, g in found]
            if now - since >= 1:
                facts = {"camera": self.number, "fps": len(stats) / (now - since), "ms": 1000 * sum(stats) / len(stats)}
                stats, since = [], now
                if not told or (gaps and told == 1):
                    if not told:
                        self.log(f"camera {self.number}: {frame.shape[1]}x{frame.shape[0]}, {facts['fps']:.0f} pictures a second, "
                                 f"brightness {frame.mean():.0f} of 255")
                    if gaps:
                        self.log(f"hands: seen, {facts['ms']:.0f} ms per picture")
                    told = 2 if gaps else 1
            self.show(rgb, seen, facts)
        self.log(f"camera {self.number}: {total / max(time.perf_counter() - begun, .001):.0f} pictures a second on average")
        if gaps:
            self.log(f"camera {self.number} closed: up to {most} hands at once, finger gap from {min(gaps):.2f} to {max(gaps):.2f}")
        else:
            self.log(f"camera {self.number} closed: no hand was seen")
