"""Finds the cameras and watches your eyes with each of them, one thread per camera.

Pictures are only looked at. They are never saved and never sent anywhere.
"""
import os
import sys
import threading
import time
from collections import deque
from pathlib import Path

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")    # with it, some cameras take half a minute to open
import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from gaze import EYES, look_at

MODEL = Path(__file__).parent / "face_landmarker.task"
MOST = 6           # camera numbers to try
GOOD_SPEED = 20    # pictures a second
SAME = .97         # two "cameras" whose pictures match this well are one camera seen twice


def ways():
    """Media Foundation was the faster one on the user's PC. All cameras are opened the same way first,
    because the same number can mean another camera in the other system."""
    return [("Media Foundation", cv2.CAP_MSMF), ("DirectShow", cv2.CAP_DSHOW)] if os.name == "nt" else [("any", cv2.CAP_ANY)]


def tiny(frame):
    small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (48, 27), interpolation=cv2.INTER_AREA).astype(np.float32)
    return (small - small.mean()) / (small.std() + 1e-3)


class Camera:
    """An open camera. alive is False for a picture that never changes, like a virtual camera that is off."""

    def __init__(self, way, number, cam, fps, frames):
        self.way, self.number, self.cam, self.fps, self.last = way, number, cam, fps, frames[-1]
        first = frames[0].astype(np.int16)
        self.alive = any(np.abs(f.astype(np.int16) - first).max() > 2 for f in frames[1:]) and frames[-1].std() > 2
        self.name = f"{way[0]} {number}"

    def read(self):
        ok, frame = self.cam.read()
        if ok and frame is not None:
            self.last = frame
        return ok, frame

    def close(self):
        self.cam.release()


FORMS = [(1280, 720, False), (1280, 720, True), (640, 480, True), (None, None, False)]    # width, height, packed as MJPG
SMALL = [(640, 480, True), (640, 480, False)]
WAIT = 3.0    # seconds a camera gets to send its first pictures


def pictures(cam):
    """The first pictures of a camera, without the very first ones, which are often dark. Returns (pictures, pictures a second)."""
    end, frames, times = time.perf_counter() + WAIT, [], []
    while time.perf_counter() < end and len(frames) < 22:
        ok, frame = cam.read()
        if ok and frame is not None and frame.size:
            frames.append(frame)
            times.append(time.perf_counter())
        else:
            time.sleep(.02)
    if len(frames) < 10:
        return [], 0.0
    frames, times = frames[8:] or frames[-2:], times[8:] or times[-2:]
    return frames, (len(times) - 1) / max(times[-1] - times[0], .001)


def open_one(way, number, log, small=False):
    """Opens a camera, or returns None. Tries several picture sizes, because some cameras send nothing at the first one,
    for example when two of them share one USB hub. Returns SILENT when it's there but sends nothing."""
    there = False
    for width, height, packed in SMALL if small else FORMS if way[1] != cv2.CAP_DSHOW else FORMS[1:]:
        cam = cv2.VideoCapture(number, way[1])
        if not cam.isOpened():
            cam.release()
            break
        there = True
        if width:
            cam.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cam.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            cam.set(cv2.CAP_PROP_FPS, 30)
        if packed:
            cam.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))    # unpacked pictures are too much for USB
        cam.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        frames, fps = pictures(cam)
        if not frames:
            cam.release()
            log(f"{way[0]} camera {number}: opened but sent no pictures at {f'{width}x{height}' if width else 'its own size'}{', MJPG' if packed else ''}")
            continue
        c = Camera(way, number, cam, fps, frames)
        h, w = frames[-1].shape[:2]
        log(f"{way[0]} camera {number}: {w}x{h}, {c.fps:.0f} pictures a second, brightness {frames[-1].mean():.0f} of 255"
            + ("" if c.alive else ", picture never changes, skipped"))
        return c
    return SILENT if there else None


SILENT = "silent"


def windows_cameras():
    """What Windows itself knows: (names of the cameras, programs that use a camera right now). Empty when it can't be asked."""
    if os.name != "nt":
        return [], []
    import subprocess
    import winreg
    names, users = [], []
    try:
        ask = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-PnpDevice -PresentOnly -Class Camera,Image -ErrorAction SilentlyContinue | ForEach-Object { $_.FriendlyName + ' | ' + $_.Status + ' | ' + ($_.InstanceId -split '\\\\')[0] }"
        got = subprocess.run(["powershell", "-NoProfile", "-Command", ask], capture_output=True, timeout=20, creationflags=0x08000000)
        names = [n.strip() for n in got.stdout.decode("utf-8", "replace").splitlines() if n.strip()]
    except (OSError, subprocess.SubprocessError):
        pass
    root = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"
    mine = os.path.basename(sys.executable).lower()
    for path in (root, root + r"\NonPackaged"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as folder:
                for i in range(winreg.QueryInfoKey(folder)[0]):
                    name = winreg.EnumKey(folder, i)
                    try:
                        with winreg.OpenKey(folder, name) as k:
                            if winreg.QueryValueEx(k, "LastUsedTimeStop")[0] == 0:
                                users.append(name.split("#")[-1])
                    except OSError:
                        pass
        except OSError:
            pass
    return names, [u for u in users if u.lower() != mine]


class Finder:
    """Opens up to two cameras, and swaps one for the next when asked."""

    def __init__(self, log, opener=open_one):
        self.log, self.opener, self.open, self.lock, self.silent, self.frozen = log, opener, [], threading.Lock(), [], 0

    def usable(self, c):
        if c is None or c == SILENT or not c.alive:
            return False
        for other in self.open:
            if float((tiny(other.last) * tiny(c.last)).mean()) > SAME:
                self.log(f"{c.name} is the same camera as {other.name}, skipped")
                return False
        return True

    def close(self):
        for c in self.open:
            c.close()
        self.open = []

    def start(self, stop=lambda: False):
        with self.lock:
            self.silent, self.frozen = [], 0
            for way in ways():
                for n in range(MOST):
                    if len(self.open) == 2 or stop():
                        return self.open
                    if (way, n) in [(c.way, c.number) for c in self.open]:
                        continue
                    c = self.opener(way, n, self.log)
                    if self.usable(c):
                        self.open.append(c)
                    elif c == SILENT:
                        self.silent.append((way, n))
                    elif c:
                        self.frozen += not c.alive
                        c.close()
            if len(self.open) == 1 and self.silent and not stop():
                self.share()
            return self.open

    def share(self):
        """One camera works and another sends nothing. Maybe the first takes all of the USB line, so both get small pictures."""
        first = self.open[0]
        self.log(f"trying again with small pictures, because {first.name} may leave no room for the other camera")
        first.close()
        self.open = []
        for way, n in self.silent:
            c = self.opener(way, n, self.log, small=True)
            if self.usable(c):
                self.open.append(c)
                break
            if c and c != SILENT:
                c.close()
        again = self.opener(first.way, first.number, self.log, **({"small": True} if self.open else {}))
        if self.usable(again):
            self.open.insert(0, again)
        elif again and again != SILENT:
            again.close()

    def swap(self, old):
        """The next camera after old that isn't in use. old is closed first and comes back when there is no other."""
        with self.lock:
            places = [(w, n) for w in ways() for n in range(MOST)]
            at = places.index((old.way, old.number))
            used = [(c.way, c.number) for c in self.open if c is not old]
            slot = self.open.index(old)
            old.close()
            self.open.remove(old)
            for way, n in places[at + 1:] + places[:at + 1]:
                if (way, n) in used:
                    continue
                c = self.opener(way, n, self.log)
                if self.usable(c):
                    self.open.insert(slot, c)
                    return c
                if c and c != SILENT:
                    c.close()
            return None


class Watcher(threading.Thread):
    """Reads one camera and puts a Look in self.looks for every picture with a face."""

    def __init__(self, camera, log):
        super().__init__(daemon=True)
        self.camera, self.log = camera, log
        self.looks, self.over, self.preview = deque(maxlen=90), threading.Event(), None
        self.want_preview, self.fps, self.ms, self.face, self.light, self.problem = True, 0.0, 0.0, False, 0.0, ""

    def stop(self):
        self.over.set()

    def run(self):
        try:
            self.work()
        except Exception as e:
            self.problem = f"{type(e).__name__}: {e}"
            self.log(f"{self.camera.name} stopped: {self.problem}")

    def work(self):
        options = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=MODEL.read_bytes()), running_mode=vision.RunningMode.VIDEO, num_faces=1,
            output_facial_transformation_matrixes=True)
        with vision.FaceLandmarker.create_from_options(options) as finder:
            missed, stamp, since, took, shown, faces, total = 0, 0, time.perf_counter(), [], 0.0, 0, 0
            while not self.over.is_set():
                ok, frame = self.camera.read()
                now = time.perf_counter()
                if not ok or frame is None:
                    missed += 1
                    if missed == 60:
                        self.problem = "The camera stopped sending pictures"
                        self.log(f"{self.camera.name}: stopped sending pictures")
                    time.sleep(.01 if missed < 60 else .3)
                    continue
                if missed >= 60:
                    self.problem = ""
                missed = 0
                h, w = frame.shape[:2]
                stamp = max(stamp + 1, int(now * 1000))    # the model needs times that only go up
                got = finder.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), stamp)
                marks, eyes, total = None, None, total + 1
                if got.face_landmarks and got.facial_transformation_matrixes:
                    marks = np.array([(p.x * w, p.y * h) for p in got.face_landmarks[0]])
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    look, eyes = look_at(gray, marks, np.asarray(got.facial_transformation_matrixes[0]), now)
                    self.looks.append(look)
                    faces += 1
                    (left, top), (right, low) = np.clip(marks.min(0), 0, None).astype(int), marks.max(0).astype(int)
                    face = gray[top:low:4, left:right:4]
                    self.light = float(face.mean()) if face.size else 0.0    # of the face, not the room
                self.face = marks is not None
                took.append(time.perf_counter() - now)
                if self.want_preview and now - shown > .06:
                    shown = now
                    self.preview = self.picture(frame, marks, eyes)
                if now - since >= 1:
                    self.fps, self.ms = len(took) / (now - since), 1000 * float(np.mean(took))
                    took, since = [], now
            self.log(f"{self.camera.name} closed: face found in {faces} of {total} pictures, {self.fps:.0f} a second, {self.ms:.0f} ms each, face brightness {self.light:.0f} of 255")

    @staticmethod
    def picture(frame, marks, eyes):
        """For the window: (picture, points on it, eye pictures). Mirrored, like a mirror."""
        small = cv2.cvtColor(cv2.resize(frame, (480, round(frame.shape[0] * 480 / frame.shape[1])), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        small = np.ascontiguousarray(small[:, ::-1])
        dots = []
        if marks is not None:
            k = 480 / frame.shape[1]
            for e in EYES:
                iris = marks[list(e["iris"])]
                r = float(np.linalg.norm(iris[1:] - iris[0], axis=1).mean())
                dots.append((479 - iris[0][0] * k, iris[0][1] * k, max(r * k, 1.5)))
            eyes = [np.ascontiguousarray(e[:, ::-1]) for e in eyes[::-1]]
        return small, dots, eyes
