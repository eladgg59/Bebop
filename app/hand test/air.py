"""Bebop's hand tracking test. Start it with "start hand test.bat".

Pinch a box with your thumb and index finger to grab it, move your hand, and open your fingers to let go.
Keys: C next camera, H hide or show the hand points, R put the boxes back, F full screen, Esc close.
"""
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

HERE = Path(__file__).parent
CHECK = HERE / "hand check.txt"
W, H = 1280, 720    # everything is placed on a sheet of this size, then stretched to the window
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
         (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17), (17, 18), (18, 19), (19, 20)]
INK, ICE, GREEN = QColor("#e4f6ff"), QColor("#35d6ff"), QColor("#3ce6a8")
REACH = 45    # how far outside a box a pinch still counts
LATE = .3     # seconds after a pinch starts in which it can still grab


def log(line):
    with open(CHECK, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def start_boxes():
    return [{"text": t, "rect": QRectF(x, y, 230, 92), "hand": None, "grip": QPointF()}
            for t, x, y in (("Pinch me", 110, 130), ("Move me around", 525, 130), ("Let go here", 940, 130))]


class Boxes:
    """Which hand holds which box. No drawing here, so it can be tested alone."""

    def __init__(self):
        self.items, self.began, self.near = start_boxes(), {}, set()
        self.pinches, self.grabs, self.missed = 0, 0, []

    @staticmethod
    def away(b, spot):
        """How far a spot is outside a box, 0 inside it."""
        r = b["rect"]
        return max(r.left() - spot.x(), spot.x() - r.right(), r.top() - spot.y(), spot.y() - r.bottom(), 0)

    def closest(self, spot):
        """The free box at this spot, or None. The top one wins if two are just as close."""
        free = [b for b in reversed(self.items) if b["hand"] is None]
        b = min(free, key=lambda b: self.away(b, spot), default=None)
        return b if b and self.away(b, spot) <= REACH else None

    def update(self, hands, w=W, h=H, now=None):
        """hands: list of (ident, x, y, pinching) on the sheet."""
        now = time.perf_counter() if now is None else now
        here = {i: (QPointF(x, y), pinch) for i, x, y, pinch in hands}
        self.near = set()
        for b in self.items:
            if b["hand"] is not None and (b["hand"] not in here or not here[b["hand"]][1]):
                b["hand"] = None
        for i, (spot, pinch) in here.items():
            held = next((b for b in self.items if b["hand"] == i), None)
            if held:
                r = held["rect"]
                r.moveTopLeft(spot - held["grip"])
                r.moveLeft(min(max(r.left(), 0), w - r.width()))
                r.moveTop(min(max(r.top(), 0), h - r.height()))
                continue
            b = self.closest(spot)
            if not pinch:
                self.near |= {b["text"]} if b else set()
                continue
            if i not in self.began:
                self.began[i] = now
                self.pinches += 1
            if self.began[i] is None:
                continue
            if now - self.began[i] > LATE:    # only a new pinch grabs, so a closed hand can't sweep boxes up
                self.began[i] = None
                self.missed.append(round(min((self.away(b, spot) for b in self.items), default=0)))
            elif b:
                b["hand"], b["grip"], self.began[i] = i, spot - b["rect"].topLeft(), None
                self.items.remove(b)
                self.items.append(b)    # the held box goes on top
                self.grabs += 1
        self.began = {i: t for i, t in self.began.items() if i in here and here[i][1]}


class Bridge(QObject):
    """Carries pictures and words from the camera thread to the window."""
    picture = Signal(object, object, object)
    words = Signal(str)


class Air(QWidget):
    def __init__(self, opener=None):
        super().__init__()
        self.setWindowTitle("Bebop hand test")
        self.resize(1280, 720)
        self.image, self.hands, self.facts = None, [], {}
        self.boxes, self.points, self.note = Boxes(), True, "Starting hand tracking..."
        self.busy = False
        self.bridge = Bridge()
        self.bridge.picture.connect(self.take)
        self.bridge.words.connect(self.say)
        import tracker    # here, so that a missing part is written down by main()
        extra = {"opener": opener} if opener else {}
        self.tracker = tracker.Tracker(self.send, self.bridge.words.emit, log, **extra)
        self.tracker.start()

    def send(self, rgb, hands, facts):
        """Called on the camera thread. Skips a picture when the window is still busy with the last one."""
        if self.busy:
            return
        self.busy = True
        h, w = rgb.shape[:2]
        self.bridge.picture.emit(QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy(), hands, facts)

    def take(self, image, hands, facts):
        self.image, self.hands, self.facts, self.note, self.busy = image, hands, facts, "", False
        self.boxes.update([(h.ident, h.x * W, h.y * H, h.pinch) for h in hands])
        self.update()

    def say(self, text):
        self.note = text
        if text:
            self.image, self.hands = None, []
            self.boxes.update([])
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            self.close()
        elif k == Qt.Key_C:
            self.tracker.next_camera()
        elif k == Qt.Key_H:
            self.points = not self.points
        elif k == Qt.Key_R:
            self.boxes = Boxes()
        elif k == Qt.Key_F:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        self.update()

    def closeEvent(self, e):
        self.tracker.stop()
        self.tracker.join(4)    # so the camera light goes off
        b = self.boxes
        log(f"pinches: {b.pinches}, grabbed a box: {b.grabs}, too far from a box by: {b.missed[:30]}")
        e.accept()

    # ---- drawing
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#04101c"))
        scale = min(self.width() / W, self.height() / H)
        p.translate((self.width() - W * scale) / 2, (self.height() - H * scale) / 2)
        p.scale(scale, scale)
        p.setClipRect(QRectF(0, 0, W, H))
        if self.image is None:
            self.words(p, QRectF(100, 0, W - 200, H), self.note, 26, INK, Qt.AlignCenter | Qt.TextWordWrap)
            return
        p.drawImage(QRectF(0, 0, W, H), self.image)
        p.fillRect(QRectF(0, 0, W, H), QColor(2, 12, 24, 70))    # a little darker, so the boxes stand out
        for b in self.boxes.items:
            self.box(p, b, b["text"] in self.boxes.near)
        for h in self.hands:
            self.hand(p, h)
        f = self.facts
        self.words(p, QRectF(20, H - 40, W - 40, 26), f"camera {f['camera']}   {f['fps']:.0f} pictures/s   hands found in {f['ms']:.0f} ms", 14, INK)
        self.words(p, QRectF(20, H - 40, W - 40, 26), "C camera   H points   R reset   F full screen   Esc close", 14, INK, Qt.AlignRight | Qt.AlignVCenter)
        if not self.hands:
            self.words(p, QRectF(0, H - 110, W, 40), "Show your hands to the camera", 22, INK, Qt.AlignCenter)

    @staticmethod
    def words(p, rect, text, px, col, flags=Qt.AlignLeft | Qt.AlignVCenter):
        f = QFont("Segoe UI")
        f.setPixelSize(px)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(0, 0, 0, 150))
        p.drawText(rect.translated(1, 1), int(flags), text)
        p.setPen(col)
        p.drawText(rect, int(flags), text)

    def box(self, p, b, near=False):
        held = b["hand"] is not None
        r = b["rect"].adjusted(-6, -4, 6, 4) if held else b["rect"]
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(255, 255, 255, 90 if held else 60))
        g.setColorAt(1, QColor(90, 170, 215, 70 if held else 36))
        p.setBrush(QColor(6, 24, 42, 120))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(r, 18, 18)
        p.setBrush(g)
        p.setPen(QPen(GREEN if held else ICE if near else QColor(255, 255, 255, 130), 2.5 if held or near else 1.2))
        p.drawRoundedRect(r, 18, 18)
        self.words(p, r, b["text"], 22, INK, Qt.AlignCenter)

    def hand(self, p, h):
        col = GREEN if h.pinch else ICE
        if self.points and h.points:
            pts = [QPointF(x * W, y * H) for x, y in h.points]
            p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 130), 2))
            for a, b in BONES:
                p.drawLine(pts[a], pts[b])
            p.setPen(Qt.NoPen)
            p.setBrush(INK)
            for q in pts:
                p.drawEllipse(q, 4, 4)
            self.words(p, QRectF(pts[0].x() - 60, pts[0].y() + 10, 160, 24), f"{'pinch' if h.pinch else 'open'}  {h.gap:.2f}", 14, col)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(col, 3))
        p.drawEllipse(QPointF(h.x * W, h.y * H), *((9, 9) if h.pinch else (16, 16)))


def main():
    CHECK.write_text(f"started {datetime.now():%Y-%m-%d %H:%M}, Python {sys.version.split()[0]}\n", encoding="utf-8")
    app = QApplication(sys.argv)
    try:
        start = time.perf_counter()
        win = Air()
        log(f"parts loaded in {time.perf_counter() - start:.1f} s")
    except Exception as e:
        log(f"could not start: {type(e).__name__}: {e}")
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.warning(None, "Bebop hand test", f"It couldn't start:\n{e}\n\nSend this to Claude.")
        return 1
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
