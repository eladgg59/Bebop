"""Bebop's looks: the normal one, and Overdrive, which he puts on when the user says "overdrive".

A look is only a set of colors plus three thin rings around his ball, so it costs next to nothing. The change itself is a ring of the new look
that grows over the old one for less than a second. Both pictures are made once, so nothing under it is drawn meanwhile."""
import difflib
import re

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

import actions

NAME = r"(?:the )?(?:over ?drive|over drive)(?: mode)?"
ON = re.compile(rf"(?:(?:go|switch|change|turn|get|put|kick|jump|shift)(?: me| us| yourself| it)?(?: in| on| to| into| over to)* |(?:activate|enable|engage|start|enter|initiate|open|launch|use|show) )?{NAME}(?: on| now| activate| engage)*")
OFF = re.compile(rf"(?:(?:turn|switch|shut) off|deactivate|disable|exit|leave|end|stop|quit|get out of|disengage|close) {NAME}|(?:turn|switch|shut) {NAME} off|{NAME} off|(?:go |switch |change |get )?back to (?:your |the )?normal(?: mode| look| self)?|(?:your )?normal (?:mode|look)(?: please)?")

NORMAL = {"accents": ["#35d6ff", "#4c8dff", "#3ce6a8", "#ffb84d", "#ff6f9f", "#b18cff"],
          "states": {"idle": "#35d6ff", "thinking": "#ffb84d", "speaking": "#3ce6a8", "working": "#b18cff", "alarm": "#ff6f9f"},
          "sky": ("#04101d", "#0c4a72", "#0b3358", "#0a4a55"), "frame": ((14, 46, 72, 205), (5, 20, 36, 215))}
OVERDRIVE = {"accents": ["#ff9a2e", "#ff5a36", "#ffd24d", "#ff3d6e", "#ff4fa3", "#ff7a45"],
             "states": {"idle": "#ff8a2a", "thinking": "#ffd24d", "speaking": "#ff4fa3", "working": "#ff4a2e", "alarm": "#ffffff"},
             "sky": ("#140609", "#6b1f12", "#4a0f2a", "#5a2a08"), "frame": ((66, 22, 18, 205), (28, 8, 14, 218))}


HEARD = re.compile(r"turn ?over,? ?drive,?(?: mode)?(?: over| off| of)?")    # what Whisper makes of "turn overdrive off"
IT = re.compile(r"(?:turn|switch|shut) (?:it|this|that)(?: back)? off(?: again)?|(?:stop|end|exit|disable|undo|deactivate|cancel) (?:it|this|that)|(?:turn|switch|change|put|go)(?: it)? back(?: again)?")


def wants(line, now=False, just=False):
    """"on", "off" or "". now: is it on? Then only its name ends it. just: was that the last thing he asked for, so that "turn it off" means this?"""
    t = actions.plain(line)
    t = " ".join("overdrive" if len(w) > 7 and w != "override" and difflib.SequenceMatcher(None, w, "overdrive").ratio() >= .8 else w for w in t.split())    # "overdirive off"
    t = re.sub(r"^(?:(?:sorry|wait|oh|i said|i meant|i mean|not that)\b[, ]*)+", "", t).strip(" ?!.")
    if now and (re.fullmatch(NAME, t) or HEARD.fullmatch(t) or just and IT.fullmatch(t)):
        return "off"
    return "off" if OFF.fullmatch(t) else "on" if ON.fullmatch(t) else ""


def wear(ui, on):
    """Changes the colors of bebop_hud. Everything reads them when it's drawn."""
    look = OVERDRIVE if on else NORMAL
    ui.ACCENTS[:] = look["accents"]
    for k, (word, _) in list(ui.STATES.items()):
        ui.STATES[k] = word, look["states"][k]
    ui.SKY, ui.FRAME = look["sky"], look["frame"]


def rings(p, w, h, t, level, col):
    """Three broken rings that turn against each other, around his ball."""
    mid, R = QPointF(w / 2, h * .47), min(w, h) * .355
    p.save()
    p.setBrush(Qt.NoBrush)
    for size, speed, parts, share, wide, alpha in ((1.10, 38, 3, .62, 2.2, 190), (1.145, -61, 7, .5, 1.4, 130), (1.19, 24, 2, .3, 3.0, 220)):
        r = R * (size + .03 * level)
        c = QColor(col); c.setAlpha(alpha)
        p.setPen(QPen(c, wide, Qt.SolidLine, Qt.FlatCap))
        box, step = QRectF(mid.x() - r, mid.y() - r, 2 * r, 2 * r), 360 / parts
        for i in range(parts):
            p.drawArc(box, round((t * speed + i * step) * 16), round(step * share * 16))
    p.restore()


class Wipe(QWidget):
    """Lies over the window while the look changes: the new picture grows out of the ball over the old one."""
    TIME = 850

    def __init__(self, hud, old, new, mid, col):
        super().__init__(hud)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.old, self.new, self.mid, self.col = old, new, QPointF(mid), QColor(col)
        self.far = max((QPointF(c) - self.mid).manhattanLength() for c in (hud.rect().topLeft(), hud.rect().topRight(), hud.rect().bottomLeft(), hud.rect().bottomRight()))
        self.setGeometry(hud.rect())
        self.since = QElapsedTimer(); self.since.start()
        self.clock = QTimer(self, interval=25, timeout=self.step); self.clock.start()
        self.show(); self.raise_()

    def step(self):
        if self.since.elapsed() >= self.TIME:
            self.clock.stop()
            self.hide()
            self.old = self.new = None
            return self.deleteLater()
        self.update()

    def paintEvent(self, e):
        if not self.old:
            return
        k = min(1.0, self.since.elapsed() / self.TIME)
        r = self.far * k * k * (3 - 2 * k)
        p = QPainter(self)
        p.drawPixmap(0, 0, self.old)
        hole = QPainterPath(); hole.addEllipse(self.mid, r, r)
        p.save(); p.setClipPath(hole); p.drawPixmap(0, 0, self.new); p.restore()
        p.setRenderHint(QPainter.Antialiasing)
        for wide, alpha in ((12, 50), (4, 235)):
            c = QColor(self.col); c.setAlpha(alpha)
            p.setPen(QPen(c, wide)); p.drawEllipse(self.mid, r, r)
