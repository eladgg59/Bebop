"""Bebop's eye tracking. Start it with "start eye tracking.bat".

It watches your eyes with one or two cameras and works out where on the screen you look.
Everything stays on this PC: camera pictures are never saved or sent. "my eyes.json" holds what calibration learned.
"""
import math
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QImage, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QApplication, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

import gaze

HERE = Path(__file__).parent
CHECK, SAVED, MAPS = HERE / "eye check.txt", HERE / "my eyes.json", HERE / "heat maps"
BACK, INK, SOFT, ICE, GREEN, RED = (QColor(c) for c in ("#04101c", "#e4f6ff", "#8fb2c6", "#35d6ff", "#3ce6a8", "#ff7a7a"))
FRESH = .12         # seconds a picture from one camera may be used together with a newer one from the other
JUMP_KEY = 0x77     # F8
MAP_SECONDS, GAME_SECONDS = 20, 45


def log(line):
    with open(CHECK, "a", encoding="utf-8") as f:
        f.write(line + "\n")


class Keys:
    """Mouse button and F8, also while another program is in front. Nothing else is read."""

    def __init__(self):
        self.user = None
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Pointer(ctypes.Structure):
                _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("cursor", wintypes.HANDLE), ("at", wintypes.POINT)]
            self.user, self.make, self.ref = ctypes.WinDLL("user32"), Pointer, ctypes.byref
            self.size = ctypes.sizeof(Pointer)
            self.user.GetAsyncKeyState.restype = ctypes.c_short
        self.down = {}

    def pressed(self, key):
        """True once for each press."""
        if not self.user:
            return False
        now = bool(self.user.GetAsyncKeyState(key) & 0x8000)
        before, self.down[key] = self.down.get(key, now), now
        return now and not before

    def pointer_shown(self):
        """False in games that hide the mouse pointer. Clicks there say nothing about where you look."""
        if not self.user:
            return True
        p = self.make(size=self.size)
        return bool(self.user.GetCursorInfo(self.ref(p))) and p.flags == 1


class Core(QObject):
    """Cameras in, spot on the screen out."""
    moved = Signal()         # there is a new spot, or the eyes were lost
    changed = Signal(str)    # something to tell

    def __init__(self, opener=None, clock=time.perf_counter):
        super().__init__()
        import cameras    # here, so that a missing part is written down by main()
        self.cameras, self.clock, self.keys = cameras, clock, Keys()
        self.finder = cameras.Finder(log, opener or cameras.open_one)
        self.watchers, self.blinks, self.latest = [], {}, {}
        self.model, self.error, self.screen, self.steady = None, .1, None, gaze.Steady()
        self.spot, self.spot_at, self.collect, self.busy, self.over = None, 0.0, None, False, False
        self.learn_clicks, self.eye_mouse, self.pause_clicks, self.clicks = True, False, False, 0
        self.door = ThreadPoolExecutor(1)    # one thread opens every camera and stays: Windows can drop a camera when the thread that opened it ends
        self.timer = QTimer(self, interval=16, timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    # ---- cameras
    def start(self):
        self.background(self.open_cameras)

    def background(self, job):
        self.busy = True

        def work():
            try:
                job()
            except Exception as e:
                log(f"cameras: {type(e).__name__}: {e}")
                self.changed.emit(f"Something went wrong with the cameras: {e}")
            self.busy = False
        self.door.submit(work)

    def open_cameras(self):
        self.changed.emit("Looking for your cameras. This can take up to a minute.")
        old, self.watchers = self.watchers, []    # start clean: two watchers on one camera steal each other's pictures
        for w in old:
            w.stop()
        for w in old:
            w.join(4)
        self.finder.close()
        self.latest.clear()
        names, users = self.cameras.windows_cameras()
        log(f"Windows lists: {'; '.join(names) or 'nothing'}")
        log(f"programs using a camera: {', '.join(users) or 'none'}")
        found = self.finder.start(lambda: self.over)
        if self.over:
            return self.shut()
        self.watchers = [self.watch(c) for c in found]
        log(f"using {len(found)} camera(s): {', '.join(c.name for c in found) or 'none'}")
        self.changed.emit(self.missing(found, names, users))

    def missing(self, found, names, users):
        """What to tell when fewer than two cameras work."""
        if len(found) == 2:
            return ""
        text = "Only one camera works." if found else "I can't open a camera."
        if self.finder.silent:
            text += " Another one is there but sends no picture. Unplug it, plug it into a different USB port on the back of the PC, and press Find cameras."
        elif self.finder.frozen:
            text += " Another one shows a picture that never changes, like OBS's virtual camera does. If that is your real camera, check that its cover is open."
        else:
            text += " Check the cable, and press Find cameras."
        if users:
            text += f" These programs use a camera now, so close them: {', '.join(users)}."
        if names:
            text += f" Windows sees: {', '.join(n.split(' | ')[0] for n in names)}."
        return text

    def watch(self, camera):
        w = self.cameras.Watcher(camera, log)
        w.start()
        return w

    def swap(self, slot):
        if self.busy or slot >= len(self.watchers):
            return
        old = self.watchers[slot]

        def job():
            self.changed.emit("Trying the next camera...")
            old.stop()
            old.join(4)
            new = self.finder.swap(old.camera)
            keep = [w for w in self.watchers if w is not old]
            if new:
                keep.insert(slot, self.watch(new))
            self.watchers = keep
            self.changed.emit("")
        self.background(job)

    def shut(self):
        self.over = True
        for w in self.watchers:
            w.stop()
        for w in self.watchers:
            w.join(3)
        for c in self.finder.open:
            c.close()

    @staticmethod
    def busy_looking(text):
        return text.startswith(("Looking", "Trying"))

    # ---- from looks to a spot
    def tick(self):
        now, new = self.clock(), False
        for w in list(self.watchers):
            name = w.camera.name
            while w.looks:
                look = w.looks.popleft()
                if self.blinks.setdefault(name, gaze.Blinks())(look.open):
                    self.latest.pop(name, None)
                    continue
                self.latest[name], new = look, True
                if self.collect:
                    self.collect(name, look)
        if self.model and new:
            seen = {n: k.numbers for n, k in self.latest.items() if now - k.at < FRESH}
            spot = self.model.where(seen) if seen else None
            if spot is not None:
                self.spot, self.spot_at = self.steady(spot, now), now
                self.moved.emit()
        if self.spot is not None and now - self.spot_at > .4:
            self.spot = None
            self.steady.clear()
            self.moved.emit()
        self.hand()

    def hand(self):
        """The mouse: learning from clicks, and F8 for eye mouse."""
        clicked, jump = self.keys.pressed(0x01), self.keys.pressed(JUMP_KEY)
        if self.spot is None or not self.screen or self.pause_clicks:
            return
        if jump and self.eye_mouse:
            QCursor.setPos(self.place().toPoint())
        elif clicked and self.learn_clicks and self.keys.pointer_shown():
            self.clicked_at(QCursor.pos())

    def clicked_at(self, pos):
        g = self.screen.geometry()
        if g.contains(pos):
            truth = ((pos.x() - g.x()) / g.height(), (pos.y() - g.y()) / g.height())
            self.clicks += bool(self.model.nudge(self.spot, truth, min(max(2.5 * self.error, .12), .25)))

    def place(self):
        """The spot as a point on the desktop, kept on the screen."""
        g = self.screen.geometry()
        return QPointF(min(max(g.x() + self.spot[0] * g.height(), g.left()), g.right()), min(max(g.y() + self.spot[1] * g.height(), g.top()), g.bottom()))

    def use(self, model, error, screen):
        self.model, self.error, self.screen = model, error, screen
        self.steady = gaze.Steady(jump=min(max(error * .9, .04), .12))
        self.spot = None

    def save(self):
        g = self.screen.geometry()
        SAVED.write_text(f"{self.error:.4f} {g.width()}x{g.height()} {self.screen.name()}\n{self.model.text()}", encoding="utf-8")

    def load(self):
        """Last time's calibration, when the same screen and at least one of the cameras are there."""
        try:
            head, body = SAVED.read_text(encoding="utf-8").split("\n", 1)
            error, size, name = head.split(" ", 2)
            screen = next((s for s in QApplication.screens() if s.name() == name and f"{s.geometry().width()}x{s.geometry().height()}" == size), None)
            model = gaze.Gaze.read(body)
            if screen and set(model.eyes) & {w.camera.name for w in self.watchers}:
                self.use(model, float(error), screen)
                return True
        except FileNotFoundError:
            pass
        except Exception as e:
            log(f"last calibration not used: {type(e).__name__}: {e}")
        return False


def words(p, rect, text, px, col, flags=Qt.AlignCenter):
    f = QFont("Segoe UI")
    f.setPixelSize(max(int(px), 8))
    f.setWeight(QFont.DemiBold)
    p.setFont(f)
    p.setPen(col)
    p.drawText(rect, int(flags | Qt.TextWordWrap), text)


def cm_per_height(screen):
    mm = screen.physicalSize().height()
    return mm / 10 if 100 < mm < 1500 else None


def size_text(error, screen):
    """An error in screen heights, in words."""
    cm, px = cm_per_height(screen), error * screen.geometry().height() * screen.devicePixelRatio()
    return f"{error * cm:.1f} cm ({px:.0f} pixels)" if cm else f"{px:.0f} pixels"


class Full(QWidget):
    """A full screen window that closes with Esc."""
    done = Signal(object)

    def __init__(self, core, screen):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.core, self.finished = core, False
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setGeometry(screen.geometry())
        self.on = screen
        self.setCursor(Qt.BlankCursor)
        core.pause_clicks = True
        self.timer = QTimer(self, interval=16, timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self.step)
        self.timer.start()

    def open(self):
        self.showFullScreen()
        self.activateWindow()
        self.setFocus()

    def finish(self, result=None):
        if self.finished:
            return
        self.finished, self.core.pause_clicks = True, False
        self.timer.stop()
        self.leave()
        self.done.emit(result)
        self.close()

    def leave(self):
        pass

    def step(self):
        pass

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.finish()

    def closeEvent(self, e):
        self.finish()
        e.accept()


STILL, MOVE, TEST = "still", "move", "test"
ABOUT = {STILL: ("Look at each dot until it moves on", "Sit how you normally sit and keep your head still. This part takes about half a minute."),
         MOVE: ("Now move your head a little", "Keep looking at the dot while you slowly turn your head a little, about as much as when you nod. Don't lean to the side."),
         TEST: ("Last part: a small test", "Sit normally again, with your head still, and look at five more dots. This measures how exact it is.")}


def dots(wide):
    """(part, x, y) in screen heights, in an order that makes the eyes travel."""
    def spread(part, spots, seed):
        random.Random(seed).shuffle(spots)
        out = [spots.pop(0)]
        while spots:
            far = sorted(spots, key=lambda s: -math.dist(s, out[-1]))
            out.append(far[len(far) // 3])
            spots.remove(out[-1])
        return [(part, x * wide, y) for x, y in out]
    edge = (.04, .347, .653, .96)
    still = [(x, y) for x in edge for y in (.06, .353, .647, .94)]
    move = [(.5, .5), (.12, .15), (.88, .15), (.12, .85), (.88, .85), (.5, .12), (.5, .88), (.3, .5), (.7, .5)]
    test = [(.5, .48), (.2, .24), (.79, .27), (.23, .77), (.77, .74)]
    return spread(STILL, still, 4) + spread(MOVE, move, 2) + spread(TEST, test, 1)


class Calibrate(Full):
    """Shows dots, collects what the cameras see at each one, learns from it, and tests itself on five other dots."""
    GO, SETTLE = .45, .35
    TIME = {STILL: .8, MOVE: 1.8, TEST: .8}
    ENOUGH, LONGEST = 10, 5.0

    def __init__(self, core, screen):
        super().__init__(core, screen)
        g = screen.geometry()
        self.high, self.list = g.height(), dots(g.width() / g.height())
        self.at, self.began, self.waiting, self.got, self.rows, self.tests = 0, core.clock(), True, {}, [], []
        self.skipped, self.note = 0, ""
        core.collect = self.collect

    def leave(self):
        self.core.collect = None

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and self.waiting:
            self.waiting, self.began = False, self.core.clock()
        else:
            super().keyPressEvent(e)

    def looking(self):
        """True while the dot stands still and the eyes had time to get there."""
        return not self.waiting and not self.note and self.core.clock() - self.began > self.GO + self.SETTLE

    def collect(self, camera, look):
        if self.looking() and look.at > self.began + self.GO + self.SETTLE:
            self.got.setdefault(camera, []).append(look)

    def step(self):
        self.update()
        if self.waiting or self.note:
            return
        part = self.list[self.at][0]
        passed = self.core.clock() - self.began - self.GO - self.SETTLE
        most = max((len(v) for v in self.got.values()), default=0)
        if passed < self.TIME[part] or (most < self.ENOUGH and passed < self.LONGEST):
            return
        self.keep(part, most)
        self.at, self.began, self.got = self.at + 1, self.core.clock(), {}
        if self.at == len(self.list):
            self.note = "Learning your eyes..."
            self.repaint()
            QTimer.singleShot(30, self.learn)
        elif self.list[self.at][0] != part:
            self.waiting = True

    def keep(self, part, most):
        if most < 4:
            self.skipped += 1
            return
        spot = self.list[self.at][1:]
        for camera, looks in self.got.items():
            for c in gaze.chunks(looks, 5 if part == MOVE else 2):
                (self.tests if part == TEST else self.rows).append((camera, self.at, spot, c))

    @staticmethod
    def score(model, tests, only=None):
        """The average distance between the test dots and where it thought you looked, or None."""
        misses = []
        for d in {t[1] for t in tests}:
            mine = {}
            for camera, dot, spot, numbers in tests:
                if dot == d and (only is None or camera == only):
                    mine.setdefault(camera, []).append(numbers)
                    truth = spot
            spots = [s for i in range(2) if (s := model.where({c: n[i] for c, n in mine.items() if i < len(n)})) is not None]
            if spots:
                misses.append(float(np.linalg.norm(np.mean(spots, 0) - truth)))
        return float(np.mean(misses)) if len(misses) >= 3 else None

    def learn(self):
        try:
            model = gaze.Gaze.careful(self.rows)
            error = self.score(model, self.tests)
            alone = {c: self.score(model, self.tests, c) for c in model.eyes}
            guess = float(np.mean([e.error for e in model.eyes.values()]))
            final = gaze.Gaze.careful(self.rows + self.tests)    # the test dots help too, once the test is over
        except Exception as e:
            log(f"calibration failed: {type(e).__name__}: {e}")
            return self.finish({"problem": "The cameras lost your eyes too often. Check that both pictures below show your eyes, then try again."})
        result = {"model": final, "error": error or guess, "tested": error is not None, "alone": alone, "screen": self.on, "skipped": self.skipped}
        log(f"calibrated on {self.on.name()}: off by {size_text(result['error'], self.on)}"
            + ("" if error else " (own guess, too few test dots)") + f", {self.skipped} dots skipped")
        for c, e in model.eyes.items():
            log(f"  {c}: alone {size_text(alone[c], self.on) if alone[c] else '?'}, counts {model.share[c].round(2).tolist()}, settings {e.way}")
        self.finish(result)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), BACK)
        w, h = self.width(), self.height()
        if self.note:
            return words(p, QRectF(self.rect()), self.note, h * .035, INK)
        part, x, y = self.list[self.at]
        if self.waiting:
            title, text = ABOUT[part]
            words(p, QRectF(0, h * .3, w, h * .1), title, h * .045, INK)
            words(p, QRectF(w * .2, h * .41, w * .6, h * .14), text, h * .026, SOFT)
            words(p, QRectF(0, h * .6, w, h * .06), "Press Space to start", h * .03, ICE)
            words(p, QRectF(0, h * .9, w, h * .05), "Esc to stop", h * .02, SOFT)
            return
        passed = self.core.clock() - self.began
        here = QPointF(x * h, y * h)
        if passed < self.GO and self.at and self.list[self.at - 1][0] == part:
            t = passed / self.GO
            t = t * t * (3 - 2 * t)
            old = QPointF(self.list[self.at - 1][1] * h, self.list[self.at - 1][2] * h)
            here = old + (here - old) * t
        done = max(0., passed - self.GO - self.SETTLE)
        big = h * .022 * (1 - .55 * min(done / self.TIME[part], 1))    # shrinks, which pulls the eyes to its middle
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(53, 214, 255, 60))
        p.drawEllipse(here, big * 1.7, big * 1.7)
        p.setBrush(GREEN if done else ICE)
        p.drawEllipse(here, big, big)
        p.setBrush(BACK)
        p.drawEllipse(here, h * .003, h * .003)
        if done > self.TIME[part] + .4:
            away = QRectF(w * .2, h * (.7 if y < .6 else .2), w * .6, h * .1)
            words(p, away, "I can't see your eyes well. Face the camera and keep them open.", h * .026, RED)


class Bubble(QWidget):
    """A see-through ring that follows your eyes over every program. Clicks go through it."""

    def __init__(self, core):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.core, self.at, self.on = core, None, False
        self.timer = QTimer(self, interval=16, timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self.step)

    def turn(self, on):
        self.on = on
        self.timer.start() if on else self.timer.stop()
        if not on:
            self.hide()
        self.at = None

    def step(self):
        c = self.core
        if c.spot is None or c.pause_clicks:
            self.at = None
            return self.hide()
        goal = c.place()
        self.at = goal if self.at is None else self.at + (goal - self.at) * .35
        r = min(max(c.error * c.screen.geometry().height(), 34), 130)
        size = int(2 * r + 24)
        if self.width() != size:
            self.setFixedSize(size, size)
        self.move((self.at - QPointF(size / 2, size / 2)).toPoint())
        if not self.isVisible():
            self.show()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        m, r = QPointF(self.width() / 2, self.height() / 2), self.width() / 2 - 12
        g = QRadialGradient(m, r)
        g.setColorAt(0, QColor(53, 214, 255, 90))
        g.setColorAt(.5, QColor(53, 214, 255, 25))
        g.setColorAt(1, QColor(53, 214, 255, 45))
        p.setBrush(g)
        p.setPen(QPen(QColor(53, 214, 255, 210), 3))
        p.drawEllipse(m, r, r)


class Pop(Full):
    """A game: look at a bubble until it pops."""
    HOLD = .45

    def __init__(self, core, screen):
        super().__init__(core, screen)
        g, self.rng = screen.geometry(), random.Random()
        self.r = min(max(core.error * g.height() * 1.25, g.height() * .055), g.height() * .16)
        self.w, self.h = g.width(), g.height()
        self.bubbles, self.bursts, self.score, self.last = [], [], 0, core.clock()
        self.end = self.last + GAME_SECONDS
        for _ in range(5):
            self.add()

    def add(self):
        """A new bubble, away from the others and from where the eyes are now."""
        eyes = self.core.place() - QPointF(self.on.geometry().topLeft()) if self.core.spot is not None else QPointF(-999, -999)
        best = None
        for _ in range(30):
            spot = QPointF(self.rng.uniform(self.r, self.w - self.r), self.rng.uniform(self.r + self.h * .07, self.h - self.r))
            room = min([math.hypot(spot.x() - q.x(), spot.y() - q.y()) for q in [eyes] + [b["at"] for b in self.bubbles]])
            if best is None or room > best[0]:
                best = room, spot
        turn, speed = self.rng.uniform(0, 2 * math.pi), self.h * .03
        self.bubbles.append({"at": best[1], "go": QPointF(math.cos(turn), math.sin(turn)) * speed, "held": 0.0, "hue": self.rng.randrange(150, 330)})

    def step(self):
        now = self.core.clock()
        dt, self.last = min(now - self.last, .1), now
        if now < self.end:
            eyes = self.core.place() - QPointF(self.on.geometry().topLeft()) if self.core.spot is not None else None
            far = lambda b: math.hypot(b["at"].x() - eyes.x(), b["at"].y() - eyes.y())
            seen = min(self.bubbles, key=far) if eyes is not None else None
            if seen and far(seen) > self.r * 1.15:
                seen = None
            for b in list(self.bubbles):
                b["at"] += b["go"] * dt
                for low, high, get, flip in ((self.r, self.w - self.r, b["at"].x, "x"), (self.r + self.h * .07, self.h - self.r, b["at"].y, "y")):
                    if not low <= get() <= high:
                        inward = 1 if get() < low else -1
                        b["go"] = QPointF(inward * abs(b["go"].x()), b["go"].y()) if flip == "x" else QPointF(b["go"].x(), inward * abs(b["go"].y()))
                b["held"] = b["held"] + dt if b is seen else max(0., b["held"] - 2 * dt)
                if b["held"] > self.HOLD:
                    self.bubbles.remove(b)
                    self.bursts.append((now, b))
                    self.score += 1
                    self.add()
        self.bursts = [x for x in self.bursts if now - x[0] < .35]
        self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and self.core.clock() > self.end:
            self.score, self.end, self.last = 0, self.core.clock() + GAME_SECONDS, self.core.clock()
        else:
            super().keyPressEvent(e)

    def leave(self):
        log(f"bubble game: {self.score} popped")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), BACK)
        now = self.core.clock()
        for b in self.bubbles:
            t, r = b["held"] / self.HOLD, self.r * (1 - .12 * b["held"] / self.HOLD)
            g = QRadialGradient(b["at"] - QPointF(r * .3, r * .3), r * 1.3)
            g.setColorAt(0, QColor.fromHsv(b["hue"], 60, 255, 210))
            g.setColorAt(1, QColor.fromHsv(b["hue"], 200, 200, int(70 + 130 * t)))
            p.setBrush(g)
            p.setPen(QPen(QColor.fromHsv(b["hue"], 90, 255, 220), 2 + 5 * t))
            p.drawEllipse(b["at"], r, r)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 230))
            p.drawEllipse(b["at"], 4, 4)    # something small to look at
        p.setBrush(Qt.NoBrush)
        for start, b in self.bursts:
            t = (now - start) / .35
            p.setPen(QPen(QColor.fromHsv(b["hue"], 90, 255, int(255 * max(1 - t, 0))), 5))
            p.drawEllipse(b["at"], self.r * (1 + .7 * t), self.r * (1 + .7 * t))
        words(p, QRectF(30, 10, self.w / 2, self.h * .05), f"Popped: {self.score}", self.h * .03, INK, Qt.AlignLeft | Qt.AlignVCenter)
        words(p, QRectF(self.w / 2, 10, self.w / 2 - 30, self.h * .05), f"{max(0, math.ceil(self.end - now))} s    Esc to stop", self.h * .022, SOFT, Qt.AlignRight | Qt.AlignVCenter)
        if self.core.spot is None and now < self.end:
            words(p, QRectF(0, self.h * .9, self.w, self.h * .06), "I can't see your eyes", self.h * .026, RED)
        if now >= self.end:
            p.fillRect(self.rect(), QColor(4, 16, 28, 190))
            words(p, QRectF(0, self.h * .38, self.w, self.h * .1), f"You popped {self.score} bubbles with your eyes", self.h * .05, INK)
            words(p, QRectF(0, self.h * .52, self.w, self.h * .06), "Space to play again, Esc to close", self.h * .026, ICE)


class HeatMap:
    """Adds up where you look, then paints it over a picture of the screen. The picture stays in memory unless you save it."""

    def __init__(self, core):
        self.core, g = core, core.screen.geometry()
        self.high = 180
        self.grid = np.zeros((self.high, round(self.high * g.width() / g.height())), np.float32)
        self.back = core.screen.grabWindow(0).toImage().convertToFormat(QImage.Format_RGB888)

    def add(self):
        s = self.core.spot
        if s is not None:
            h, w = self.grid.shape
            self.grid[min(max(int(s[1] * h), 0), h - 1), min(max(int(s[0] * h), 0), w - 1)] += 1

    def picture(self):
        b = self.back
        w, h = b.width(), b.height()
        base = np.frombuffer(b.constBits(), np.uint8).reshape(h, b.bytesPerLine())[:, :w * 3].reshape(h, w, 3)
        heat = cv2.GaussianBlur(self.grid, (0, 0), max(self.core.error * self.high * .6, 4))
        heat = np.sqrt(heat / max(float(heat.max()), 1e-6))
        colors = cv2.cvtColor(cv2.applyColorMap((heat * 255).astype(np.uint8), cv2.COLORMAP_TURBO), cv2.COLOR_BGR2RGB)
        colors = cv2.resize(colors, (w, h), interpolation=cv2.INTER_LINEAR).astype(np.float32)
        much = cv2.resize(np.clip(heat * 1.4 - .15, 0, .7), (w, h), interpolation=cv2.INTER_LINEAR)[..., None]
        out = np.ascontiguousarray((base * (.75 * (1 - much)) + colors * much).astype(np.uint8))
        return QImage(out.data, w, h, 3 * w, QImage.Format_RGB888).copy()


class MapWindow(QWidget):
    def __init__(self, image):
        super().__init__()
        self.setWindowTitle("Where you looked")
        self.setStyleSheet(STYLE)
        self.image, box, row = image, QVBoxLayout(self), QHBoxLayout()
        view = QLabel(alignment=Qt.AlignCenter)
        view.setPixmap(QPixmap.fromImage(image.scaled(1200, 720, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
        self.text = QLabel("Red is where you looked longest. This isn't saved unless you press Save.")
        self.button = QPushButton("Save picture")
        self.button.clicked.connect(self.save)
        box.addWidget(view)
        row.addWidget(self.text, 1)
        row.addWidget(self.button)
        box.addLayout(row)

    def save(self):
        MAPS.mkdir(exist_ok=True)
        path = MAPS / f"{datetime.now():%Y-%m-%d %H-%M-%S}.png"
        self.text.setText(f"Saved: {path}" if self.image.save(str(path)) else "It couldn't be saved.")


STYLE = """QWidget { background: #04101c; color: #e4f6ff; font-family: "Segoe UI"; font-size: 15px; }
QPushButton { background: #0d2a40; border: 1px solid #1f5674; border-radius: 9px; padding: 11px 16px; font-weight: 600; }
QPushButton:hover { background: #143d5b; } QPushButton:checked { background: #0f6f6a; border-color: #3ce6a8; }
QPushButton:disabled { color: #4d6b7c; background: #081a28; border-color: #12303f; }
QPushButton#main { background: #1184ad; border-color: #35d6ff; } QPushButton#main:disabled { background: #081a28; border-color: #12303f; }
QPushButton#small { padding: 4px 10px; font-size: 13px; }"""


class Card(QWidget):
    """One camera: its picture with your irises marked, both eyes large, and how well it works."""

    def __init__(self, title):
        super().__init__()
        self.title, self.shown, self.lines, self.watcher = title, None, ("", INK), None
        self.setMinimumSize(420, 330)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def refresh(self, watcher):
        self.watcher = watcher
        if watcher:
            self.shown = watcher.preview
            if watcher.problem:
                self.lines = (watcher.problem, RED)
            elif not watcher.fps:
                self.lines = ("Starting...", SOFT)
            elif not watcher.face:
                self.lines = ("I can't see your face here", RED)
            elif watcher.light < 45:
                self.lines = ("It's dark. More light on your face helps a lot", RED)
            else:
                self.lines = (f"Sees your eyes, {watcher.fps:.0f} pictures a second", GREEN)
        else:
            self.shown, self.lines = None, ("No camera here", SOFT)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#071b2b"))
        p.drawRoundedRect(self.rect(), 14, 14)
        words(p, QRectF(16, 6, w - 32, 30), self.title, 16, INK, Qt.AlignLeft | Qt.AlignVCenter)
        words(p, QRectF(16, h - 34, w - 32, 28), self.lines[0], 14, self.lines[1], Qt.AlignLeft | Qt.AlignVCenter)
        if not self.shown:
            return
        rgb, irises, eyes = self.shown
        ph, pw = rgb.shape[:2]
        room = QRectF(16, 40, w - 32, h - 40 - 38 - 84)
        k = min(room.width() / pw, room.height() / ph)
        spot = QRectF(room.center().x() - pw * k / 2, room.top(), pw * k, ph * k)
        p.drawImage(spot, QImage(rgb.data, pw, ph, 3 * pw, QImage.Format_RGB888))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ICE, 2))
        for x, y, r in irises:
            p.drawEllipse(spot.topLeft() + QPointF(x * k, y * k), r * k + 1, r * k + 1)
        for i, e in enumerate(eyes or []):
            eh, ew = e.shape
            p.drawImage(QRectF(w / 2 + (-150 if i == 0 else 6), h - 118, 144, 72), QImage(e.data, ew, eh, ew, QImage.Format_Grayscale8))


class Window(QWidget):
    def __init__(self, opener=None):
        super().__init__()
        self.setWindowTitle("Bebop eye tracking")
        self.setStyleSheet(STYLE)
        self.core, self.bubble, self.child, self.map, self.map_window = Core(opener), None, None, None, None
        self.bubble = Bubble(self.core)
        self.cards = [Card("Camera 1"), Card("Camera 2")]
        self.note = QLabel(wordWrap=True)
        self.result = QLabel("Not calibrated yet. Sit normally, check that both pictures show your eyes, and press Calibrate.", wordWrap=True)
        self.result.setStyleSheet("font-size: 17px; font-weight: 600;")
        self.change = [QPushButton("Try another camera", objectName="small") for _ in self.cards]
        self.again = QPushButton("Find cameras", objectName="small")
        self.go = QPushButton("Calibrate on this screen", objectName="main")
        self.show_it = QPushButton("Show where I look", checkable=True)
        self.game = QPushButton("Pop bubbles with my eyes")
        self.heat = QPushButton("Heat map (20 seconds)")
        self.mouse = QPushButton("Eye mouse: F8 moves the pointer", checkable=True)
        self.clicks = QCheckBox("Get better from my mouse clicks, because you usually look where you click", checked=True)
        grid = QGridLayout(self)
        grid.setContentsMargins(20, 18, 20, 18)
        grid.setSpacing(12)
        for i, card in enumerate(self.cards):
            grid.addWidget(card, 0, i)
            grid.addWidget(self.change[i], 1, i, Qt.AlignLeft)
            self.change[i].clicked.connect(lambda _=False, i=i: self.core.swap(i))
        grid.addWidget(self.again, 1, 1, Qt.AlignRight)
        grid.addWidget(self.note, 2, 0, 1, 2)
        grid.addWidget(self.result, 3, 0, 1, 2)
        for row in ((self.go, self.show_it, self.game), (self.heat, self.mouse)):
            line = QHBoxLayout()
            for b in row:
                line.addWidget(b, 1)
            grid.addLayout(line, grid.rowCount(), 0, 1, 2)
        grid.addWidget(self.clicks, grid.rowCount(), 0, 1, 2)
        grid.setRowStretch(0, 1)
        self.resize(1040, 720)
        self.again.clicked.connect(self.core.start)
        self.go.clicked.connect(self.calibrate)
        self.show_it.toggled.connect(self.bubble.turn)
        self.game.clicked.connect(self.play)
        self.heat.clicked.connect(self.record)
        self.mouse.toggled.connect(lambda on: setattr(self.core, "eye_mouse", on))
        self.clicks.toggled.connect(lambda on: setattr(self.core, "learn_clicks", on))
        self.core.changed.connect(self.say)
        self.core.moved.connect(self.count)
        self.timer = QTimer(self, interval=66)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.loaded = False
        self.core.start()

    def say(self, text):
        self.note.setText(text)
        if not self.core.busy_looking(text) and not self.loaded and self.core.watchers:
            self.loaded = True
            if self.core.load():
                self.result.setText(f"Using your last calibration on {self.where_text()}. If a camera or your chair moved, calibrate again.")

    def where_text(self):
        s = QApplication.screens()
        return "this screen" if len(s) == 1 else f"screen {s.index(self.core.screen) + 1}" if self.core.screen in s else "a screen that is gone"

    def refresh(self):
        watchers, awake = self.core.watchers, self.isVisible() and not self.isMinimized() and not self.child
        for i, card in enumerate(self.cards):
            w = watchers[i] if i < len(watchers) else None
            if w:
                w.want_preview = awake
            if awake:
                card.refresh(w)
            self.change[i].setEnabled(bool(w) and not self.core.busy)
        if self.core.screen and self.core.screen not in QApplication.screens():
            self.core.model = self.core.screen = self.core.spot = None    # that monitor was unplugged
            self.result.setText("The screen you calibrated is gone. Calibrate again.")
        free = not self.child and not self.map
        self.again.setVisible(len(watchers) < 2)
        self.again.setEnabled(not self.core.busy and free)
        self.go.setEnabled(any(w.face for w in watchers) and free and not self.core.busy)
        for b in (self.show_it, self.game, self.heat, self.mouse):
            b.setEnabled(bool(self.core.model) and free)

    # ---- the things it can do
    def full(self, kind, screen, after):
        self.child = kind(self.core, screen)
        self.child.done.connect(after)
        self.child.open()

    def calibrate(self):
        self.full(Calibrate, self.screen(), self.calibrated)

    def calibrated(self, r):
        self.child = None
        if not r:
            return
        if "problem" in r:
            return self.result.setText(r["problem"])
        self.core.use(r["model"], r["error"], r["screen"])
        try:
            self.core.save()
        except OSError as e:
            log(f"calibration not saved: {e}")
        names = {w.camera.name: f"camera {i + 1}" for i, w in enumerate(self.core.watchers)}
        text = f"Ready. {'On the test dots it was' if r['tested'] else 'My own guess is that it is'} off by {size_text(r['error'], r['screen'])} on average."
        alone = [f"{names.get(c, c)} {size_text(e, r['screen'])}" for c, e in r["alone"].items() if e]
        if len(alone) > 1:
            text += f" Each camera alone: {', '.join(alone)}."
        if r["error"] > .13:
            text += " That's a lot. Light your face from the front, put a camera close to the screen, and calibrate again."
        self.result.setText(text)
        self.show_it.setChecked(True)

    def play(self):
        self.full(Pop, self.core.screen, self.played)

    def played(self, _):
        self.child = None

    def record(self):
        self.was_on = self.show_it.isChecked()
        self.show_it.setChecked(False)
        self.showMinimized()
        QTimer.singleShot(700, self.record_now)    # so this window isn't in the picture

    def record_now(self):
        if not self.core.model:
            return self.showNormal()
        self.map = HeatMap(self.core)
        QTimer.singleShot(MAP_SECONDS * 1000, self.recorded)

    def count(self):
        if self.map:
            self.map.add()

    def recorded(self):
        m, self.map = self.map, None
        self.showNormal()
        self.show_it.setChecked(self.was_on)
        if m is None or self.core.over:
            return
        if m.grid.sum() < 30:
            return self.note.setText("I didn't see your eyes long enough for a heat map.")
        self.map_window = MapWindow(m.picture())
        self.map_window.show()

    def closeEvent(self, e):
        self.timer.stop()
        self.core.timer.stop()
        self.bubble.turn(False)
        if self.map_window:
            self.map_window.close()
        if self.core.clicks:
            log(f"learned from {self.core.clicks} clicks, moved by {self.core.model.offset.round(3).tolist() if self.core.model else '?'}")
        self.core.shut()    # so the camera lights go off
        e.accept()
        QApplication.quit()


def main():
    CHECK.write_text(f"started {datetime.now():%Y-%m-%d %H:%M}, Python {sys.version.split()[0]}\n", encoding="utf-8")
    app = QApplication(sys.argv)
    try:
        for i, s in enumerate(app.screens()):
            g = s.geometry()
            log(f"screen {i + 1}: {s.name()} {g.width()}x{g.height()} at {g.x()},{g.y()}, scale {s.devicePixelRatio():g}, {s.physicalSize().height():.0f} mm high")
        win = Window()
    except Exception as e:
        log(f"could not start: {type(e).__name__}: {e}")
        QMessageBox.warning(None, "Bebop eye tracking", f"It couldn't start:\n{e}\n\nSend this to Claude.")
        return 1
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
