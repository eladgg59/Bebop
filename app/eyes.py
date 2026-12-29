"""Reads the words on a picture, and where they are. Runs on this PC only, nothing goes online.
The local model guesses where a button is. This knows it to the pixel, so games with a player of their own (plagueinc.py) use it."""
import importlib
import subprocess
import sys
import threading
from pathlib import Path

PARTS = ("rapidocr-onnxruntime==1.4.4",)    # about 100 MB with what it needs, from pypi.org
LOCK = threading.Lock()
READER = globals().get("READER")


def here():
    """Are the parts installed?"""
    try:
        importlib.invalidate_caches()
        for part in ("numpy", "cv2", "rapidocr_onnxruntime"):
            importlib.import_module(part)
        return True
    except Exception:    # not there, or half installed
        return False


def install(stopped=lambda: False):
    """Installs the parts the way start Bebop.bat does it. Returns "" or what went wrong."""
    exe = Path(sys.executable)
    exe = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe
    try:
        p = subprocess.Popen([str(exe), "-m", "pip", "install", "--disable-pip-version-check", "--quiet", *PARTS], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        return str(e)
    for _ in range(300):
        try:
            _, wrong = p.communicate(timeout=2)
            break
        except subprocess.TimeoutExpired:
            if stopped():
                p.kill()
                return "stopped"
    else:
        p.kill()
        return "it took longer than ten minutes"
    if p.returncode:
        return (wrong or b"").decode(errors="replace").strip()[-300:] or f"pip ended with {p.returncode}"
    return "" if here() else "the parts are installed, but they don't start"


def pixels(img):
    """A QImage as the kind of picture OpenCV works with: rows of blue, green, red."""
    import numpy as np
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_BGR888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 3].reshape(img.height(), img.width(), 3).copy()


def read(pic, box=(0, 0, 1, 1), tall=0):
    """The words in a part of the picture: [(words, x, y, width, height)], all from 0 to 1 of the whole picture, x and y are the middle.
    tall: the part is made this many pixels high first, because small letters are read better when they're larger."""
    global READER
    import cv2
    H, W = pic.shape[:2]
    x0, y0, x1, y1 = round(box[0] * W), round(box[1] * H), round(box[2] * W), round(box[3] * H)
    part = pic[y0:y1, x0:x1]
    if part.size == 0:
        return []
    k = tall / part.shape[0] if tall else min(1.0, 1280 / part.shape[1])
    if abs(k - 1) > .02:
        part = cv2.resize(part, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    with LOCK:
        if READER is None:
            from rapidocr_onnxruntime import RapidOCR
            READER = RapidOCR()
        got, _ = READER(part, use_cls=False)
    out = []
    for spots, words, sure in got or []:
        if float(sure) < .5 or not words.strip():
            continue
        xs, ys = [p[0] / k + x0 for p in spots], [p[1] / k + y0 for p in spots]
        out.append((words.strip(), (min(xs) + max(xs)) / 2 / W, (min(ys) + max(ys)) / 2 / H, (max(xs) - min(xs)) / W, (max(ys) - min(ys)) / H))
    return out


def number(pic, box):
    """One number in a small, exactly known place, or None. Looking for words first would miss a single digit there."""
    global READER
    import cv2
    H, W = pic.shape[:2]
    part = pic[round(box[1] * H):round(box[3] * H), round(box[0] * W):round(box[2] * W)]
    if part.size == 0:
        return None
    k = 48 / part.shape[0]
    part = cv2.resize(part, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    bright = part.max(axis=2) > 150    # cuts off the empty space after the number, which reads as extra letters
    cols = bright.any(axis=0).nonzero()[0]
    if not len(cols):
        return None
    part = part[:, max(0, cols[0] - 12):cols[-1] + 14]
    with LOCK:
        if READER is None:
            from rapidocr_onnxruntime import RapidOCR
            READER = RapidOCR()
        got, _ = READER(part, use_det=False, use_cls=False)
    if not got:
        return None
    text, sure = str(got[0][-2]).split("+")[0], float(got[0][-1])    # "12+1" is 12 with a new point flying in
    text = "".join(c for c in text.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1") if c not in " ,./%'")
    if text == "0" and sure > .2:    # a lonely 0 is hard to be sure about
        return 0
    return int(text) if sure >= .5 and text.isdigit() else None
