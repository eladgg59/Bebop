"""Bebop's desktop interface. Start it with "start Bebop.bat"."""
import yours
import copy
import importlib
import json
import math
import os
import re
import random
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path

import psutil
from PySide6.QtCore import QEvent, QLineF, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QIcon, QKeySequence,
                           QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPixmap, QRadialGradient,
                           QShortcut, QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMenu, QMessageBox, QTextEdit, QWidget

import abilities
import abilities_page
import actions
import airhands
import askfiles
import brains
import btd6
import modelpanel
import deals
import devtycoon
import energy
import fileball
import floats
import games
import hands
import honest
import ink
import music
import pccare
import people
import pc
import playany
import chessfriends
import sensors
import shortcuts
import sight
import skin
import skydive
import skylook
import skymap
import sounds
import speech
import tabletfront
import tellme
import webfind
import winapp

HERE = Path(__file__).parent
SAVE = HERE / "my layout.json"
ALARM = HERE / "alarm.wav"
ICON = HERE / "bebop.ico"
OWN_ALARMS = ["my alarm" + end for end in (".mp3", ".m4r", ".m4a", ".wav", ".ogg", ".flac")]    # The user's own sound, if he puts one in this folder
COLS, ROWS = 24, 16
MIN_W, MIN_H = 4, 3
INK, DIM = QColor("#e4f6ff"), QColor("#86a9bf")
ACCENTS = ["#35d6ff", "#4c8dff", "#3ce6a8", "#ffb84d", "#ff6f9f", "#b18cff"]
STATES = {"idle": ("Ready", "#35d6ff"), "thinking": ("Thinking", "#ffb84d"),
          "speaking": ("Answering", "#3ce6a8"), "working": ("Working", "#b18cff"),
          "alarm": ("Time's up", "#ff6f9f")}
SKY = "#04101d", "#0c4a72", "#0b3358", "#0a4a55"    # skin.py changes these, with ACCENTS and STATES
FRAME = (14, 46, 72, 205), (5, 20, 36, 215)
CARD_AGAIN = re.compile(r"(?:(?:yes|yeah|yep|sure|ok|okay|and|now)[, ]+)*(?:(?:make|create|show|give|draw)(?: me)? |put (?:it|that|this) (?:on|in) )(?:a |the |that )?card(?: (?:of|for|about|with|on) (?:it|that|this|him|her|them))?|(?:make|turn) (?:it|that|this) (?:into )?a card")
DEFAULT = [
    ["stats", 0, 0, 6, 6, 0], ["core", 6, 0, 12, 9, 0], ["clock", 18, 0, 6, 3, 0],
    ["timers", 18, 3, 6, 5, 3], ["brain", 0, 6, 6, 5, 5], ["todo", 18, 8, 6, 8, 2],
    ["commands", 0, 11, 6, 5, 1], ["chat", 6, 9, 8, 7, 0], ["music", 14, 9, 4, 4, 4],
    ["activity", 14, 13, 4, 3, 1],
]


def color(value, alpha=255):
    c = QColor(value)
    c.setAlpha(alpha)
    return c


def font(px, bold=False):
    f = QFont(FAMILY)
    f.setPixelSize(max(9, int(px)))
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def text(p, rect, s, px=14, col=INK, flags=Qt.AlignLeft | Qt.AlignVCenter, bold=False):
    f = font(px, bold)
    p.setFont(f)
    p.setPen(QColor(col))
    p.drawText(QRectF(rect), int(flags), QFontMetricsF(f).elidedText(str(s), Qt.ElideRight, QRectF(rect).width()))


def night(w, h, ratio):
    """The dark blue picture with stars behind everything."""
    pic = QPixmap(round(w * ratio), round(h * ratio))
    pic.setDevicePixelRatio(ratio)
    q = QPainter(pic)
    q.setRenderHint(QPainter.Antialiasing)
    q.fillRect(0, 0, w, h, QColor(SKY[0]))
    for x, y, r, c in ((.5, .3, .6, SKY[1]), (.05, 1, .5, SKY[2]), (1, .9, .45, SKY[3])):
        g = QRadialGradient(QPointF(w * x, h * y), w * r)
        g.setColorAt(0, color(c, 190)); g.setColorAt(1, color(c, 0))
        q.fillRect(0, 0, w, h, g)
    rnd = random.Random(7)
    q.setPen(Qt.NoPen)
    for _ in range(170):
        q.setBrush(QColor(170, 225, 255, rnd.randint(20, 95)))
        s = rnd.uniform(.5, 1.4)
        q.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(0, h)), s, s)
    q.end()
    return pic


def plain(edit, bg=0):
    """Dark, see-through colours for a text box."""
    pal = edit.palette()
    pal.setColor(QPalette.Base, QColor(6, 24, 42, bg))
    pal.setColor(QPalette.Text, INK)
    pal.setColor(QPalette.PlaceholderText, DIM)
    pal.setColor(QPalette.Highlight, QColor("#1b6f96"))
    edit.setPalette(pal)
    return edit


# ---------------------------------------------------------------- panels

class Panel(QWidget):
    """A box on the grid. It draws its frame and handles moving and resizing."""
    title = "Panel"
    floating = None    # the window around it, when it's a card on the screen
    still = False    # True while a picture of it is made for the clipboard: then no buttons
    guest = False    # only there for a card, not part of his layout

    def __init__(self, hud, item):
        super().__init__(hud)
        self.hud, self.item = hud, item
        self.hits, self.drag, self.framed = [], None, None
        self.setMouseTracking(True)
        self.build()

    kind = property(lambda s: s.item[0])
    accent = property(lambda s: QColor(ACCENTS[s.item[5] % len(ACCENTS)]))
    editing = property(lambda s: s.hud.editing and not s.floating)

    def spot(self, at):
        """A spot of this box as a spot of Bebop's window, for menus."""
        return self.hud.mapFromGlobal(self.mapToGlobal(at.toPoint()))

    def build(self): pass
    def draw(self, p, r): pass
    def place(self, r): pass
    def tick(self): self.update()

    def body(self):
        return QRectF(16, 42, self.width() - 32, self.height() - 56)

    def resizeEvent(self, e):
        self.place(self.body())

    def button(self, p, rect, label, action, col=None, px=14):
        c = QColor(col or self.accent)
        hover = rect.contains(QPointF(self.mapFromGlobal(self.cursor().pos()))) and not self.editing
        p.setPen(QPen(color(c, 170 if hover else 80), 1))
        p.setBrush(color(c, 60 if hover else 22))
        p.drawRoundedRect(rect, 7, 7)
        room = rect.width() - 8
        while px > 10 and QFontMetricsF(font(px)).horizontalAdvance(label) > room:
            px -= 1
        text(p, rect.adjusted(3, 0, -3, 0), label, px, INK, Qt.AlignCenter)
        self.hits.append((QRectF(rect), action))

    def frame(self):
        """The box behind the panel and its outline. Drawn once for each size and color, not for every picture."""
        w, h, c, k, ratio = self.width(), self.height(), self.accent, 14, self.devicePixelRatioF()
        solid = self.testAttribute(Qt.WA_OpaquePaintEvent)    # then the window behind it is part of the picture
        sky = (self.floating or self.hud).sky() if solid else None
        key = w, h, c.rgba(), FRAME, ratio, self.editing, solid and (self.x(), self.y(), sky.cacheKey())
        if self.framed and self.framed[0] == key:
            return self.framed[1:]
        path = QPainterPath()   # one cut corner, top right
        path.addRoundedRect(QRectF(1, 1, w - 2, h - 2), 9, 9)
        cut = QPainterPath()
        cut.moveTo(w - k, 0); cut.lineTo(w, 0); cut.lineTo(w, k); cut.closeSubpath()
        path = path.subtracted(cut)
        pic = QPixmap(round(w * ratio), round(h * ratio))
        pic.setDevicePixelRatio(ratio)
        pic.fill(Qt.transparent)
        p = QPainter(pic)
        p.setRenderHint(QPainter.Antialiasing)
        if solid:
            p.drawPixmap(-self.x(), -self.y(), sky)
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, QColor(*FRAME[0])); g.setColorAt(1, QColor(*FRAME[1]))
        p.setBrush(g)
        p.setPen(QPen(color(c, 220 if self.editing else 95), 1.3))
        p.drawPath(path)
        p.setPen(QPen(c, 2.4))
        p.drawLine(QPointF(16, 1.5), QPointF(16 + min(60, w * .25), 1.5))
        p.end()
        self.framed = key, pic, path
        return pic, path

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h, c = self.width(), self.height(), self.accent
        whole = bool(self.floating and self.floating.whole)    # over the whole screen there's no frame, which saves a lot of drawing
        if whole:
            if not (self.map and self.ball):    # that view has a background of its own
                p.drawPixmap(0, 0, self.floating.sky())
        else:
            pic, path = self.frame()
            p.drawPixmap(0, 0, pic)
        if self.title:
            text(p, QRectF(16, 9, w - 32 - (62 if self.editing else 30 if self.floating else 0), 26), self.title, 15, c.lighter(125), bold=True)
        self.hits = []
        p.save()
        if not whole:
            p.setClipPath(path)
        self.draw(p, self.body())
        p.restore()
        if self.floating and not self.still:
            x = self.close_box()
            text(p, x, "×", 21, DIM, Qt.AlignCenter)
            self.hits.append((x, self.floating.close_card))
        if self.editing:
            p.setPen(Qt.NoPen); p.setBrush(QColor(3, 14, 26, 90)); p.drawPath(path)
            p.setBrush(c); p.setPen(QPen(INK, 1.2)); p.drawEllipse(self.color_dot())
            x = self.close_box()
            p.setBrush(QColor("#5a1f33")); p.drawEllipse(x)
            i = x.adjusted(7, 7, -7, -7)
            p.setPen(QPen(INK, 2)); p.drawLine(i.topLeft(), i.bottomRight()); p.drawLine(i.topRight(), i.bottomLeft())
            p.setPen(Qt.NoPen); p.setBrush(c)
            for q in (QRectF(w / 2 - 16, h - 6, 32, 4), QRectF(w / 2 - 16, 2, 32, 4),
                      QRectF(2, h / 2 - 16, 4, 32), QRectF(w - 6, h / 2 - 16, 4, 32)):
                p.drawRoundedRect(q, 2, 2)
            p.setPen(QPen(c, 2.5))
            p.drawLine(QPointF(w - 16, h - 6), QPointF(w - 6, h - 16))
            p.drawLine(QPointF(w - 10, h - 6), QPointF(w - 6, h - 10))

    def close_box(self): return QRectF(self.width() - 40, 9, 24, 24)
    def color_dot(self): return QRectF(self.width() - 70, 11, 20, 20)

    # mouse: use the panel normally, or move and resize it in edit mode
    def edges(self, pos):
        x, y, m = pos.x(), pos.y(), 12
        return ("l" if x < m else "r" if x > self.width() - m else "") + ("t" if y < m else "b" if y > self.height() - m else "")

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if not self.editing:
            for rect, action in reversed(self.hits):
                if rect.contains(e.position()):
                    action()
                    self.update()
                    return
            if self.floating:
                self.floating.hold(e.globalPosition().toPoint())
            return
        if self.close_box().contains(e.position()):
            return self.hud.remove(self)
        if self.color_dot().contains(e.position()):
            self.hud.remember()
            self.item[5] = (self.item[5] + 1) % len(ACCENTS)
            self.hud.save()
            return self.update()
        self.drag = (self.edges(e.position()), e.globalPosition(), QRect(self.geometry()), copy.deepcopy(self.hud.layout_items()))
        self.raise_()

    def mouseMoveEvent(self, e):
        if self.floating and e.buttons() & Qt.LeftButton:
            return self.floating.drag_to(e.globalPosition().toPoint())
        if not self.editing:
            hot = any(r.contains(e.position()) for r, _ in self.hits)
            self.setCursor(Qt.PointingHandCursor if hot else Qt.ArrowCursor)
            return self.update()
        if not self.drag:
            ed = self.edges(e.position())
            self.setCursor({"": Qt.SizeAllCursor, "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor, "t": Qt.SizeVerCursor,
                            "b": Qt.SizeVerCursor, "lt": Qt.SizeFDiagCursor, "rb": Qt.SizeFDiagCursor}.get(ed, Qt.SizeBDiagCursor))
            return
        ed, start, geo, before = self.drag
        d = (e.globalPosition() - start).toPoint()
        if ed:
            self.hud.try_resize(self, ed, d, before)
        else:
            self.move(geo.topLeft() + d)
            self.hud.preview_move(self, self.hud.mapFromGlobal(e.globalPosition()).toPoint())

    def mouseReleaseEvent(self, e):
        if self.floating:
            return self.floating.let_go()
        if self.drag:
            ed, _, _, before = self.drag
            self.drag = None
            self.hud.finish_drag(self, bool(ed), before)

    def leaveEvent(self, e):
        self.update()


class Core(Panel):
    title = ""

    def build(self):
        self.t, self.level = 0.0, 0.2
        self.energy = energy.Energy()    # his own ball, while the file ball is off
        self.wave = [random.random() for _ in range(96)]
        self.looks, self.every = 0, 33
        self.clock = QTimer(self, interval=33, timeout=self.step)
        self.clock.start()

        # the file ball
        self.M, self.zoom, self.push, self.goal = fileball.START, 1.0, (0.0, 0.0), None
        self.picked, self.over, self.trail, self.first, self.rows = None, None, [], 0, []
        self.marked = []    # what he found for a question
        self.grab, self.moved, self.mid = None, 0.0, None
        self.comb, self.known, self.carry, self.same, self.counts, self.calm = None, None, [], 0, {}, 1
        self.slow, self.frames, self.since = 0.0, 0, 0.0
        circle = [(math.cos(i * math.tau / 40), math.sin(i * math.tau / 40)) for i in range(41)]
        self.globe = [[(a * math.sqrt(1 - y * y), y, b * math.sqrt(1 - y * y)) for a, b in circle] for y in (-.7, -.36, 0, .36, .7)] + \
                     [[(a * math.cos(q), b, a * math.sin(q)) for a, b in circle] for q in (0, math.pi / 4, math.pi / 2, math.pi * .75)]
        self.moves, self.shown, self.deaf, self.saw = airhands.Moves(), [], 0.0, None    # hands in the air: their moves, where they are, and until when pinches are ignored
        self.find = plain(QLineEdit(self), 170)
        self.find.setFrame(False)
        self.find.setPlaceholderText("Find a file")
        self.find.setTextMargins(10, 0, 10, 0)
        self.find.setFont(font(14))
        self.find.returnPressed.connect(self.search)
        self.find.hide()

    def tick(self): pass

    ball = property(lambda s: s.hud.ball if s.hud.files and (s.hud.look == "all" or s.hud.map) else None)
    map = property(lambda s: s.hud.map if s.hud.look != "all" else None)    # the calm view: only some groups at a time
    least = property(lambda s: min(.7, 1.35 / s.map.far) if s.map and s.map.far else .7)    # how far he can go out: until everything around the ball is in sight
    roomy = property(lambda s: s.width() >= 480 and s.height() >= 270)

    def place(self, r):
        self.find.setGeometry(14, 14, 170, 30)

    def step(self):
        where = self.floating or self.hud    # his window, or the card over the whole screen
        if not self.isVisible() or where.isMinimized():
            return self.clock.setInterval(200)
        self.looks += 1
        if not where.seen or self.looks % 10 == 0:    # behind a game or another window nobody sees him, so he doesn't draw
            where.look_around()
            if not where.seen:
                return self.clock.setInterval(200)
        if self.clock.interval() == 200:
            self.clock.setInterval(self.every)
        solid = not self.editing    # then the window doesn't draw itself again behind every picture
        if solid != self.testAttribute(Qt.WA_OpaquePaintEvent):
            self.setAttribute(Qt.WA_OpaquePaintEvent, solid)
        s = self.hud.state
        if self.find.isVisible() != bool(self.ball and self.roomy):
            self.find.setVisible(not self.find.isVisible())
        if self.ball:
            self.roll({"thinking": .02, "working": .02}.get(s, .004))
        self.t += {"thinking": .05, "working": .05}.get(s, .016) * self.clock.interval() / 33    # the same speed with fewer pictures
        goal = {"speaking": .9, "alarm": 1, "thinking": .5, "working": .5}.get(s, .16)
        self.level = goal if abs(goal - self.level) < .002 else self.level + (goal - self.level) * .12
        if self.level != goal or self.ball or self.editing or self.floating or self.hud.overdrive or not self.energy.still:
            return self.update()
        w, h = self.width(), self.height()    # calm: only the ball moves, so only that part is drawn and sent to the screen
        d = min(w, h) * .53
        self.update(QRect(int(w / 2 - d), int(h * .47 - d), int(2 * d) + 1, int(2 * d) + 1))

    # ---- the file ball: drag spins it, the wheel zooms, a click picks a file
    def roll(self, idle):
        if not self.map and self.picked and self.picked not in self.ball.files:    # it was looked through again
            self.picked = next((f for f in self.ball.files if f.path == self.picked.path), None)
            self.trail, self.over = [], None
        if self.goal:
            there = self.map.node_of(self.goal) if self.map else self.goal
            x, y, z = fileball.at(self.M, there.p) if there and there.p else (0, 0, 1)
            angle, d = math.acos(max(-1.0, min(1.0, z))), math.hypot(x, y)
            if angle < .01:
                self.goal = None
            else:
                self.M = fileball.turn(self.M, *((y / d, -x / d, 0) if d > 1e-4 else (0, 1, 0)), angle * .14)
        elif not self.grab:
            dx, dy = self.push
            if abs(dx) + abs(dy) > .0006:
                self.spin(dx, dy)
                self.push = dx * .93, dy * .93
            elif not self.picked and not self.over and not self.editing and not self.moves.holding:
                self.spin(idle, 0)

    def spin(self, dx, dy):
        d = math.hypot(dx, dy)
        if d > 1e-6:
            self.M = fileball.turn(self.M, dy / d, dx / d, 0, d)

    def pick(self, f, back=False):
        if f and self.picked and f is not self.picked and not back:
            self.trail.append(self.picked)
        if not f:
            self.trail, self.marked = [], []
        self.picked = self.goal = f
        self.push, self.first, self.over, self.since = (0.0, 0.0), 0, None, time.monotonic()
        if self.map:
            self.meet()
            there = self.map.node_of(f)
            if there and math.hypot(*there.p) > 1.2:    # what is further out stays where it is, instead of coming in front of the ball
                self.goal = None
        self.update()

    def meet(self, others=()):
        """In the calm view the picked file's connections come to it, also when they weren't there yet."""
        f = self.picked
        self.map.guests, self.rows = [f] if isinstance(f, skymap.Node) and f not in self.map.nodes else [], []
        if isinstance(f, fileball.File):
            self.rows = self.hud.goes_with(f)
            self.map.visit(f, list(others) or [r[0] for r in self.rows if r[1] != fileball.FOLDER][:8])

    def touch(self, thing):
        """A click or a pinch on something: files and games are picked, folders are opened."""
        if not isinstance(thing, skymap.Node):
            return self.pick(thing)
        if thing.kind == "file":
            self.map.files[thing.file.path] = thing    # one file can be there twice, and he means this one
            self.pick(thing.file)
        elif thing.kind == "game":
            self.pick(thing)
        elif thing.kind != "title":
            self.hud.go_into(thing)

    def activate(self):
        """What a double click or a double pinch does with the picked file or game."""
        if isinstance(self.picked, skymap.Node):
            self.hud.play(self.picked.game)
        elif self.picked:
            self.hud.open_file(self.picked)

    def mouseDoubleClickEvent(self, e):
        inside = any(r.contains(e.position()) for r, _ in self.hits) or self.picked and self.side().contains(e.position())
        if self.map and not self.editing and e.button() == Qt.LeftButton and self.picked and time.monotonic() - self.since < .7 and not inside:
            return self.activate()
        super().mouseDoubleClickEvent(e)

    def search(self):
        hits = self.hud.look_for(self.find.text()) if self.map else self.ball.find(self.find.text()) if self.ball else []
        if hits:    # Enter again goes to the next one
            self.pick(hits[(hits.index(self.picked) + 1) % len(hits)] if self.picked in hits else hits[0])
        elif self.find.text().strip():
            self.hud.note("No file on the ball is called " + self.find.text().strip()[:40])

    def under(self, pos, reach=11):
        best = None
        if self.map:
            for n in self.map.nodes + self.map.guests + [n for n in self.map.wide if n.lit > .3]:
                if n.spot and n.spot[2] > -.15 and n.kind != "title":
                    d = math.hypot(n.spot[0] - pos.x(), n.spot[1] - pos.y()) - (13 if n.hub else 5) - n.spot[2] * 3
                    if d < reach:
                        best, reach = n, d
            return best
        for f in self.ball.files:
            if f.spot and f.spot[2] > -.1:
                d = math.hypot(f.spot[0] - pos.x(), f.spot[1] - pos.y()) - f.spot[2] * 4
                if d < reach:
                    best, reach = f, d
        return best

    def side(self):
        """The box with what the picked file belongs to."""
        w = min(270, self.width() * .42)
        if isinstance(self.picked, skymap.Node):    # a game needs little room
            return QRectF(self.width() - w - 12, 52, w, 132)
        return QRectF(self.width() - w - 12, 52, w, self.height() - 64)

    def mousePressEvent(self, e):
        if self.editing or not self.ball or e.button() != Qt.LeftButton:
            return super().mousePressEvent(e)
        self.find.clearFocus()
        if any(r.contains(e.position()) for r, _ in self.hits):
            return super().mousePressEvent(e)
        if self.picked and self.side().contains(e.position()):
            return
        self.grab, self.moved, self.push, self.goal = e.position(), 0.0, (0.0, 0.0), None

    def mouseMoveEvent(self, e):
        if self.editing or not self.ball:
            return super().mouseMoveEvent(e)
        if self.grab:
            d = e.position() - self.grab
            self.moved += math.hypot(d.x(), d.y())
            self.grab = e.position()
            if self.moved > 5 and self.mid:
                self.push = d.x() / self.mid[2], -d.y() / self.mid[2]
                self.spin(*self.push)
                self.setCursor(Qt.ClosedHandCursor)
            return
        on_box = self.picked and self.side().contains(e.position())
        hot = any(r.contains(e.position()) for r, _ in self.hits)
        self.over = None if on_box or hot else self.under(e.position())
        self.setCursor(Qt.PointingHandCursor if hot or self.over else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if not self.grab:
            return super().mouseReleaseEvent(e)
        self.grab = None
        if self.ball and self.moved <= 5:
            self.touch(self.under(e.position()))
        self.setCursor(Qt.ArrowCursor)

    def leaveEvent(self, e):
        self.over = None
        super().leaveEvent(e)

    # ---- the same with hands in the air. They only reach this panel, so never Allow, Stop or the text boxes
    def on_hands(self, line):
        """line: what the camera helper saw in one picture, or None when hands don't count now."""
        if not line or not self.ball or not self.mid or self.editing or self.grab:
            self.moves.clear()
            if self.shown:
                self.shown, self.over = [], None
            return
        w, h = self.width(), self.height()
        # the edges of the camera's picture are hard to reach, so the middle part is the whole panel
        spot = lambda x, y: (max(0.0, min(w, (x - .14) / .72 * w)), max(0.0, min(h, (y - .14) / .66 * h)))
        self.shown = [(spot(o["x"], o["y"]), o["pinch"], [spot(*q) for q in o["points"]]) for o in line["hands"]]
        listed = lambda x, y: bool(self.picked and self.side().contains(QPointF(x, y)))
        for what, *v in self.moves.update([(o["id"], *s[0], o["pinch"]) for o, s in zip(line["hands"], self.shown)], line["t"], w, listed):
            if what == "tap":
                self.tap(*v)
            elif what == "zoom":
                self.zoom = max(self.least, min(4.5, self.zoom * v[0]))
            elif what == "scroll":
                self.saw = (self.saw or 0) - v[0] / 24    # quicker than the hand, because lists are long
                step = int(self.saw)
                self.first, self.saw = max(0, min(self.first + step, max(0, len(self.rows) - 3))), self.saw - step
            else:
                push = v[0] / self.mid[2], -v[1] / self.mid[2]
                self.goal = None
                if what == "turn":
                    self.push = (0.0, 0.0)
                    self.spin(*push)
                else:
                    self.push = push
        free = [s[0] for s in self.shown if not s[1]]
        if free and not self.moves.holding:
            at = QPointF(*free[0])
            self.over = None if listed(*free[0]) else self.under(at, 30)
        elif not self.shown:
            self.over = None

    def tap(self, x, y, twice):
        """A quick pinch: picks the file there, or presses what is there. The second one in a row opens the file from the first."""
        now = time.monotonic()
        if now < self.deaf:
            return
        at = QPointF(x, y)
        if twice and self.picked:
            self.deaf, self.moves.opens = now + 1.5, self.moves.opens + 1
            return self.activate()
        press = next((fn for r, fn in reversed(self.hits) if r.contains(at)), None) if y > 50 else None    # not the switches at the top
        if press:
            files = self.picked
            press()
            if self.picked is files:    # it was a button, so a second pinch must not open anything
                self.deaf, self.moves.last = now + 1, None
            return
        if self.picked and self.side().contains(at):
            self.moves.last = None
            return
        f = self.under(at, 34)
        if f:
            self.touch(f)
            if isinstance(f, skymap.Node) and f.kind not in ("file", "game"):    # he went into a folder: the next pinch is a new one
                self.moves.last = None
        else:
            self.moves.last = None
            if self.picked:
                self.pick(None)

    def draw_hands(self, p, c):
        for (x, y), pinch, points in self.shown:
            col = QColor("#ffe27a") if pinch else c.lighter(135)
            if len(points) == 21:
                p.setPen(QPen(color(col, 95), 1.6)); p.drawLines([QLineF(*points[a], *points[b]) for a, b in airhands.BONES])
                p.setPen(Qt.NoPen); p.setBrush(color(col, 190))
                for q in points:
                    p.drawRect(QRectF(q[0] - 2, q[1] - 2, 4, 4))
            p.setBrush(Qt.NoBrush); p.setPen(QPen(col, 2.2)); p.drawEllipse(QPointF(x, y), *(8, 8) if pinch else (15, 15))
            self.corners(p, QRectF(x - 21, y - 21, 42, 42), col, 8, 1.8)

    def wheelEvent(self, e):
        if self.editing or not self.ball:
            return super().wheelEvent(e)
        way = e.angleDelta().y() / 120
        if self.picked and self.side().contains(e.position()):
            self.first = max(0, min(self.first - round(way * 2), len(self.rows) - 3))
        else:
            self.zoom = max(self.least, min(4.5, self.zoom * 1.13 ** way))
        self.update()

    def tag(self, p, taken, s, x, y, px, col, force=False, bold=False):
        """A name next to a dot, in a small frame, left out if it would cover another name."""
        s = s if len(s) < 34 else s[:20] + "…" + s[-11:]
        tw = QFontMetricsF(font(px, bold)).horizontalAdvance(s) + 18
        r = QRectF(max(4, min(self.width() - tw - 4, x - tw / 2)), y - 10, tw, 20)
        if not force and any(r.intersects(o) for o in taken):
            return
        taken.append(r)
        p.setPen(Qt.NoPen); p.setBrush(QColor(2, 12, 22, 215)); p.drawRect(r)
        self.corners(p, r, QColor(col), 5, 1.4)
        text(p, r, s, px, col, Qt.AlignCenter, bold)

    @staticmethod
    def corners(p, r, col, size, thick):
        """Four corner marks around a box, like a camera's focus."""
        p.setPen(QPen(col, thick))
        lines = []
        for x, dx in ((r.left(), size), (r.right(), -size)):
            for y, dy in ((r.top(), size), (r.bottom(), -size)):
                lines += [QLineF(x, y, x + dx, y), QLineF(x, y, x, y + dy)]
        p.drawLines(lines)

    def decoded(self, s, since):
        """A name that types itself out of random signs for a moment."""
        sure = int((time.monotonic() - since) * 45)
        return s if sure >= len(s) else s[:sure] + "".join(random.choice("01<>/#%+=") for _ in s[sure:])

    def hexes(self, w, h):
        """The faint honeycomb behind the ball. Drawn once for each size."""
        ratio = self.devicePixelRatioF()
        if not self.comb or self.comb[0] != (w, h, ratio):
            pic = QPixmap(round(w * ratio), round(h * ratio))
            pic.setDevicePixelRatio(ratio)
            pic.fill(Qt.transparent)
            q = QPainter(pic)
            q.setRenderHint(QPainter.Antialiasing)
            size = 17
            for row in range(int(h / (size * 1.5)) + 2):
                for k in range(int(w / (size * 1.732)) + 2):
                    x, y = (k + row % 2 / 2) * size * 1.732, row * size * 1.5
                    far = math.hypot((x - w / 2) / w, (y - h / 2) / h) * 2
                    q.setPen(QPen(QColor(60, 210, 255, max(5, int(34 - 26 * far))), 1))
                    q.drawPolyline([QPointF(x + size * math.sin(a * math.pi / 3), y - size * math.cos(a * math.pi / 3)) for a in range(4)])
            q.end()
            self.comb = (w, h, ratio), pic
        return self.comb[1]

    def draw_files(self, p, c, label):
        start = time.perf_counter()
        w, h, ball, on, me, t = self.width(), self.height(), self.ball, self.hud.links_on, self.picked, time.monotonic()
        box = self.side()
        goal = ((box.x() if me else w) / 2, h * .485, min(box.x() if me else w, h * .98) * .385 * self.zoom)
        self.mid = goal if not self.mid else tuple(a + (b - a) * .2 for a, b in zip(self.mid, goal))
        cx, cy, R = self.mid
        p.drawPixmap(0, 0, self.hexes(w, h))
        g = QRadialGradient(QPointF(cx, cy), R * 1.6)
        g.setColorAt(0, color(c, 62)); g.setColorAt(.55, color(c, 30)); g.setColorAt(.66, color(c, 12)); g.setColorAt(1, color(c, 0))
        p.setPen(Qt.NoPen); p.setBrush(g); p.drawRect(QRectF(0, 0, w, h))
        self.draw_rings(p, c, cx, cy, R)

        m0, m1, m2, m3, m4, m5, m6, m7, m8 = self.M
        k = R * .96 * 3.6
        for f in ball.files:
            x, y, z = f.p
            Z = m6 * x + m7 * y + m8 * z
            s = k / (3.6 - Z)
            f.spot = cx + (m0 * x + m1 * y + m2 * z) * s, cy + (m3 * x + m4 * y + m5 * z) * s, Z
        # the wire globe behind the files
        for front in (False, True):
            wires = []
            for ring in self.globe:
                last = None
                for x, y, z in ring:
                    Z = m6 * x + m7 * y + m8 * z
                    s = k * .985 / (3.6 - Z)
                    now = cx + (m0 * x + m1 * y + m2 * z) * s, cy + (m3 * x + m4 * y + m5 * z) * s
                    if last and (Z > 0) == front:
                        wires.append(QLineF(*last, *now))
                    last = now
            p.setPen(QPen(color(c, 46 if front else 18), 1)); p.drawLines(wires)

        self.rows = ball.related(me, on) if me else []
        lit = {id(r[0]) for r in self.rows} | {id(me)}
        looks = {fileball.USES: ("#ffffff", 1.4, Qt.SolidLine), fileball.NAME: ("#ff4fd8", 1.1, Qt.DotLine), fileball.FOLDER: (None, 1.0, Qt.SolidLine)}
        crowd = len(ball.files) > 500
        many, inside = {}, self.zoom > 1.2
        for a, b, kind in ball.links:    # lines that look the same are drawn together, which is much faster
            if kind not in on:
                continue
            (ax, ay, az), (bx, by, bz) = a.spot, b.spot
            z = az + bz
            if crowd and (z < -.2 and kind != fileball.USES or z < .5 and kind == fileball.NAME) or inside and (ax < 0 > bx or ax > w < bx or ay < 0 > by or ay > h < by):
                continue
            deep = int((z + 2) * 1.249)
            key = kind, a.color if kind == fileball.FOLDER else "", deep
            if key in many: many[key].append(QLineF(ax, ay, bx, by))
            else: many[key] = [QLineF(ax, ay, bx, by)]
        for (kind, col, deep), lines in many.items():
            tint, thick, style = looks[kind]
            self.uses()
            strong = ((28 + deep * 30) * self.calm if kind == fileball.USES else 10 + deep * 26) * (.2 if me else 1)
            p.setPen(QPen(color(tint or col, int(strong)), thick, style)); p.drawLines(lines)
        if fileball.USES in on:    # data running along the links
            run, bits = t * .55, []
            uses = [(me, r[0]) for r in self.rows if r[1] == fileball.USES] if me else self.uses()
            for i, (a, b) in enumerate(uses):
                q = (run + i * .37) % 1
                x, y, z = (a.spot[j] + (b.spot[j] - a.spot[j]) * q for j in range(3))
                if z > -.3 and 0 < x < w and 0 < y < h:
                    bits.append(QPointF(x, y))
            if bits:
                p.setPen(QPen(QColor(255, 255, 255, 60), 8, Qt.SolidLine, Qt.RoundCap)); p.drawPoints(bits)
                p.setPen(QPen(QColor(255, 255, 255, 240), 3, Qt.SolidLine, Qt.SquareCap)); p.drawPoints(bits)
        groups = {}
        for f, kind, _ in self.rows:
            groups.setdefault(kind, []).append(QLineF(me.spot[0], me.spot[1], f.spot[0], f.spot[1]))
        for kind, lines in groups.items():
            tint, thick, style = looks[kind]
            soft = kind == fileball.FOLDER
            p.setPen(QPen(color(tint or me.color, (110 if len(lines) < 40 else 45) if soft else 235), thick * (1 if soft else 1.6), style)); p.drawLines(lines)

        # the files are small squares of light; the line of light that runs over the ball makes them flash
        base = max(2.0, min(6.5, R * (.021 if len(ball.files) < 400 else .0135)))
        beam = (t % 7) / 7 * 2.6 - 1.3
        dots = {}
        for f in ball.files:
            x, y, z = f.spot
            if inside and not (0 < x < w and 0 < y < h):
                continue
            if me and id(f) not in lit and f not in self.marked: key = 0, f.color, 0
            else: key = 1 + int((z + 1) * 2.49), f.color, z > 0 and abs((y - cy) / R - beam) < .05
            if key in dots: dots[key].append(QPointF(x, y))
            else: dots[key] = [QPointF(x, y)]
        for (deep, col, flash), pts in sorted(dots.items(), key=lambda q: q[0][0]):
            size = base * (.8 + .22 * deep) * (1.5 if flash else 1)
            if deep > 3:
                p.setPen(QPen(color(col, 95 if flash else 38), size * 2.7, Qt.SolidLine, Qt.RoundCap)); p.drawPoints(pts)
            tint = QColor(col).lighter(165 if flash else 100)
            p.setPen(QPen(color(tint, 26 if not deep else 35 + 44 * deep), size, Qt.SolidLine, Qt.SquareCap)); p.drawPoints(pts)
        if abs(beam) < 1:
            wide = math.sqrt(1 - beam * beam) * R
            g = QLinearGradient(cx - wide, 0, cx + wide, 0)
            for q, a in ((0, 0), (.5, 120), (1, 0)): g.setColorAt(q, color(c.lighter(140), a))
            p.setPen(QPen(g, 1.4)); p.drawLine(QPointF(cx - wide, cy + beam * R), QPointF(cx + wide, cy + beam * R))

        taken = []
        if me:
            x, y, r = me.spot[0], me.spot[1], max(11, base * 3.4)
            p.save(); p.translate(x, y); p.rotate(t * 40 % 360)
            p.setBrush(Qt.NoBrush); p.setPen(QPen(c.lighter(140), 1.6))
            for a in (0, 120, 240): p.drawArc(QRectF(-r * 1.5, -r * 1.5, r * 3, r * 3), a * 16, 70 * 16)
            p.restore()
            self.corners(p, QRectF(x - r, y - r, r * 2, r * 2), INK, r * .6, 2)
            p.setPen(QPen(color(c.lighter(140), 120), 1))    # from the file to its box
            turn = QPointF(max(x + r * 1.6, box.x() - 24), box.y() + 20)
            p.drawPolyline([QPointF(x + r * 1.6, y), QPointF(turn.x(), y), turn, QPointF(box.x(), turn.y())])
            self.tag(p, taken, me.name, x, y - r * 1.5 - 14, 14, INK, True, True)
        else:
            for name, col, mid in sorted(ball.places, key=lambda q: -fileball.at(self.M, q[2])[2]):
                x, y, z = fileball.at(self.M, mid)
                if z > .1:
                    self.tag(p, taken, f"{name}  {self.count(name)}", cx + x * R * 1.05, cy + y * R * 1.05, 15, QColor(col), bold=True)
        for f in self.marked:
            if f is not me and f.spot and f.spot[2] > -.25 and 0 < f.spot[0] < w and 0 < f.spot[1] < h:
                x, y, _ = f.spot
                self.corners(p, QRectF(x - 9, y - 9, 18, 18), QColor("#ffe27a"), 6, 1.8)
                self.tag(p, taken, f.name, x, y + 21, 13, QColor("#ffe27a"))
        if self.over and self.over is not me:
            x, y, _ = self.over.spot
            self.corners(p, QRectF(x - 8, y - 8, 16, 16), INK, 5, 1.6)
            self.tag(p, taken, self.over.name, x, y - 22, 13, INK, True)
        close = {id(f) for f, kind, _ in self.rows if kind != fileball.FOLDER}
        if close or self.zoom > 1.6:
            for f in sorted((f for f in ball.files if id(f) in close or self.zoom > 1.6 and f.spot[2] > .5 and (not me or id(f) in lit)), key=lambda f: -f.spot[2]):
                if len(taken) > 16:
                    break
                if f is not me and f is not self.over and 0 < f.spot[0] < w and 0 < f.spot[1] < h:
                    self.tag(p, taken, f.name, f.spot[0], f.spot[1] + base + 12, 13, QColor("#cfe6f3"))
        if self.roomy:
            p.setPen(Qt.NoPen); p.setBrush(QColor(2, 12, 22, 120)); p.drawRect(QRectF(self.find.geometry()))
            self.corners(p, QRectF(self.find.geometry()).adjusted(-2, -2, 2, 2), c, 8, 1.6)
            p.fillRect(QRectF(12, 47, 100, 38), QColor(2, 12, 22, 150))
            text(p, QRectF(16, 48, 190, 18), f"{len(ball.files):,} files", 13, c.lighter(130))
            text(p, QRectF(16, 65, 190, 18), f"{self.same:,} links", 13, DIM)
            for i, (kind, name) in enumerate(((fileball.FOLDER, "Same folder"), (fileball.NAME, "Similar name"), (fileball.USES, "Uses it"))):
                r = QRectF(14, h - 40 - i * 31, 126, 26)
                tint, _, style = looks[kind]
                p.setPen(Qt.NoPen); p.setBrush(QColor(2, 12, 22, 190)); p.drawRect(r)
                self.corners(p, r, color(tint or "#35d6ff", 200 if kind in on else 60), 6, 1.4)
                p.setPen(QPen(color(tint or "#35d6ff", 255 if kind in on else 60), 2.4, style)); p.drawLine(QPointF(r.x() + 11, r.center().y()), QPointF(r.x() + 29, r.center().y()))
                text(p, r.adjusted(38, 0, -4, 0), name, 13, INK if kind in on else QColor("#5d7b8e"))
                self.hits.append((r, lambda k=kind: self.hud.flip_links(k)))
        tw = QFontMetricsF(font(15)).horizontalAdvance(label) + 20
        p.setPen(Qt.NoPen); p.setBrush(QColor(2, 12, 22, 170)); p.drawRect(QRectF(cx - tw / 2, h - 30, tw, 22))
        text(p, QRectF(cx - 110, h - 32, 220, 26), label, 15, c.lighter(130), Qt.AlignCenter)
        if me:
            self.draw_side(p, box, me)
        self.pace(time.perf_counter() - start)

    def draw_map(self, p, c, label):
        """The calm view, as constellations or as neurons."""
        start = time.perf_counter()
        w, h, m, me, t, ratio = self.width(), self.height(), self.map, self.map.node_of(self.picked), time.monotonic(), self.devicePixelRatioF()
        box, stars = self.side(), self.hud.look == "stars"
        goal = ((box.x() if me else w) / 2, h * .5, min(box.x() if me else w, h * 1.12) * .4 * self.zoom)
        self.mid = goal if not self.mid else tuple(a + (b - a) * .2 for a, b in zip(self.mid, goal))
        ease = 1 - (1 - min(1, (t - self.hud.map_born) / .5)) ** 3    # a new view grows into its place
        cx, cy, R = self.mid[0], self.mid[1], self.mid[2] * (.7 + .3 * ease)
        p.drawPixmap(0, 0, skylook.background(self.hud.look, w, h, ratio))
        m0, m1, m2, m3, m4, m5, m6, m7, m8 = self.M
        for n in m.nodes + m.guests:
            x, y, z = n.p
            if not stars and n.hub:    # the cells sit deeper, so their nerves reach out
                x, y, z = x * .72, y * .72, z * .72
            Z = m6 * x + m7 * y + m8 * z
            s = R * 3.6 / (3.6 - Z) if abs(Z) < 1.3 else R * 1.2
            n.spot = cx + (m0 * x + m1 * y + m2 * z) * s, cy + (m3 * x + m4 * y + m5 * z) * s, min(1, Z)
        for n in m.wide:    # further out. What would cover the ball or hide behind it isn't drawn, so the middle stays calm
            x, y, z = n.p
            Z = m6 * x + m7 * y + m8 * z
            s = R * 9 / (9 - Z)
            x, y = (m0 * x + m1 * y + m2 * z) * s, (m3 * x + m4 * y + m5 * z) * s
            n.spot = cx + x, cy + y, .5 + Z * .12
            n.lit = max(0, min(1, (math.hypot(x, y) / R - 1.12) * 3.5)) * (.62 + .1 * Z)
            if n is me:
                n.lit = 1.0
        if self.level > .3:    # he talks or thinks
            p.setOpacity(min(1, (self.level - .3) * 2)); self.draw_rings(p, c, cx, cy, R); p.setOpacity(1)
        with_me = {id(me)} | {id(m.node_of(r[0])) for r in self.rows} if me else ()
        chosen = {id(m.node_of(f)) for f in self.marked}
        dim = lambda n: ease * (1 if not me or id(n) in with_me or id(n) in chosen else .3)
        skylook.outskirts(p, m, (cx, cy, R, self.M), t, dim, stars)
        (skylook.stars if stars else skylook.neurons)(p, m, (cx, cy, R, self.M), t, ratio, dim)
        if me and me.file:
            for f, kind, _ in self.rows[:40]:
                o = m.node_of(f)
                if o and o is not me and kind != fileball.FOLDER:
                    p.setPen(QPen(color("#ffffff" if kind == fileball.USES else "#ff4fd8", 190), 1.4, Qt.SolidLine if kind == fileball.USES else Qt.DotLine)); p.setBrush(Qt.NoBrush)
                    p.drawPath(skylook.curve(skylook.bend(me.spot, o.spot, 7)))
        taken = [QRectF(self.find.geometry()), QRectF(w - 470, 8, 470, 42)]
        if me:
            taken.append(box)
            x, y, _ = me.spot
            p.setBrush(Qt.NoBrush); p.setPen(QPen(c.lighter(140), 1.8))
            for a in (0, 120, 240): p.drawArc(QRectF(x - 20, y - 20, 40, 40), int((a + t * 40 % 360) * 16), 70 * 16)
            self.name(p, taken, me, 15, INK, True)
        over = self.over if isinstance(self.over, skymap.Node) else None
        if over and over is not me:
            p.setBrush(Qt.NoBrush); p.setPen(QPen(INK, 1.6)); p.drawEllipse(QPointF(*over.spot[:2]), *(27, 27) if over.hub else (14, 14))
            self.name(p, taken, over, 14, INK, True)
        for f in self.marked:
            n = m.node_of(f)
            if n and n is not me and n is not over and n.spot[2] > -.2:
                self.name(p, taken, n, 13, "#ffe27a", True)
        front = sorted((n for n in m.nodes + m.guests if n is not me and n is not over and n.spot[2] > .12), key=lambda n: (not n.hub, -n.spot[2]))
        if ease > .6:
            for n in front:
                if n.hub and not me:
                    self.name(p, taken, n, 15, QColor(n.color).lighter(125))
                elif len(taken) < 30 and self.zoom > (0 if me else .62) and (id(n) in with_me if me else (n.named or self.zoom > 1.5) and n.spot[2] > .3):
                    self.name(p, taken, n, 13, "#cfe0f2")
            for g in m.outer if not me else ():    # further out only the folders have names, until he points at a file
                n = g[0]
                if n.lit > .45 and len(taken) < 34 and 8 < n.spot[0] < w - 8 and 60 < n.spot[1] < h - 50 and (n.count or n.kind == "title"):
                    self.name(p, taken, n, 12, QColor(n.color).lighter(130))
        x = 14.0
        if len(m.trail) > 1:
            for i, (name, what) in enumerate([("‹ Back", m.trail[-2][1])] + m.trail[-3:]):
                last = i and i == len(m.trail[-3:])
                bw = min(190, QFontMetricsF(font(14)).horizontalAdvance(name) + 22)
                r = QRectF(x, 56, bw, 28)
                if last:
                    text(p, r.adjusted(6, 0, 0, 0), name, 14, INK, bold=True)
                else:
                    p.setPen(Qt.NoPen); p.setBrush(QColor(4, 18, 31, 190)); p.drawRoundedRect(r, 7, 7)
                    self.button(p, r, name, lambda what=what: self.hud.show_map(what), px=14)
                x += bw + 6
        if self.roomy:
            p.setPen(Qt.NoPen); p.setBrush(QColor(2, 12, 22, 120)); p.drawRect(QRectF(self.find.geometry()))
            self.corners(p, QRectF(self.find.geometry()).adjusted(-2, -2, 2, 2), c, 8, 1.6)
        text(p, QRectF(cx - 110, h - 30, 220, 24), label, 15, c.lighter(130), Qt.AlignCenter)
        if me:
            self.draw_side(p, box, self.picked)
        self.pace(time.perf_counter() - start)

    def name(self, p, taken, n, px, col, force=False):
        """The name under a star or a cell, left out if it would cover another one."""
        s = n.name if len(n.name) < 27 else n.name[:16] + "…" + n.name[-9:]
        big = n.hub and n.kind != "title"
        s += f"  {n.count:,}" if n.count else ""
        wide = QFontMetricsF(font(px, n.hub or force)).horizontalAdvance(s) + 12
        low = 13 if self.hud.look == "stars" and not big else 30 if big and self.hud.look != "stars" else 20 if n.hub else 12
        r = QRectF(max(4, min(self.width() - wide - 4, n.spot[0] - wide / 2)), min(self.height() - 52, n.spot[1] + low), wide, 19)
        if not force and any(r.intersects(o) for o in taken):    # then above it, or not at all
            r.moveBottom(n.spot[1] - low + 2)
            if any(r.intersects(o) for o in taken) or r.y() < 4:
                return
        taken.append(r)
        if force:
            p.setPen(Qt.NoPen); p.setBrush(QColor(2, 10, 20, 205)); p.drawRoundedRect(r, 5, 5)
        text(p, r.translated(1, 1), s, px, QColor(0, 0, 0, 190), Qt.AlignCenter, n.hub or force)
        text(p, r, s, px, col, Qt.AlignCenter, n.hub or force)

    def draw_rings(self, p, c, cx, cy, R):
        """The instrument around the ball: a scale, turning arcs, and bars that jump when he talks."""
        n, quiet, loud = len(self.wave), [], []
        for i in range(n):
            a = i / n * math.tau
            v = abs(math.sin(a * 5 + self.t * 6) * math.sin(a * 3 - self.t * 4 + self.wave[i])) * self.level
            r0, r1, x, y = R * 1.12, R * ((1.155 if i % 8 == 0 else 1.135) + .2 * v), math.cos(a), math.sin(a)
            (loud if v > .3 else quiet).append(QLineF(cx + x * r0, cy + y * r0, cx + x * r1, cy + y * r1))
        p.setPen(QPen(color(c, 105), max(1.4, R / 95))); p.drawLines(quiet)
        p.setPen(QPen(color(c.lighter(130), 235), max(1.8, R / 80))); p.drawLines(loud)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(color(c, 60), 1)); p.drawEllipse(QPointF(cx, cy), R * 1.09, R * 1.09)
        for far, speed, thick, alpha, arcs in ((1.235, 14, 2.6, 190, ((0, 52), (180, 52))), (1.275, -9, 1.2, 120, ((20, 95), (140, 60), (230, 100))), (1.235, 14, 5, 90, ((70, 14), (250, 14)))):
            box = QRectF(cx - R * far, cy - R * far, R * far * 2, R * far * 2)
            p.setPen(QPen(color(c, alpha), thick, Qt.SolidLine, Qt.FlatCap))
            for a, long in arcs:
                p.drawArc(box, int((a + self.t * speed * 2) * 16), long * 16)

    def uses(self):
        """The links that carry data, worked out once for each ball."""
        if self.known is not self.ball:
            self.known = self.ball
            uses = [(a, b) for a, b, kind in self.ball.links if kind == fileball.USES]
            self.carry, self.calm = uses[::len(uses) // 90 + 1], min(1, max(.22, 60 / (len(uses) + 1)))    # many white lines would hide the files
            self.same = sum(kind != fileball.FOLDER for *_, kind in self.ball.links)
            self.counts = {}
            for f in self.ball.files:
                self.counts[f.place] = self.counts.get(f.place, 0) + 1
        return self.carry

    def count(self, place):
        self.uses()
        return self.counts.get(place, 0)

    def pace(self, took, ball="file ball"):
        """Fewer pictures a second on a ball that takes long to draw, so the rest of Bebop stays quick."""
        self.slow += (took - self.slow) * .1
        self.frames += 1
        want = 33 if self.slow < .014 and ball == "file ball" else 50 if self.slow < (.04 if self.floating else .025) else 80    # his own ball turns slowly, 20 a second are smooth
        if self.frames % 30 == 0 and self.every != want:
            self.every = want
            self.clock.setInterval(want)
        if self.frames == 300:
            self.hud.write_check([f"{ball}: one picture takes {self.slow * 1000:.0f} ms, {self.width()} x {self.height()} at {self.devicePixelRatioF():g}"])

    def draw_side(self, p, box, me):
        cut = 14
        shape = [QPointF(box.x(), box.y()), QPointF(box.right() - cut, box.y()), QPointF(box.right(), box.y() + cut), box.bottomRight(), QPointF(box.x() + cut, box.bottom()), QPointF(box.x(), box.bottom() - cut)]
        p.setPen(QPen(color(self.accent, 120), 1)); p.setBrush(QColor(3, 18, 32, 240)); p.drawPolygon(shape)
        p.setPen(QPen(self.accent, 2.6)); p.drawLine(box.topLeft(), box.topLeft() + QPointF(46, 0)); p.drawLine(box.bottomRight(), box.bottomRight() - QPointF(46, 0))
        r, y = box.adjusted(12, 8, -12, -8), box.y() + 8
        text(p, QRectF(r.x(), y, r.width() - 26, 24), self.decoded(me.name, self.since), 15, INK, bold=True)
        x = QRectF(r.right() - 22, y, 24, 24)
        text(p, x, "×", 19, DIM, Qt.AlignCenter)
        self.hits.append((x, lambda: self.pick(None)))
        if isinstance(me, skymap.Node):
            g = me.game
            text(p, QRectF(r.x(), y + 23, r.width(), 20), g.shop + ("" if g.installed else ", not installed"), 13, DIM)
            self.button(p, QRectF(r.x(), y + 50, r.width(), 34), "Play" if g.installed else "Install", lambda: self.hud.play(g), me.color, px=15)
            text(p, QRectF(r.x(), y + 90, r.width(), 20), "A double click starts it too" if g.installed else f"{g.shop} shows its window first", 12, DIM)
            return
        inside = os.path.basename(me.folder)
        text(p, QRectF(r.x(), y + 23, r.width(), 20), f"{me.place}" + (f", in {inside}" if inside.casefold() != me.place.casefold() else "") + f"  ·  {len(self.rows)} connected", 13, DIM)
        y += 48
        acts = ([("Open", lambda: self.hud.open_file(me))] if fileball.can_open(me.name) else []) + [("Show in folder", lambda: self.hud.open_file(me, True))]
        if self.trail:
            acts.append(("Back", lambda: self.pick(self.trail.pop(), True)))
        part = [1.0 if a[0] != "Show in folder" else 1.9 for a in acts]
        left, room = r.x(), r.width() - 6 * (len(acts) - 1)
        for (name, fn), q in zip(acts, part):
            bw = room * q / sum(part)
            self.button(p, QRectF(left, y, bw, 28), name, fn, px=13)
            left += bw + 6
        y += 36
        fit = max(1, int((r.bottom() - y) // 36))
        self.first = max(0, min(self.first, len(self.rows) - fit))
        for f, _, why in self.rows[self.first:self.first + fit]:
            row = QRectF(r.x() - 6, y, r.width() + 12, 35)
            if row.contains(QPointF(self.mapFromGlobal(self.cursor().pos()))):
                p.setPen(Qt.NoPen); p.setBrush(QColor(255, 255, 255, 18)); p.drawRoundedRect(row, 6, 6)
            p.fillRect(QRectF(r.x() + 1, y + 7, 8, 8), QColor(f.color))
            text(p, QRectF(r.x() + 18, y + 1, r.width() - 18, 19), f.name, 14)
            text(p, QRectF(r.x() + 18, y + 18, r.width() - 18, 15), why, 12, DIM)
            self.hits.append((row, lambda f=f: self.pick(f)))
            y += 36
        if not self.rows:
            text(p, QRectF(r.x(), y, r.width(), 22), "Nothing is connected to it", 13, DIM)

    def draw(self, p, _):
        w, h = self.width(), self.height()
        label, col = self.hud.shown
        c = QColor(col)
        if self.ball and self.map:
            self.draw_map(p, c, label)
        elif self.ball:
            self.draw_files(p, c, label)
        else:
            self.draw_bebop(p, w, h, label, c)
        wait = self.hud.files and not self.ball
        name = ("Finding your files" if self.hud.scanning else "No files found") if wait else "File ball is on" if self.hud.files else "File ball is off"
        bw = QFontMetricsF(font(14)).horizontalAdvance(name) + 26
        if self.floating:    # there the X is in the corner
            w -= 34
        p.setPen(Qt.NoPen); p.setBrush(QColor(4, 18, 31, 190)); p.drawRoundedRect(QRectF(w - bw - 22, 14, bw, 30), 7, 7)
        self.button(p, QRectF(w - bw - 22, 14, bw, 30), name, lambda: self.hud.set_files(not self.hud.files))
        eye, name = self.hud.eye, self.hud.hands_word()
        aw = QFontMetricsF(font(14)).horizontalAdvance(name) + 26
        r = QRectF(w - bw - aw - 30, 14, aw, 30)
        if self.ball and (r.x() > 196 or eye):    # while the camera is on, its switch is always there
            p.setPen(Qt.NoPen); p.setBrush(QColor(4, 18, 31, 190)); p.drawRoundedRect(r, 7, 7)
            self.button(p, r, name, self.hud.flip_hands, "#ff6f9f" if eye else None)
        look = skylook.LOOKS[self.hud.look]
        lw = QFontMetricsF(font(14)).horizontalAdvance(look) + 26
        r = QRectF(w - bw - aw - lw - 38, 14, lw, 30)
        if self.ball and r.x() > 196:
            p.setPen(Qt.NoPen); p.setBrush(QColor(4, 18, 31, 190)); p.drawRoundedRect(r, 7, 7)
            self.button(p, r, look, self.hud.next_look, "#b79bff")
        if self.ball and self.shown:
            self.draw_hands(p, c)

    def draw_bebop(self, p, w, h, label, c):
        start = time.perf_counter()
        self.energy.draw(p, w, h, self.t, self.level, c)
        if self.hud.overdrive:
            skin.rings(p, w, h, self.t, self.level, c)
        text(p, QRectF(0, h - 44, w, 28), label, 17, c.lighter(130), Qt.AlignCenter)
        self.pace(time.perf_counter() - start, "energy ball")


class Stats(Panel):
    title = "PC"

    def draw(self, p, r):
        s = self.hud.stats
        data = [("CPU", s["cpu"], None), ("Memory", s["ram"], None),
                ("Graphics", s["gpu"], None if s["vram"] is None else f"{s['vram']:.1f} GB"), ("Disk in use" if r.width() > 230 else "Disk", s["disk"], None)]
        cols = 4 if r.width() > r.height() * 2.4 else 2 if r.width() > r.height() * .5 else 1
        rows = math.ceil(4 / cols)
        cw, ch = r.width() / cols, r.height() / rows
        for i, (name, v, extra) in enumerate(data):
            box = QRectF(r.x() + i % cols * cw, r.y() + i // cols * ch, cw, ch)
            d = max(34, min(cw - 14, ch - 28))
            ring = QRectF(box.center().x() - d / 2, box.y() + 2, d, d)
            t = max(4, d * .075)
            ring.adjust(t, t, -t, -t)
            c = self.accent if v is None or v < 85 else QColor("#ff6f9f")
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(color(c, 45), t)); p.drawEllipse(ring)
            if v is not None:
                p.setPen(QPen(c, t, Qt.SolidLine, Qt.RoundCap)); p.drawArc(ring, 90 * 16, int(-v / 100 * 360 * 16))
            heat = {"CPU": s["cpu_temp"], "Graphics": s["gpu_temp"]}.get(name)
            text(p, ring.translated(0, -d * .08) if heat is not None else ring, "–" if v is None else f"{v:.0f}%", d * .23, INK, Qt.AlignCenter, True)
            if heat is not None:
                text(p, QRectF(ring.x(), ring.center().y() + d * .05, ring.width(), d * .22), f"{heat:.0f}°C", max(11, d * .14), QColor("#ff6f9f") if heat >= 90 else DIM, Qt.AlignCenter)
            text(p, QRectF(box.x(), box.y() + d + 2, cw, 20), f"{name} {extra}" if extra else name, 13, DIM, Qt.AlignCenter)


class Clock(Panel):
    title = ""

    def draw(self, p, _):
        now, w, h = datetime.now(), self.width(), self.height()
        px = min(h * .42, w * .23)
        text(p, QRectF(0, h * .1, w, h * .5), now.strftime("%H:%M:%S"), px, INK, Qt.AlignCenter, True)
        text(p, QRectF(8, h * .62, w - 16, h * .25), f"{now:%A}, {now.day} {now:%B}", max(13, px * .36), self.accent.lighter(120), Qt.AlignCenter)


class Timers(Panel):
    title = "Timers"

    def draw(self, p, r):
        y, now = r.y(), time.time()
        bottom = r.bottom() - 36
        for t in list(self.hud.timers):
            if y + 40 > bottom:
                break
            left = max(0, t["end"] - now)
            clock = f"{int(left // 3600)}:{int(left % 3600 // 60):02}:{int(left % 60):02}" if left >= 3600 else f"{int(left // 60)}:{int(left % 60):02}"
            text(p, QRectF(r.x(), y, r.width() - 110, 24), t["label"], 15)
            text(p, QRectF(r.right() - 110, y, 80, 24), clock, 16, INK, Qt.AlignRight | Qt.AlignVCenter, True)
            x = QRectF(r.right() - 24, y, 24, 24)
            text(p, x, "×", 19, DIM, Qt.AlignCenter)
            self.hits.append((x, lambda t=t: self.hud.drop_timer(t)))
            p.setPen(Qt.NoPen); p.setBrush(color(self.accent, 45)); p.drawRoundedRect(QRectF(r.x(), y + 29, r.width(), 4), 2, 2)
            p.setBrush(self.accent); p.drawRoundedRect(QRectF(r.x(), y + 29, r.width() * left / t["total"], 4), 2, 2)
            y += 44
        if not self.hud.timers:
            text(p, QRectF(r.x(), y, r.width(), 24), "No timers running", 14, DIM)
        bw = (r.width() - 16) / 3
        for i, m in enumerate((5, 10, 25)):
            self.button(p, QRectF(r.x() + i * (bw + 8), r.bottom() - 30, bw, 30), f"{m} min", lambda m=m: self.hud.add_timer(m * 60, f"{m} minutes"))


class Todo(Panel):
    title = "To-do"

    def build(self):
        self.box = plain(QLineEdit(self), 150)
        self.box.setFrame(False)
        self.box.setPlaceholderText("Add something")
        self.box.setTextMargins(10, 0, 10, 0)
        self.box.setFont(font(15))
        self.box.returnPressed.connect(self.add)

    def place(self, r):
        self.box.setGeometry(QRectF(r.x(), r.bottom() - 32, r.width(), 32).toRect())

    def add(self):
        if self.box.text().strip():
            self.hud.add_todo(self.box.text().strip())
            self.box.clear()

    def draw(self, p, r):
        y, end = r.y(), r.bottom() - 40
        p.setPen(QPen(color(self.accent, 90), 1)); p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.box.geometry()).adjusted(-1, -1, 1, 1), 5, 5)
        items = self.hud.todo
        for n, t in enumerate(items):
            if y + 28 > end:
                text(p, QRectF(r.x(), y - 4, r.width(), 18), f"{len(items) - n} more. Make this panel taller to see them", 13, DIM)
                break
            tick = QRectF(r.x(), y + 5, 18, 18)
            p.setPen(QPen(self.accent, 1.5)); p.setBrush(self.accent if t["done"] else Qt.NoBrush)
            p.drawRoundedRect(tick, 4, 4)
            if t["done"]:
                p.setPen(QPen(QColor("#06182a"), 2.2))
                p.drawPolyline([tick.topLeft() + QPointF(4, 9), tick.topLeft() + QPointF(8, 13), tick.topLeft() + QPointF(14, 5)])
            text(p, QRectF(r.x() + 28, y, r.width() - 56, 28), t["text"], 15, DIM if t["done"] else INK)
            x = QRectF(r.right() - 24, y + 2, 24, 24)
            text(p, x, "×", 19, DIM, Qt.AlignCenter)
            self.hits.append((QRectF(r.x(), y, r.width() - 28, 28), lambda t=t: self.hud.toggle_todo(t)))
            self.hits.append((x, lambda t=t: self.hud.drop_todo(t)))
            y += 32
        if not items:
            text(p, QRectF(r.x(), y, r.width(), 24), "Nothing to do", 14, DIM)


class Commands(Panel):
    """His shortcut buttons, see shortcuts.py. A click runs one, a right click changes it. After Edit he can drag each one to any place."""
    title = "Shortcuts"
    changing, page = False, 0    # does a click change the button now, and which page is shown if there are too many
    GAP = 7

    def build(self):
        self.tiles, self.held, self.grid = [], None, None

    def draw(self, p, r):
        self.tiles = []
        rows, gap = self.hud.shortcuts, self.GAP
        changing = self.changing and not self.editing and not self.floating
        cols = max(1, int((r.width() + gap) // 92))
        if cols > 2 and r.height() > 150:
            cols = max(2, int((r.width() + gap) // 112))
        cells = shortcuts.arrange(rows, cols)
        most = max(1, int((r.height() + gap) // 37))
        need = max((y for _, y in cells), default=0) + 1 + (changing and len(cells) % cols == 0 and len(cells) >= cols)    # room to drag to, also when all is full
        lines = need if need <= most else most
        if changing:
            lines = min(most, max(lines, int((r.height() + gap) // 53)))
        pages = math.ceil(need / lines)
        self.page = min(self.page, pages - 1)
        if not self.editing and not self.still:
            x, tight = self.width() - (46 if self.floating else 16), self.width() < 300
            for label, fn, wide in ((f"{self.page + 1}/{pages}", self.turn, 44),) * (pages > 1) + (("Done" if self.changing else "Edit", self.flip, 52), ("+" if tight else "New", self.hud.edit_shortcut, 30 if tight else 48)):
                x -= wide
                self.button(p, QRectF(x, 10, wide - 6, 24), label, fn, "#ffb84d" if label == "Done" else None, px=13)
        if not rows:
            return text(p, QRectF(r.x(), r.y(), r.width(), 24), "Press New to make a button", 14, DIM)
        bw, bh = (r.width() - gap * (cols - 1)) / cols, min(46, (r.height() - gap * (lines - 1)) / lines)
        spot = lambda x, y: QRectF(r.x() + x * (bw + gap), r.y() + y * (bh + gap), bw, bh)
        self.grid = cols, lines, bw + gap, bh + gap, pages
        first, held = self.page * lines, self.held if self.held and self.held[3] else None
        to = self.cell_at(held[2]) if held else None
        if changing:    # the empty places
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(color(DIM, 60), 1, Qt.DotLine))
            for x in range(cols):
                for y in range(lines):
                    if (x, y + first) not in cells:
                        p.drawRoundedRect(spot(x, y), 7, 7)
        paint = lambda box, s: self.button(p, box, s["name"], lambda: self.hud.run_shortcut(s), None if s["color"] is None else ACCENTS[s["color"]])
        for (x, y), s in sorted(cells.items(), key=lambda c: (c[0][1], c[0][0])):
            if first <= y < first + lines and not (held and held[0] is s):
                paint(spot(x, y - first), s)
                self.tiles.append((spot(x, y - first), s))
                if changing:
                    self.hits.pop()    # a press there starts a drag, see below
        if held:
            if to:
                p.setBrush(color("#ffb84d", 40)); p.setPen(QPen(QColor("#ffb84d"), 1.6))
                p.drawRoundedRect(spot(to[0], to[1] - first), 7, 7)
            box = QRectF(held[2] - held[1], spot(0, 0).size())
            p.setPen(Qt.NoPen); p.setBrush(QColor(10, 40, 62, 235)); p.drawRoundedRect(box, 7, 7)
            paint(box, held[0])
            self.hits.pop()

    def tick(self):
        if self.hud.ticks % 5 == 0 or self.floating:    # nothing in it changes by itself, and a real change draws it right away
            self.update()

    def flip(self):
        self.changing, self.held = not self.changing, None

    def turn(self):
        self.page = (self.page + 1) % (self.grid or (0, 0, 0, 0, 1))[4]

    def cell_at(self, pos):
        """The place (column, row) under the mouse, or None outside the buttons."""
        cols, lines, w, h, _ = self.grid
        x, y = (pos.x() - self.body().x()) // w, (pos.y() - self.body().y()) // h
        return (int(x), int(y) + self.page * lines) if 0 <= x < cols and 0 <= y < lines else None

    def under(self, pos):
        return next(((r, s) for r, s in self.tiles if r.contains(pos)), (None, None))

    def mouseMoveEvent(self, e):
        if self.held:
            s, off, _, moved = self.held
            moved = moved or (e.position() - off - self.under_start).manhattanLength() > 6
            self.held = s, off, e.position(), moved
            self.setCursor(Qt.ClosedHandCursor if moved else Qt.PointingHandCursor)
            return self.update()
        super().mouseMoveEvent(e)
        _, s = self.under(e.position())
        changing = self.changing and not self.floating
        if s and changing and not self.editing:
            self.setCursor(Qt.OpenHandCursor)
        tip = "" if not s or self.editing else "Drag it to another place, or click to change it" if changing else shortcuts.describe(s)
        if tip != self.toolTip():
            self.setToolTip(tip)

    def mousePressEvent(self, e):
        box, s = self.under(e.position())
        if s and not self.editing and e.button() == Qt.LeftButton and self.changing and not self.floating:
            self.under_start = box.topLeft()
            self.held = s, e.position() - box.topLeft(), e.position(), False    # which one, where he holds it, the mouse, did it move
            return
        if e.button() != Qt.RightButton or not s or self.editing or self.held:
            return super().mousePressEvent(e)
        m = self.hud.menu()
        m.addAction("Change", lambda: self.hud.edit_shortcut(s))
        if not self.floating:
            cols, lines, _, _, pages = self.grid
            if not self.changing:
                m.addAction("Move", self.flip)
            for n in range(pages):
                if pages > 1 and n != self.page:
                    m.addAction(f"Move to page {n + 1}", lambda n=n: self.to_page(s, n))
        m.exec(e.globalPosition().toPoint())
        self.update()

    def to_page(self, s, n):
        """The first free place on that page, or a swap with its last one."""
        cols, lines, *_ = self.grid
        cells = shortcuts.arrange(self.hud.shortcuts, cols)
        spots = [(x, y) for y in range(n * lines, (n + 1) * lines) for x in range(cols)]
        self.hud.place_shortcut(s, next((c for c in spots if c not in cells), spots[-1]), cols)
        self.page = n

    def mouseReleaseEvent(self, e):
        if not self.held:
            return super().mouseReleaseEvent(e)
        (s, _, _, moved), self.held = self.held, None
        if not moved:
            self.hud.edit_shortcut(s)
        else:
            to = self.cell_at(e.position())
            if to and any(x is s for x in self.hud.shortcuts):
                self.hud.place_shortcut(s, to, self.grid[0])
        self.setCursor(Qt.ArrowCursor)
        self.update()


class Music(Panel):
    title = "Music"

    def draw(self, p, r):
        rows = [[("Back", "previous song"), ("Play", "play"), ("Next", "next song")], [("Vol −", "volume down"), ("Mute", "mute"), ("Vol +", "volume up")]]
        bh = min(46, (r.height() - 8) / 2)
        bw = (r.width() - 12) / 3
        for j, row in enumerate(rows):
            for i, (label, cmd) in enumerate(row):
                self.button(p, QRectF(r.x() + i * (bw + 6), r.y() + j * (bh + 8), bw, bh), label, lambda cmd=cmd: self.hud.say(cmd, quiet=True), px=13)


class Brain(Panel):
    """Every model: how much it was asked, what it has left today, and which one answers. A click on a model chooses it."""
    title = "Models"

    def draw(self, p, r):
        d, period = brains.DATA, brains.DATA["period"]
        if not self.editing and not self.floating:    # there the color dot and the X are in this corner
            label = brains.PERIODS[period][0] + "  ▾"
            bw = QFontMetricsF(font(13)).horizontalAdvance(label) + 24
            box = QRectF(r.right() - bw, 9, bw, 26)
            self.button(p, box, label, lambda: self.hud.period_menu(self.spot(box.bottomLeft())), px=13)
            self.button(p, QRectF(box.x() - 58, 9, 52, 26), "Edit", self.hud.customize_models, px=13)
        shown = brains.shown()
        below = 20 * d["sums"] + 30 * d["money"]
        high = max(min(26, (r.height() + 6) / len(shown)), min(50, (r.height() - below) / len(shown)))    # in a very small panel the models matter more than the sums below them
        two, y, active = high >= 41, r.y() + 2, brains.now()
        if active == "local" and actions.STAY["name"]:    # Skydive mode took the bigger one
            active = brains.which(actions.STAY["name"])
        asked, free = 0, 0
        smart = [b for b in brains.for_hard() if not brains.why_not(b)][:1]    # who gets the hard questions
        for b in shown:
            n, _, _, usd = brains.total(b, period)
            asked, left, why = asked + n, brains.left(b), brains.why_not(b)
            local, on = b in brains.HOME, d["pick"] == b
            ready = not why and (self.hud.brain == "ready" or not local)
            free += left if left and not why else 0
            row = QRectF(r.x() - 6, y, r.width() + 12, high - 4)
            hover = row.contains(QPointF(self.mapFromGlobal(self.cursor().pos()))) and not self.editing
            p.setPen(QPen(color(self.accent, 150), 1) if on else Qt.NoPen); p.setBrush(color(self.accent, 40 if hover else 24 if on else 0))
            p.drawRoundedRect(row, 7, 7)
            p.setPen(Qt.NoPen); p.setBrush(QColor("#3ce6a8") if ready and b == active else color("#3ce6a8", 90) if ready else color(DIM, 110))
            p.drawEllipse(QPointF(r.x() + 5, row.center().y()), 4.5, 4.5)
            self.hits.append((row, lambda b=b: self.hud.pick_brain(b)))
            dots = QRectF(r.right() - 18, row.y(), 22, row.height())
            text(p, dots, "⋮", 18, DIM, Qt.AlignCenter, True)
            self.hits.append((dots, lambda b=b, at=dots: self.hud.brain_menu(b, self.spot(at.bottomLeft()))))
            end, button = r.right() - 24, ""
            if why == "needs a key":
                button, act = "Add key", lambda b=b: self.hud.ask_key(b)
            elif b == "local" and self.hud.brain == "closed":
                button, act = yours.fill("Open $MODELAPP"), self.hud.start_brain
            if button:
                bw = 72 if button == "Add key" else 92
                self.button(p, QRectF(end - bw, row.center().y() - min(24, high - 2) / 2, bw, min(24, high - 2)), button, act, px=13)
                end -= bw + 6
            half = row.height() / 2
            times = f"{n:,} request" + ("" if n == 1 else "s")
            most = "" if left is None else f"{brains.limit(b):,}"
            rest = "No daily limit" if left is None else f"{left} left of {most} a day"
            wide = 0
            name, px = self.hud.brain_name(b), 15
            if button and most:    # the most it may do in a day also shows before there's a key
                label = f"Max {most} a day"
                w = QFontMetricsF(font(12)).horizontalAdvance(label) + 6
                if QFontMetricsF(font(13)).horizontalAdvance(name) + w + 8 <= end - r.x() - 20:
                    text(p, QRectF(end - w, row.y(), w, row.height()), label, 12, DIM, Qt.AlignRight | Qt.AlignVCenter)
                    end -= w + 6
            if not (button and not n):
                if two:
                    wide = max(QFontMetricsF(font(14, True)).horizontalAdvance(times), 0 if button else QFontMetricsF(font(12)).horizontalAdvance(rest)) + 8
                    text(p, QRectF(end - wide, row.y() + 2, wide, half), times, 14, INK, Qt.AlignRight | Qt.AlignVCenter, True)
                    text(p, QRectF(end - wide, row.y() + half - 2, wide, half), rest if not button else "", 12, "#ff6f9f" if left == 0 else DIM, Qt.AlignRight | Qt.AlignVCenter)
                else:
                    ways = [f"{n:,}"] if button else ["loading"] if self.hud.loading == b else [why, "missing"] if b == "big" and why else [f"{n:,} · no limit", f"{n:,}"] if left is None else [f"{n:,} · {left} left of {most} a day", f"{n:,} · {left} left of {most}", f"{n:,} · {left}/{most}"]
                    need = QFontMetricsF(font(13)).horizontalAdvance(name) + (76 if b == "haiku" else 0)    # the name and the thinking switch keep their place
                    for short in ways:    # the longest that fits
                        wide = QFontMetricsF(font(13)).horizontalAdvance(short) + 10
                        if wide + need <= end - r.x() - 20:
                            break
                    text(p, QRectF(end - wide, row.y(), wide, row.height()), short, 13, "#ff6f9f" if left == 0 else INK, Qt.AlignRight | Qt.AlignVCenter)
            room = end - wide - r.x() - 20
            while px > 11 and QFontMetricsF(font(px)).horizontalAdvance(name) > room:
                px -= 1    # a long model name gets smaller before it's cut off
            if b == "haiku" and not button:    # the thinking switch, as long as there's room beside the name
                named = QFontMetricsF(font(px)).horizontalAdvance(name)
                mode = brains.THINK[d["think"]][0]
                for label in (f"Thinking: {mode}  ▾", f"{mode}  ▾"):
                    cw = QFontMetricsF(font(12)).horizontalAdvance(label) + 18
                    if named + 12 + cw <= room:
                        chip = QRectF(r.x() + 20 + named + 12, row.y() + min(3, (half - 16) / 2 + 1) if two else row.center().y() - 10, cw, min(20, half) if two else 20)
                        self.button(p, chip, label, lambda at=chip: self.hud.think_menu(self.spot(at.bottomLeft())), px=12)
                        break
            text(p, QRectF(r.x() + 20, row.y() + (2 if two else 0), room, half if two else row.height()), name, px)
            if two:
                state = {"ready": "Ready", "starting": "Starting", "off": "Server is off", "closed": yours.fill("$MODELAPP is closed")}.get(self.hud.brain, "") if local and (self.hud.brain != "ready" or not why) else why.removeprefix("is ")[:1].upper() + why.removeprefix("is ")[1:] or "Ready"
                if self.hud.loading == b and state == "Ready":
                    state = "Loading"
                if on:
                    state = "Your choice" + ("" if state == "Ready" else ", " + state[:1].lower() + state[1:])
                elif b == "reader" and state == "Ready":
                    state = "Only reads files"
                elif b == active and state == "Ready":
                    state = "Answering now"
                elif b in smart and state == "Ready":
                    state = "For hard questions"
                text(p, QRectF(r.x() + 20, row.y() + half - 2, room, half), state, 12, DIM)
            y += high
        if d["sums"]:
            text(p, QRectF(r.x(), y, r.width(), 20), f"All together: {asked:,} request" + ("" if asked == 1 else "s") if r.width() > 260 else f"All: {asked:,}", 13, INK)
            text(p, QRectF(r.x(), y, r.width(), 20), f"{free} left today" + (" + local" if r.width() > 260 else ""), 13, DIM, Qt.AlignRight | Qt.AlignVCenter)
            y += 20
        if d["money"] and y + 26 <= r.bottom() + 8:
            money = brains.spent()
            text(p, QRectF(r.x(), y, r.width() - 90, 20), "Spent on Haiku this month", 13, DIM)
            text(p, QRectF(r.x(), y, r.width(), 20), f"{money:.2f} of {brains.MONTH_ILS:.0f} ₪", 13, INK, Qt.AlignRight | Qt.AlignVCenter)
            p.setPen(Qt.NoPen); p.setBrush(color(self.accent, 50)); p.drawRoundedRect(QRectF(r.x(), y + 22, r.width(), 4), 2, 2)
            p.setBrush(self.accent); p.drawRoundedRect(QRectF(r.x(), y + 22, r.width() * min(1, money / brains.MONTH_ILS), 4), 2, 2)


class Chat(Panel):
    title = "Conversation"

    def build(self):
        self.view = plain(QTextEdit(self))
        self.view.setReadOnly(True)
        self.view.setFrameStyle(0)
        self.view.viewport().setAutoFillBackground(False)
        self.view.setFont(font(16))
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for who, line in self.hud.log:
            self.line(who, line)

    def place(self, r):
        self.view.setGeometry(r.toRect())

    def tick(self): pass

    def line(self, who, line):
        cur = self.view.textCursor()
        cur.movePosition(QTextCursor.End)
        if not self.view.document().isEmpty():
            cur.insertBlock()
        f = QTextCharFormat()
        f.setForeground(QColor("#ffb84d") if who == "You" else self.accent.lighter(115))
        cur.insertText(who + "  ", f)
        f.setForeground(INK)
        cur.insertText(line, f)
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())


class Activity(Panel):
    title = "What he did"

    def draw(self, p, r):
        y = r.y()
        for when, what in reversed(self.hud.done):
            if y + 22 > r.bottom() + 6:
                break
            text(p, QRectF(r.x(), y, 46, 22), when, 13, DIM)
            text(p, QRectF(r.x() + 48, y, r.width() - 48, 22), what, 14)
            y += 25
        if not self.hud.done:
            text(p, QRectF(r.x(), y, r.width(), 22), "Nothing yet", 14, DIM)


class Network(Panel):
    title = "Internet"

    def draw(self, p, r):
        hist = self.hud.net
        top = max(50_000, max(max(a, b) for a, b in hist)) if hist else 1
        graph = r.adjusted(0, 28, 0, 0)
        for k, c in ((0, self.accent), (1, QColor("#b18cff"))):
            if len(hist) > 1:
                p.setPen(QPen(c, 2)); p.setBrush(Qt.NoBrush)
                p.drawPolyline([QPointF(graph.right() - (len(hist) - 1 - i) * graph.width() / 59, graph.bottom() - v[k] / top * graph.height()) for i, v in enumerate(hist)])
        d, u = hist[-1] if hist else (0, 0)
        fmt = lambda b: f"{b / 1e6:.1f} MB/s" if b >= 1e5 else f"{b / 1e3:.0f} KB/s"
        text(p, QRectF(r.x(), r.y(), r.width() / 2, 22), "Down " + fmt(d), 14, self.accent.lighter(120))
        text(p, QRectF(r.x() + r.width() / 2, r.y(), r.width() / 2, 22), "Up " + fmt(u), 14, "#b18cff", Qt.AlignRight | Qt.AlignVCenter)


class Drives(Panel):
    title = "Drives"

    def draw(self, p, r):
        y = r.y()
        for name, used, total in self.hud.drives:
            if y + 34 > r.bottom() + 6:
                break
            c = self.accent if used < total * .9 else QColor("#ff6f9f")
            text(p, QRectF(r.x(), y, 50, 22), name, 15, INK, bold=True)
            text(p, QRectF(r.x() + 50, y, r.width() - 50, 22), f"{total - used:,.0f} GB free of {total:,.0f}", 14, DIM, Qt.AlignRight | Qt.AlignVCenter)
            p.setPen(Qt.NoPen); p.setBrush(color(c, 45)); p.drawRoundedRect(QRectF(r.x(), y + 26, r.width(), 6), 3, 3)
            p.setBrush(c); p.drawRoundedRect(QRectF(r.x(), y + 26, r.width() * used / max(total, 1), 6), 3, 3)
            y += 44


class Notes(Panel):
    title = "Notes"

    def build(self):
        self.edit = plain(QTextEdit(self), 90)
        self.edit.setFrameStyle(0)
        self.edit.setAcceptRichText(False)
        self.edit.setFont(font(15))
        self.edit.setPlaceholderText("Write anything. It saves by itself.")
        self.edit.setPlainText(self.hud.notes)
        self.edit.textChanged.connect(self.changed)

    def place(self, r): self.edit.setGeometry(r.toRect())
    def tick(self): pass

    def changed(self):
        self.hud.notes = self.edit.toPlainText()
        for p in self.hud.all_boxes:    # the same notes, as a card on the screen or in the window
            if isinstance(p, Notes) and p is not self and p.edit.toPlainText() != self.hud.notes:
                p.edit.blockSignals(True)
                p.edit.setPlainText(self.hud.notes)
                p.edit.blockSignals(False)
        self.hud.save_soon.start(800)


KINDS = {"core": Core, "stats": Stats, "clock": Clock, "timers": Timers, "todo": Todo, "commands": Commands, "music": Music,
         "brain": Brain, "chat": Chat, "activity": Activity, "network": Network, "drives": Drives, "notes": Notes}
NAMES = {"core": "Bebop", "clock": "Clock"}


def name_of(kind):
    return NAMES.get(kind) or KINDS[kind].title


# ---------------------------------------------------------------- the bar

class Bar(QWidget):
    """A small bar above all windows while Bebop works: what he's doing, Stop, and Allow or No.

    It never takes the keyboard, it isn't in his pictures of the screen, and he can't click it.
    """
    W = 620

    def __init__(self, hud):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.hud, self.line, self.question, self.reply, self.since, self.hits = hud, "", None, None, 0.0, []
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.gone = QTimer(self, singleShot=True, timeout=self.hide)
        self.hidden_from_pictures = False

    def lines(self):
        fm = QFontMetricsF(font(16))
        return fm.boundingRect(QRectF(0, 0, self.W - 48, 2000), int(Qt.TextWordWrap | Qt.AlignLeft), self.question or "").height()

    def fit(self):
        h = 64 if not self.question else min(420, int(self.lines()) + 124)
        area = (self.hud.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        self.setGeometry(area.center().x() - self.W // 2, area.top() + 14, self.W, h)
        self.show()
        self.raise_()
        if not self.hidden_from_pictures:
            pc.hide_from_pictures(self.winId())
            self.hidden_from_pictures = True
        self.update()

    def step(self, line):
        self.gone.stop()
        self.line = line
        self.fit()

    def finish(self, line):
        self.answer(False)
        if self.isVisible():
            self.step(line)
            self.gone.start(min(12000, 3500 + len(line) * 40))

    def ask(self, question, reply):
        self.answer(False)
        self.gone.stop()
        self.question, self.reply, self.since = question, reply, time.time()
        self.fit()

    def refuse(self, how):
        """The user said no himself. Last tasks.txt tells how, because he once didn't know that he had."""
        if self.reply and self.hud.task:
            self.hud.task.trail.append(("said no", f"with {how}: {(self.question or ' ').splitlines()[0][:60]}" if self.hud.task.diving else f"with {how}"))
        self.answer(False)

    def answer(self, yes):
        """reply is (event, list). Clicks in the first moment don't count, so a stray click can't allow anything."""
        if not self.reply or (yes and time.time() - self.since < .6):
            return
        done, out = self.reply
        self.question = self.reply = None
        out.append(yes)
        done.set()
        self.fit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c, w, h = QColor("#ff6f9f" if self.question else self.hud.shown[1]), self.width(), self.height()
        p.setPen(QPen(c, 1.6)); p.setBrush(QColor(6, 24, 42, 248))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 11, 11)
        self.hits = []
        if self.question:
            text(p, QRectF(24, 12, w - 48, 28), "Bebop is asking first", 15, c.lighter(125), bold=True)
            p.setFont(font(16)); p.setPen(INK)
            p.drawText(QRectF(24, 42, w - 48, h - 108), int(Qt.TextWordWrap | Qt.AlignLeft), self.question)
            self.key(p, QRectF(w - 234, h - 54, 100, 40), "No", lambda: self.refuse("the No button"), "#35d6ff")
            self.key(p, QRectF(w - 124, h - 54, 100, 40), "Allow", lambda: self.answer(True), "#ff6f9f")
            self.key(p, QRectF(24, h - 54, 100, 40), "Stop", self.hud.stop, "#86a9bf")
        else:
            p.setPen(Qt.NoPen); p.setBrush(c); p.drawEllipse(QPointF(26, h / 2), 6, 6)
            busy = self.hud.task is not None
            rests = not busy and self.hud.on_break and self.line in self.hud.game.PAUSED.values()
            text(p, QRectF(44, 0, w - (160 if busy else 260 if rests else 64), h), f"{self.hud.game_name} is paused. Alt+B goes on" if rests else self.line, 16)
            if busy:
                self.key(p, QRectF(w - 106, h / 2 - 19, 88, 38), "Pause" if self.hud.playing else "Stop", self.hud.stop, "#ff6f9f")
            elif rests:
                self.key(p, QRectF(w - 200, h / 2 - 19, 88, 38), "Go on", self.hud.start_playing, "#3ce6a8")
                self.key(p, QRectF(w - 106, h / 2 - 19, 88, 38), "End", self.hud.end_playing, "#86a9bf")

    def key(self, p, r, label, fn, col):
        p.setPen(QPen(QColor(col), 1.3))
        p.setBrush(color(col, 90 if r.contains(QPointF(self.mapFromGlobal(self.cursor().pos()))) else 40))
        p.drawRoundedRect(r, 8, 8)
        text(p, r, label, 15, INK, Qt.AlignCenter, True)
        self.hits.append((r, fn))

    def mouseMoveEvent(self, e):
        self.update()

    def mousePressEvent(self, e):
        for r, fn in self.hits:
            if e.button() == Qt.LeftButton and r.contains(e.position()):
                return fn()


class Helper:
    """What a running task may use from the window. Its methods are called from the task's own thread."""

    def __init__(self, hud, job):
        self.hud, self.job, self.task = hud, job, None

    def on_screen(self, fn, wait=120):
        done, out = threading.Event(), []
        self.hud.please.emit(lambda: fn(done, out))
        end = time.time() + wait
        while not done.wait(.1):
            if self.task.stop_flag.is_set() or time.time() > end:
                raise hands.Stopped
        return out[0] if out else None

    def do(self, action, value=None):
        def fn(done, out):
            try:
                if self.job != self.hud.job:
                    return
                said, did = self.hud.do(action, value)
                if did:
                    self.hud.note(did)
                out.append((said, did))
            finally:
                done.set()
        return self.on_screen(fn) or ("It didn't work.", None)

    def ask(self, question):
        def fn(done, out):
            if self.job != self.hud.job:
                return done.set()
            self.hud.bar.ask(question, (done, out))
            first = question.splitlines()[0]
            self.hud.speak((first if len(first) < 110 else "Can I do this?") + " Check the bar at the top of your screen.")
        yes = bool(self.on_screen(fn, wait=300))
        if self.task.stop_flag.is_set():
            raise hands.Stopped
        self.hud.please.emit(lambda: self.hud.note(("Allowed: " if yes else "You said no: ") + question.splitlines()[0]))
        return yes

    def step(self, line):
        def fn():
            if self.job == self.hud.job:
                self.hud.set_state("working")
                self.hud.bar.step(line)
                if line != "Looking at the screen":
                    self.hud.note(line)
        self.hud.please.emit(fn)

    def halt(self):
        """Ends the task the way the Stop button does."""
        self.hud.please.emit(lambda: self.hud.stop() if self.job == self.hud.job else None)

    def progress(self, line):
        """Like step, but only in the bar. For things that change every second."""
        def fn():
            if self.job == self.hud.job:
                self.hud.set_state("working")
                self.hud.bar.step(line)
        self.hud.please.emit(fn)

    def aside(self):
        """Takes the bar away for a click on what is under it. It comes back with the next step."""
        def fn(done, out):
            if self.job == self.hud.job:
                self.hud.bar.hide()
            done.set()
        self.on_screen(fn)
        time.sleep(.15)

    def thinking(self):
        """Shows that Haiku thinks before it answers, so the user knows why it takes longer."""
        def fn():
            if self.job == self.hud.job:
                self.hud.bar.step("Thinking it through")
        self.hud.please.emit(fn)

    def switch_model(self, b):
        """Changes the model while a task runs. The answer comes back to the task, which says it."""
        def fn(done, out):
            try:
                if self.job == self.hud.job:
                    out.append(self.hud.pick_brain(b, quiet=True))
            finally:
                done.set()
        return self.on_screen(fn) or "It didn't work."

    def favorite(self):
        return self.hud.playlist

    def playlists(self, favorite=False):
        """({name: address} of his playlists that are known, were they all read in the last day). An address in one of his shortcuts counts too."""
        known, his = dict(self.hud.playlist_at), self.hud.playlist
        if favorite and his and his not in known:
            for s in self.hud.shortcuts:
                at = next((a for a in (music.address(x["what"]) for x in s["steps"] if x["do"] == "site") if a), "")
                if at and (music.pick(his, [(s["name"], 0)]) or re.search(r"playlist|music|favou?rite", s["name"], re.I)):
                    return {his: at}, False
        return known, time.time() - self.hud.playlists_read < 86400

    def know_playlists(self, found):
        """Remembers where his playlists are, so the next time needs no search."""
        def fn():
            self.hud.playlists_read = time.time()
            if any(self.hud.playlist_at.get(n) != at for n, at in found.items()):
                self.hud.playlist_at.update(dict(list(found.items())[:200]))
                self.hud.save()
        self.hud.please.emit(fn)

    # ---- drawing
    def drawing(self, fn):
        """Runs something on the pen, unless this task was stopped meanwhile."""
        def go():
            if self.job == self.hud.job:
                fn(self.hud.ink)
        self.hud.please.emit(go)

    def mark(self, area, marks, stay=ink.STAY):
        self.drawing(lambda pen: pen.marks.put(area, marks, stay))

    def unmark(self):
        self.hud.please.emit(self.hud.ink.marks.fade)

    def pen(self, fn):
        """Runs fn on the pen and brings back what it says, so he only tells what really happened."""
        def go(done, out):
            try:
                if self.job == self.hud.job:
                    out.append(fn(self.hud.ink))
            finally:
                done.set()
        return self.on_screen(go)

    def card(self, spec, replace=False):
        self.drawing(lambda pen: pen.card(spec, replace))

    def last_card(self):
        return self.hud.ink.last()

    def tell(self, line):
        def go():
            if self.job == self.hud.job:
                self.hud.tell(line, keep=not self.hud.playing)    # what he shouts during a game would push the real chats out of last chats.txt
                self.hud.speak(line)
        self.hud.please.emit(go)

    def show(self, line):
        """Writes something in the chat without saying it, such as a long list."""
        self.hud.please.emit(lambda: self.job == self.hud.job and self.hud.tell(line))

    def quit(self):
        """Closes the whole program, once the user has clicked Allow."""
        self.hud.please.emit(self.hud.close)

    def screen_mode(self):
        """Gets Bebop's big window out of the way, once per task."""
        if getattr(self, "away", False):
            return
        self.away = True

        def fn(done, out):
            if self.hud.front.on_tablet(self.hud):    # there he isn't in the way
                self.away = False
            elif not self.hud.isMinimized() and self.job == self.hud.job:
                self.hud.showMinimized()
                out.append(True)
            done.set()
        down = self.on_screen(fn)
        if self.hud.front.hand_over() or down:
            time.sleep(.5)

    def on_tablet(self):
        return bool(self.hud.front.here)

    def invite(self, win):
        self.hud.please.emit(lambda: self.hud.front.invite(win))

    def back_up(self):
        self.hud.please.emit(self.hud.front.back_up)

    def peek(self, look):
        """Takes a picture with Bebop's big window left out of it, so it can stay open. If Windows can't do that, it goes down."""
        def hide(done, out):
            if self.hud.isMinimized() or not self.hud.isVisible():
                out.append("gone")
            elif self.hud.front.on_tablet(self.hud):    # he's only left out if the picture is of the tablet
                self.hud.front.peeking = True
                out.append("tablet")
            elif pc.hide_from_pictures(int(self.hud.winId())):
                out.append("hidden")
            done.set()

        how = ""
        try:
            how = self.on_screen(hide)
            if how == "hidden":
                time.sleep(.15)
            elif not how:
                self.screen_mode()
            return look()
        finally:
            self.hud.front.peeking = False
            if how != "gone":    # also after Stop: The user's own screenshots must have Bebop in them
                self.hud.please.emit(lambda: pc.hide_from_pictures(int(self.hud.winId()), False))


class Ears:
    """Starts ears.py with a Python of its own, which has the speech packages, and passes messages."""
    PYTHON = HERE.parent / "env" / "Scripts" / "python.exe"

    def __init__(self, got):
        self.got, self.proc, self.over, self.last, self.falls = got, None, False, {}, 0
        self.launch()

    def launch(self):
        self.born = time.time()
        if not (actions.WIN and self.PYTHON.is_file()):
            return
        try:
            self.proc = subprocess.Popen([str(self.PYTHON), "-u", str(HERE / "ears.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=open(HERE / "ears error.txt", "a" if self.falls else "w", encoding="utf-8"), encoding="utf-8", creationflags=0x08000000)
            threading.Thread(target=self.read, daemon=True).start()
        except OSError:
            self.proc = None

    def read(self):
        for line in self.proc.stdout:
            try:
                self.got(json.loads(line))
            except ValueError:
                pass
        if self.over:
            return
        code = self.proc.wait()
        self.falls = self.falls + 1 if time.time() - self.born < 60 else 1    # only quick repeats count
        self.got({"event": "fell", "text": f"voice helper stopped by itself (code {code & 0xFFFFFFFF:#x}), time {self.falls}"})
        if self.falls > 5:
            return self.got({"event": "mic", "ok": False, "text": "the voice helper keeps stopping"})
        time.sleep(2)
        if not self.over:
            self.launch()
            for order in list(self.last.values()):    # mic, hands-free and his volume go back to how they were
                self.tell(**order)

    def tell(self, **order):
        if order.get("do") in ("listen", "free", "volume"):
            self.last[order["do"]] = order
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(json.dumps(order) + "\n")
                self.proc.stdin.flush()
            except OSError:
                pass

    def close(self):
        self.over = True
        if self.proc:
            try:
                self.proc.stdin.close()
            except OSError:
                pass


# ---------------------------------------------------------------- the window

class Loading(str):
    """The model that is loading now. Each one is its own object, so an older one that ends late doesn't count."""


class Hud(QWidget, abilities_page.Abilities, floats.Floats, shortcuts.Shortcuts):
    answered = Signal(int, str, bool)
    local_seen = Signal(str, str)
    please = Signal(object)    # runs a function on the window's own thread
    heard = Signal(dict)
    TOP, BOTTOM, GAP = 62, 78, 5

    def __init__(self):
        super().__init__()
        self.front = None    # tabletfront.py, once the rest is there
        self.setWindowTitle("Bebop")
        self.setMinimumSize(1000, 640)
        self.resize(1500, 880)
        self.setMouseTracking(True)
        self.editing, self.state, self.ghost, self.undo = False, "idle", None, []
        self.panels, self.buttons, self.backdrop = [], [], None
        self.cards, self.page = [], False    # the boxes of the Abilities page, and if that page is open
        self.card_kinds = abilities_page.cards(sys.modules[__name__])
        self.shortcuts_ready(sys.modules[__name__])
        self.model_window = None
        self.log = [("Bebop", yours.fill("Hey $OWNER. Type to me, or say \"Hey Bebop\" and what you want. Ctrl+Alt+X stops me any time."))]
        self.task, self.mic_ok, self.model, self.loading = None, None, "", ""
        self.history, self.done, self.net = [], [], []
        self.game = btd6    # the game he plays, or played last: btd6, devtycoon, or playany for all others
        self.btd6_was, self.tycoon_was = None, None
        self.newest_btd6()
        self.newest_tycoon()
        self.any_was = None
        self.newest_any()
        self.friends = None    # his games on Lichess
        if chessfriends.load().get("on") and chessfriends.load().get("name"):
            QTimer.singleShot(5000, lambda: self.friends or self.friends_on(chessfriends.load()["name"], quiet=True))
        threading.Thread(target=playany.thaw_left, daemon=True).start()    # a game he left frozen goes on again
        self.on_break, self.pausing = False, False    # is a game of BTD6 waiting for him, and did Ctrl+Alt+X pause it just now
        self.job, self.brain, self.checking, self.opened = 0, "starting", False, 0.0
        self.first_look, self.drives = True, actions.drives()
        self.counters, self.last_net = actions.Counters(), psutil.net_io_counters()
        self.used = None    # processor time so far, see cost
        self.ticks, self.trails, self.chats, self.asked = 0, None, None, 0.0
        self.seen = True    # can the user see any of this window?
        self.stats = {"cpu": None, "ram": None, "gpu": None, "vram": None, "disk": None, "cpu_temp": None, "gpu_temp": None}
        self.sensors, self.gpu_both = sensors.Sensors(), []
        self.save_soon = QTimer(self, singleShot=True, timeout=self.save)
        data = self.load()
        self.todo, self.timers, self.notes, self.slots, self.mic = data["todo"], data["timers"], data["notes"], data["slots"], data["mic"]
        self.voice, self.free, self.free_why = data["voice"], data["free"], ""
        self.calls = data["calls"]
        self.last_diver = None    # how that work went
        self.gave_up = "", 0.0    # what the normal way couldn't do and when, for "do it" and "why not"
        self.last_dive = "", 0.0    # the last work in that mode and when, for "try again"
        self.dive = data["dive"]    # Skydive mode: work on the PC goes live, see skydive.py
        self.loud = max(0, min(100, data["loud"]))    # his voice's volume in percent, not the PC's
        self.loud_bar, self.loud_drag = QRectF(), False
        self.playlist = data["playlist"]    # his favorite one
        self.playlist_at, self.playlists_read = {k: v for k, v in data["playlist_at"].items() if isinstance(v, str) and music.address(v)}, 0.0    # where his playlists are, by name
        self.sounds = data["sounds"]    # the small ones for heard, done and failed
        self.overdrive = data["overdrive"]    # his other look, see skin.py
        skin.wear(sys.modules[__name__], self.overdrive)
        self.skin_at, self.typed = 0.0, False    # when the look changed, if nothing else was asked since. typed: is this request from the keyboard?
        self.draft = None, None    # the title of a card that is still being written, and the card before
        self.told_of = None, 0.0    # the last topic he told about, and when
        self.hushed = 0.0    # when the user last told him to shut up
        self.him_at = self.full_at = 0.0    # when Bebop's own window was moved, and when the browser went full screen
        self.sought = "", 0.0    # what he last wanted to open or find
        self.said_last = "", 0.0
        self.tour = None    # the card with a topic that he's reading from now: (what its parts are called, the box)
        self.slow_told = False    # did he say that the model runs on the processor
        self.picked_at = 0.0    # when he last chose a video for the user
        self.pause_at = 0.0    # when he last asked to pause something
        self.files, self.links_off = data["files"], [k for k in data["links_off"] if isinstance(k, str)]    # the file ball in the middle
        self.ball, self.scanning = None, False
        self.look = data["look"] if data["look"] in skylook.LOOKS else "neurons"
        self.map_said = ""
        self.map, self.map_born, self.map_at, self.map_job, self.shelf, self.started = None, 0.0, None, 0, [], {}    # the calm view, when it came, what it shows, the games on it, and when each was started
        self.known_files = None
        self.every, self.waiting, self.about = None, None, None    # all his files and when he looked, his open question about them, the file they talk about
        self.eye, self.eye_says, self.eye_seen, self.eye_free, self.eye_fps = None, "", (0.0, True), 0.0, []    # hand control: the camera's helper, what it says, if the ball is in sight, since when it was
        self.muted, self.missed, self.missed_why = False, 0.0, ""
        self.entry = plain(QLineEdit(self), 200)
        self.entry.setFrame(False)
        self.entry.setFont(font(18))
        self.entry.setTextMargins(18, 0, 18, 0)
        self.entry.setPlaceholderText("Talk to Bebop")
        self.entry.returnPressed.connect(self.send)
        self.entry.textEdited.connect(self.get_ready)
        self.answered.connect(self.on_answer)
        self.local_seen.connect(self.on_local)
        self.please.connect(lambda fn: fn())
        self.heard.connect(self.on_heard)
        self.bar = Bar(self)
        self.ink = ink.Ink()
        self.ears = Ears(self.heard.emit)
        self.ears.tell(do="listen", on=self.mic)
        self.ears.tell(do="free", on=self.free, calls=self.calls)
        self.ears.tell(do="volume", at=self.loud)
        threading.Thread(target=self.watch_stop, daemon=True).start()
        threading.Thread(target=self.watch_playing, daemon=True).start()
        self.checks, self.brain_checked = [f"started {datetime.now():%Y-%m-%d %H:%M}"], False
        self.write_check([people.summary()])
        if actions.WIN:
            threading.Thread(target=lambda: self.write_check([games.summary()]), daemon=True).start()
        self.ready_online()
        self.whisper = speech.Speech(lambda line: self.please.emit(lambda: self.write_check([line])))
        if actions.WIN:
            self.whisper.start()
            threading.Thread(target=lambda: self.write_check(["apps he can open: %d, WhatsApp %s" % (
                len(actions.store_apps()), "found" if actions.best_app("whatsapp", {**actions.store_apps(), **actions.start_menu()}) else "NOT found")]),
                daemon=True).start()
            threading.Thread(target=lambda: self.write_check(hands.self_check()), daemon=True).start()
        self.card_slots = data["card_slots"]
        self.floats_ready(sys.modules[__name__], {**KINDS, **self.card_kinds}, data["float_at"])
        self.front = tabletfront.Front(self)
        self.build(data["layout"])
        self.abilities_ready(data["cards"])
        for keys, fn in (("Ctrl+E", self.toggle_edit), ("Ctrl+Z", self.do_undo), ("F11", self.toggle_full), ("Esc", self.escape)):
            QShortcut(QKeySequence(keys), self, activated=fn)
        self.beat = QTimer(self, interval=1000, timeout=self.tick)
        self.beat.start()
        self.rest = QTimer(self, singleShot=True, timeout=lambda: self.set_state("idle"))
        psutil.cpu_percent()
        self.tick()
        self.entry.setFocus()
        self.scan_files()

    # ---- saving
    def load(self):
        base = {"layout": copy.deepcopy(DEFAULT), "todo": [], "timers": [], "notes": "", "slots": {}, "mic": True, "voice": True, "loud": 100, "free": False, "calls": False, "playlist": "", "playlist_at": {}, "files": True, "links_off": [], "look": "neurons", "dive": False, "cards": copy.deepcopy(abilities_page.LAYOUT), "card_slots": {}, "float_at": {}, "overdrive": False, "sounds": True}
        try:
            got = json.loads(SAVE.read_text(encoding="utf-8"))
            good = lambda lay, kinds=KINDS: [i for i in lay if i[0] in kinds and len(i) == 6 and i[1] + i[3] <= COLS and i[2] + i[4] <= ROWS]
            base.update({k: got[k] for k in base if type(got.get(k)) is type(base[k])})
            base["layout"] = good(base["layout"])
            base["slots"] = {k: good(v) for k, v in base["slots"].items()}
            base["cards"] = good(base["cards"], self.card_kinds) or copy.deepcopy(abilities_page.LAYOUT)
            base["card_slots"] = {k: good(v, self.card_kinds) for k, v in base["card_slots"].items()}
        except FileNotFoundError:
            pass
        except (ValueError, OSError, TypeError, IndexError, KeyError):
            try:    # keep the broken file, so nothing is lost
                SAVE.replace(SAVE.with_suffix(".broken.json"))
            except OSError:
                pass
            base = {"layout": copy.deepcopy(DEFAULT), "todo": [], "timers": [], "notes": "", "slots": {}, "mic": True, "voice": True, "loud": 100, "free": False, "calls": False, "playlist": "", "playlist_at": {}, "files": True, "links_off": [], "look": "neurons", "dive": False, "cards": copy.deepcopy(abilities_page.LAYOUT), "card_slots": {}, "float_at": {}, "overdrive": False, "sounds": True}
        return base

    def save(self):
        data = {"layout": [p.item for p in self.panels if not p.guest], "todo": self.todo, "timers": self.timers, "notes": self.notes, "slots": self.slots, "mic": self.mic, "voice": self.voice, "loud": self.loud, "free": self.free, "calls": self.calls, "playlist": self.playlist, "playlist_at": self.playlist_at, "files": self.files, "links_off": self.links_off, "look": self.look, "dive": self.dive, "cards": [c.item for c in self.cards], "card_slots": self.card_slots, "float_at": self.float_at, "overdrive": self.overdrive, "sounds": self.sounds}
        try:
            tmp = SAVE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, SAVE)
        except OSError:
            self.tell("I couldn't save your layout. Check that this folder isn't read-only.")

    # Edit layout works on the page that is open: the panels of the main page, or the boxes of the Abilities page
    boxes = property(lambda s: s.cards if s.page else s.panels)
    kinds = property(lambda s: s.card_kinds if s.page else KINDS)
    my_slots = property(lambda s: s.card_slots if s.page else s.slots)

    def layout_items(self):
        return [p.item for p in self.boxes]

    # ---- grid
    def cell(self):
        return (self.width() - 20) / COLS, (self.height() - self.TOP - self.BOTTOM) / ROWS

    def geo(self, x, y, w, h):
        cw, ch = self.cell()
        g = self.GAP
        l, t = round(10 + x * cw + g), round(self.TOP + y * ch + g)
        return QRect(l, t, round(10 + (x + w) * cw - g) - l, round(self.TOP + (y + h) * ch - g) - t)

    def arrange(self):
        for p in self.panels + self.cards:
            if not (p.drag and not p.drag[0]) and not p.floating:
                p.setGeometry(self.geo(*p.item[1:5]))

    def build(self, items):
        for p in self.boxes:
            p.hide()
            p.deleteLater()
        self.boxes[:] = [self.kinds[i[0]](self, list(i)) for i in items]
        self.arrange()
        self.show_boxes()
        for p in self.boxes:
            p.show()

    def show_boxes(self):
        """Text boxes inside panels must not catch the mouse in edit mode."""
        for p in self.boxes:
            for c in p.findChildren(QWidget):
                c.setAttribute(Qt.WA_TransparentForMouseEvents, self.editing)

    def moveEvent(self, e):
        if self.front:
            self.front.check()

    def changeEvent(self, e):
        super().changeEvent(e)
        if self.front and e.type() == QEvent.ActivationChange and self.isActiveWindow():
            self.front.active()
        elif self.front and e.type() == QEvent.WindowStateChange:
            self.front.check()

    def resizeEvent(self, e):
        self.backdrop = None
        self.arrange()
        w = min(820, self.width() - 460)
        self.entry.setGeometry(round((self.width() - w) / 2), self.height() - 62, w, 46)

    @staticmethod
    def overlap(a, b):
        return a[1] < b[1] + b[3] and b[1] < a[1] + a[3] and a[2] < b[2] + b[4] and b[2] < a[2] + a[4]

    def remember(self, before=None):
        self.undo.append(copy.deepcopy(before or self.layout_items()))
        del self.undo[:-50]

    def do_undo(self):
        if self.editing and self.undo:
            self.build(self.undo.pop())
            self.save()
            self.update()

    def preview_move(self, panel, mouse):
        """Shows where a dragged panel would land: free space, or a swap."""
        cw, ch = self.cell()
        _, _, _, w, h, _ = panel.item
        x = min(COLS - w, max(0, round((panel.x() - 10) / cw)))
        y = min(ROWS - h, max(0, round((panel.y() - self.TOP) / ch)))
        want = [None, x, y, w, h]
        others = [p for p in self.boxes if p is not panel]
        over = next((p for p in others if p.geometry().contains(mouse)), None)
        if over:
            self.ghost = ("swap", over)
        elif not any(self.overlap(want, p.item) for p in others):
            self.ghost = ("free", (x, y))
        else:
            self.ghost = None
        self.update()

    def finish_drag(self, panel, resized, before):
        old = copy.deepcopy(before)
        if not resized and self.ghost:
            kind, where = self.ghost
            if kind == "free":
                panel.item[1:3] = where
            else:
                panel.item[1:5], where.item[1:5] = where.item[1:5], panel.item[1:5]
        self.ghost = None
        if old != self.layout_items():
            self.remember(old)
            self.save()
        self.arrange()
        self.update()

    def try_resize(self, panel, ed, d, before):
        """Drags edges by whole cells. Neighbours in the way shrink to make room."""
        cw, ch = self.cell()
        dx, dy = round(d.x() / cw), round(d.y() / ch)
        i = self.boxes.index(panel)
        _, x, y, w, h, _ = before[i]
        x2, y2 = x + w, y + h
        if "l" in ed: x = max(0, min(x2 - MIN_W, x + dx))
        if "r" in ed: x2 = min(COLS, max(x + MIN_W, x2 + dx))
        if "t" in ed: y = max(0, min(y2 - MIN_H, y + dy))
        if "b" in ed: y2 = min(ROWS, max(y + MIN_H, y2 + dy))
        me = [None, x, y, x2 - x, y2 - y]
        new = [list(b) for b in before]
        new[i][1:5] = me[1:]
        was = before[i]
        for j, o in enumerate(new):
            if j == i or not self.overlap(me, o):
                continue
            ox, oy, ox2, oy2 = o[1], o[2], o[1] + o[3], o[2] + o[4]
            if o[1] >= was[1] + was[3]: ox = x2
            elif ox2 <= was[1]: ox2 = x
            elif o[2] >= was[2] + was[4]: oy = y2
            else: oy2 = y
            if ox2 - ox < MIN_W or oy2 - oy < MIN_H:
                return    # the neighbour is as small as it gets
            o[1:5] = [ox, oy, ox2 - ox, oy2 - oy]
        for p, n in zip(self.boxes, new):
            p.item[1:5] = n[1:5]
        self.arrange()

    def remove(self, panel):
        self.remember()
        self.boxes.remove(panel)
        panel.hide()
        panel.deleteLater()
        self.save()

    def add(self, kind):
        self.remember()
        items = self.layout_items()
        for w, h in ((8, 6), (6, 6), (6, 5), (6, 4), (5, 4), (4, 4), (4, 3)):
            for y in range(ROWS - h + 1):
                for x in range(COLS - w + 1):
                    new = [kind, x, y, w, h, 0]
                    if not any(self.overlap(new, i) for i in items):
                        return self.put(new)
        # no room: split the biggest panel that can be split
        for big in sorted(self.boxes, key=lambda p: -p.item[3] * p.item[4]):
            _, x, y, w, h, _ = big.item
            if w >= h and w >= 2 * MIN_W:
                big.item[3] = w - w // 2
                return self.put([kind, x + w - w // 2, y, w // 2, h, 0])
            if h >= 2 * MIN_H:
                big.item[4] = h - h // 2
                return self.put([kind, x, y + h - h // 2, w, h // 2, 0])
        self.undo.pop()
        self.tell("There's no room for another panel. Remove one first.")

    def put(self, item):
        p = self.kinds[item[0]](self, item)
        self.boxes.append(p)
        self.arrange()
        self.show_boxes()
        p.show()
        self.save()

    # ---- menus and modes
    def menu(self):
        m = QMenu(self)
        m.setFont(font(15))
        pal = m.palette()
        for role, c in ((QPalette.Window, "#0a2338"), (QPalette.Base, "#0a2338"), (QPalette.WindowText, "#e4f6ff"),
                        (QPalette.Text, "#e4f6ff"), (QPalette.Highlight, "#1b6f96"), (QPalette.HighlightedText, "#ffffff")):
            pal.setColor(role, QColor(c))
        m.setPalette(pal)
        return m

    def add_menu(self, at):
        m, have = self.menu(), {p.kind for p in self.boxes}
        for kind in self.kinds:
            if kind not in have:
                m.addAction(self.card_kinds[kind].title or "His last answer" if self.page else name_of(kind), lambda k=kind: self.add(k))
        if m.isEmpty():
            m.addAction("Every panel is already on the screen").setEnabled(False)
        m.exec(self.mapToGlobal(at))

    def layouts_menu(self, at):
        m = self.menu()
        for n in ("1", "2", "3"):
            if n in self.my_slots:
                m.addAction(f"Use layout {n}", lambda n=n: self.use(self.my_slots[n]))
        if self.my_slots:
            m.addSeparator()
        for n in ("1", "2", "3"):
            m.addAction(f"Save this as layout {n}" + (" (replaces it)" if n in self.my_slots else ""), lambda n=n: self.keep_layout(n))
        m.addSeparator()
        m.addAction("Back to the original layout", lambda: self.use(abilities_page.LAYOUT if self.page else DEFAULT))
        m.exec(self.mapToGlobal(at))

    def use(self, items):
        self.remember()
        self.build(copy.deepcopy(items))
        self.save()

    def keep_layout(self, n):
        self.my_slots[n] = copy.deepcopy(self.layout_items())
        self.save()
        self.note(f"Saved layout {n}")

    def toggle_edit(self):
        self.close_ball()    # the ball has to be in the window for this
        self.editing = not self.editing
        self.show_boxes()
        self.update()
        for p in self.boxes:
            p.setCursor(Qt.ArrowCursor)
            p.update()

    def meant_him(self, line):
        """True if "full screen" was about Bebop's own window: right after he moved it, or as a correction ("No, not the browser, Bebop")."""
        if self.playing:
            return False
        if time.time() - self.him_at < 60 and actions.JUST_FULL.fullmatch(actions.plain(line)):
            self.stop(quiet=True)
            self.answer_now(self.resize_himself("full"))
            return True
        if time.time() - self.full_at < 90 and actions.no_him(line):
            self.full_at = 0.0
            self.stop(quiet=True)

            def swap(task):
                task.trail.append(("browser", task.do_browser("exit_fullscreen")))
                done, said = threading.Event(), []

                def mine():
                    said.append(self.resize_himself("full"))
                    self.raise_()
                    self.activateWindow()
                    done.set()
                self.please.emit(mine)
                done.wait(4)
                return said[0] if said else "I left full screen in the browser."
            self.begin(line, swap)
            return True
        return False

    def where_else(self, line):
        """\"On Google\" right after "Open KSP" means to look for KSP there."""
        where, (name, at) = actions.where_else(line), self.sought
        if where and name and time.time() - at < 120:
            self.sought = name, time.time()
            return f"search {name} on {where}"
        self.sought = "", 0.0
        cmd = actions.parse(line)
        if cmd and cmd[0] in ("open", "search") and not actions.site_of(cmd[1]):
            self.sought = cmd[1], time.time()
        elif cmd and cmd[0] == "tool" and cmd[1][0] == "open_youtube":
            self.sought = cmd[1][1]["search"], time.time()
        return line

    def toggle_full(self):
        self.setWindowState(self.windowState() ^ Qt.WindowFullScreen)    # so it goes back to how it was, also to maximized

    def resize_himself(self, how):
        """His own window: full, back, big, or show for as it is. Returns what to say."""
        now = self.windowState() & ~Qt.WindowMinimized
        full, big = bool(now & Qt.WindowFullScreen), bool(now & Qt.WindowMaximized)
        self.him_at = time.time()
        want = {"full": now | Qt.WindowFullScreen, "big": Qt.WindowMaximized, "back": now & ~Qt.WindowFullScreen if full else Qt.WindowNoState}.get(how, now)
        self.setWindowState(want)
        if how == "full":
            return "I'm already full screen." if full else "I'm full screen. Press Esc or say \"make Bebop normal\" to go back." if self.isFullScreen() else "Windows didn't let me go full screen."
        if how == "big":
            return "I'm already maximized." if big and not full else "I'm maximized."
        if how == "back":
            return "I left full screen." if full else "I'm smaller again." if big else "I'm already at my normal size."
        return "Here I am."

    def escape(self):
        if self.editing: self.toggle_edit()
        elif self.page: self.show_page(False)
        elif self.isFullScreen(): self.toggle_full()
        else: self.stop()

    # ---- drawing
    def sky(self):
        """The picture behind the panels. Drawn once for each size of the window."""
        w, h = self.width(), self.height()
        if not self.backdrop:
            self.backdrop = night(w, h, self.devicePixelRatioF())
        return self.backdrop

    def paintEvent(self, e):
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(0, 0, self.sky())
        self.buttons = []
        label, c = self.shown
        p.setPen(Qt.NoPen); p.setBrush(QColor(c)); p.drawEllipse(QPointF(27, 31), 6, 6)
        text(p, QRectF(44, 14, 110, 34), "Bebop", 25, INK, bold=True)
        x = w - 16
        tools = [("Done", self.toggle_edit), ("Undo", self.do_undo), ("Layouts", self.layouts_menu), ("Add panel", self.add_menu)] \
            if self.editing else [("Edit layout", self.toggle_edit), ("Full screen", self.toggle_full), (f"{'Pause' if self.playing else 'Go on with' if self.on_break else 'Play'} {self.game_name}", self.flip_playing)] + \
            ([(f"End {self.game_name}", self.end_playing)] if self.on_break and not self.playing else []) + \
            ([(self.free_label(), self.toggle_free), (self.mic_label(), self.toggle_mic), ("Voice is on" if self.voice else "Voice is off", self.toggle_voice)] if self.ears.proc else [])
        for name, fn in tools:
            bw = QFontMetricsF(font(15)).horizontalAdvance(name) + 34
            x -= bw
            self.tool(p, QRectF(x, 14, bw, 36), name, fn, name == "Done", not (name == "Undo" and not self.undo))
            x -= 10
        if not self.editing:    # the switch between his two pages, beside his name
            self.tool(p, QRectF(136, 14, 94, 36), "Main page" if self.page else "Abilities", self.flip_page, self.page)
        self.loud_bar = QRectF()
        if self.ears.proc and not self.editing:
            bw = min(128, x - 269)
            if bw >= 70:    # no room beside his name in a very small window
                x -= bw
                self.draw_loud(p, QRectF(x, 14, bw, 36))
                x -= 10
        left = 136 if self.editing else 244
        text(p, QRectF(left, 17, max(0, x - left), 30), "Drag a panel to move it. Pull its edges to resize it." if self.editing else self.status(), 15, DIM)
        # talk bar
        e = QRectF(self.entry.geometry())
        p.setBrush(Qt.NoBrush)
        for grow, a in ((5, 30), (3, 60), (1, 200)):
            p.setPen(QPen(color(c, a), 2)); p.drawRoundedRect(e.adjusted(-grow, -grow, grow, grow), 8 + grow, 8 + grow)
        self.tool(p, QRectF(e.x() - 126, e.y(), 110, 46), "New chat", self.new_chat)
        self.tool(p, QRectF(e.x() - 226, e.y(), 90, 46), "Skydive", self.toggle_dive, self.dive)
        self.tool(p, QRectF(e.right() + 16, e.y(), 84, 46), "Send", self.send, True)
        self.tool(p, QRectF(e.right() + 110, e.y(), 84, 46), "Stop", self.stop, False, col="#ff6f9f")
        if self.editing:
            cw, ch = self.cell()
            p.setPen(Qt.NoPen); p.setBrush(color("#35d6ff", 90))
            for i in range(COLS + 1):
                for j in range(ROWS + 1):
                    p.drawEllipse(QPointF(10 + i * cw, self.TOP + j * ch), 1.3, 1.3)
            if self.ghost:
                kind, where = self.ghost
                mover = next((q for q in self.boxes if q.drag), None)
                if mover:
                    r = where.geometry() if kind == "swap" else self.geo(*where, *mover.item[3:5])
                    p.setBrush(color("#35d6ff", 45)); p.setPen(QPen(QColor("#35d6ff"), 2, Qt.DashLine))
                    p.drawRoundedRect(QRectF(r), 9, 9)

    def draw_loud(self, p, r):
        """The volume bar of his voice. Click it, drag it, or turn the wheel over it."""
        self.loud_bar, on = r, self.voice and self.loud > 0
        hover = self.loud_drag or r.contains(QPointF(self.mapFromGlobal(self.cursor().pos())))
        c = ACCENTS[0] if on else "#5b7a8c"
        text(p, QRectF(r.x(), r.y() + 1, r.width(), 18), f"Voice volume {self.loud}%", 12, INK if hover and on else DIM, Qt.AlignCenter)
        line = QRectF(r.x() + 7, r.y() + 24, r.width() - 14, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(color(c, 45)); p.drawRoundedRect(line, 3, 3)
        full = QRectF(line.x(), line.y(), line.width() * self.loud / 100, line.height())
        p.setBrush(color(c, 210)); p.drawRoundedRect(full, 3, 3)
        p.setBrush(INK if on else DIM); p.drawEllipse(QPointF(full.right(), line.center().y()), *([7, 7] if hover else [5.5, 5.5]))

    def set_loud(self, percent):
        self.loud = max(0, min(100, round(percent)))
        self.ears.tell(do="volume", at=self.loud)
        self.save_soon.start(600)
        self.update(0, 0, self.width(), self.TOP)

    def loud_at(self, x):
        """The percent under the mouse, in steps of 5."""
        line = self.loud_bar.adjusted(7, 0, -7, 0)
        self.set_loud(round((x - line.x()) / line.width() * 20) * 5)

    def try_loud(self):
        """Lets the user hear the new volume, unless Bebop is busy."""
        if self.loud and self.state == "idle" and not self.task and not self.playing:
            self.speak("This is how loud I am now.")

    def mouseReleaseEvent(self, e):
        if self.loud_drag and e.button() == Qt.LeftButton:
            self.loud_drag = False
            self.try_loud()
            self.update()

    def wheelEvent(self, e):
        if self.loud_bar.contains(e.position()) and e.angleDelta().y():
            self.set_loud(self.loud + (5 if e.angleDelta().y() > 0 else -5))

    def tool(self, p, r, name, fn, main=False, on=True, col=None):
        hover = on and r.contains(QPointF(self.mapFromGlobal(self.cursor().pos())))
        col = col or ACCENTS[0]
        p.setPen(QPen(color(col, 200 if on else 60), 1.2))
        p.setBrush(color(col, (120 if hover else 80) if main else (55 if hover else 18)))
        p.drawRoundedRect(r, 8, 8)
        text(p, r, name, 15, INK if on else DIM, Qt.AlignCenter, main)
        if on:
            self.buttons.append((r, fn))

    def mouseMoveEvent(self, e):
        if self.loud_drag:
            return self.loud_at(e.position().x())
        self.setCursor(Qt.PointingHandCursor if any(r.contains(e.position()) for r, _ in [*self.buttons, (self.loud_bar, None)]) else Qt.ArrowCursor)
        self.update(0, 0, self.width(), self.TOP)
        self.update(0, self.height() - self.BOTTOM, self.width(), self.BOTTOM)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            if self.loud_bar.contains(e.position()):
                self.loud_drag = True
                return self.loud_at(e.position().x())
            for r, fn in self.buttons:
                if r.contains(e.position()):
                    fn(r.bottomLeft().toPoint()) if fn in (self.add_menu, self.layouts_menu) else fn()
                    return self.update()

    # ---- once a second
    def look_around(self):
        """Notices when other windows cover all of Bebop, and shows everything fresh when he's in sight again."""
        if not self.isVisible():    # he's just starting
            return
        ball = self.ball_card
        seen = not self.isMinimized() and not (ball and ball.in_view() and ball.geometry().contains(self.geometry())) and pc.in_sight(self.winId())
        if seen != self.seen:
            self.seen = self.sensors.seen = seen
            if seen:
                self.update()
                for p in self.panels + self.cards:
                    if p.isVisible():
                        p.update()

    def cost(self):
        """How much of the processor Bebop used since the last time, for check.txt: 100% is the whole processor, like in Task Manager."""
        now, used, cores = time.time(), {}, psutil.cpu_count() or 1
        for name, pid in (("window", os.getpid()), ("ears", getattr(self.ears.proc, "pid", None))):
            try:
                t = psutil.Process(pid).cpu_times() if pid else None
                used[name] = t.user + t.system if t else 0.0
            except psutil.Error:
                used[name] = 0.0
        old, self.used = self.used, (now, used)
        memory = "" if not used["window"] else f", memory {psutil.Process().memory_info().rss / 1e6:.0f} MB"
        return "" if not old else "processor use: " + ", ".join(f"{n} {max(0, used[n] - old[1][n]) / (now - old[0]) / cores * 100:.2f}%" for n in used) + f" of {cores} threads, {'in sight' if self.seen else 'covered or minimized'}" + memory

    def tick(self):
        self.front.check()
        if not self.seen or self.isMinimized() or self.ticks % 3 == 0:
            self.look_around()
        s = self.stats
        s.update(self.counters.read())
        s["ram"] = psutil.virtual_memory().percent
        windows_gpu, real = s["gpu"], self.sensors.now
        s.update(cpu_temp=real["cpu_temp"], gpu_temp=real["gpu_temp"], gpu=windows_gpu if real["gpu"] is None else real["gpu"])
        self.ticks += 1
        if self.ticks > 60:    # by then check.txt has both
            self.counters.want("gpu", real["gpu"] is None)
        if self.ticks == 60 or self.ticks in (360, 1200, 3600):
            self.write_check([line for line in [self.cost()] if line])
            if self.ticks in (60, 360) and not self.slow_told:
                threading.Thread(target=lambda: self.on_processor(pccare.on_processor()), daemon=True).start()
            if self.ticks in (360, 3600):    # Llama Server once used 31% of the memory. This shows what for
                threading.Thread(target=lambda: self.please.emit(lambda lines=pccare.model_memory(): self.write_check(lines)), daemon=True).start()
        self.gpu_both.append((real["gpu"], windows_gpu))
        if self.ticks in (8, 60, 300, 1200):
            show = lambda v: "-" if v is None else round(v, 1)
            both = [g for g in self.gpu_both if None not in g]    # since the last line, to see which of the two is right
            mean = lambda i: show(sum(g[i] for g in both) / len(both)) if both else "-"
            self.gpu_both = []
            self.write_check([f"graphics card: AMD's driver {show(real['gpu'])}% (average {mean(0)}, most {show(max((g[0] for g in both), default=None))}), Windows {show(windows_gpu)}% (average {mean(1)}, most {show(max((g[1] for g in both), default=None))}), {show(real['gpu_temp'])} C ({self.sensors.said})",
                              f"processor: {show(s['cpu_temp'])} C ({self.sensors.cpu_said})"])
        if self.ticks == 5:    # for finding out why a gauge is empty
            self.write_check(["gauges: " + ", ".join(f"{k} {'-' if s[k] is None else round(s[k], 1)}" for k in ("cpu", "disk", "gpu", "vram")) + f" {self.counters.codes}"])
        if s["cpu"] is None:
            s["cpu"] = psutil.cpu_percent()
        n = psutil.net_io_counters()
        self.net.append((max(0, n.bytes_recv - self.last_net.bytes_recv), max(0, n.bytes_sent - self.last_net.bytes_sent)))
        self.last_net = n
        del self.net[:-60]
        now = time.time()
        for t in [t for t in self.timers if t["end"] <= now]:
            self.timers.remove(t)
            self.save()
            self.ring()
            self.remind(f"Time's up: {t['label']}", 8000)
            self.note(f"Timer: {t['label']}")
            self.set_state("alarm", 8000)
            QApplication.alert(self)
        for t in self.timers:
            if t["end"] - now <= 60 and t["total"] > 70 and not t.get("warned"):    # a timer of a minute needs no warning
                t["warned"] = True
                self.save()
                name = re.sub(r"^(\d+) minutes$", r"\1 minute", t["label"])
                name = (re.sub(r"\s*\btimer$", "", name, flags=re.I) + " timer").strip()    # "1 hour timer" is a timer already
                self.remind(f"{'One minute' if t['end'] - now > 50 else 'Less than a minute'} left on your {name}.", 6000)
        self.abilities_tick()
        if self.ticks % 60 == 0 and self.map and self.look != "all" and self.map_at is None and not self.isMinimized():
            self.show_map(None, quiet=True)    # what he opened in the meantime
        if self.ticks % 600 == 0 and not self.isMinimized():
            self.scan_files()
        if self.eye:
            core = next((p for p in self.panels if p.kind == "core"), None)
            if core:
                self.hands_free(core)
            if not core or time.monotonic() - self.eye_free > 180:    # nobody uses it, so the camera goes off
                self.set_hands(False, "not used")
                self.tell("I turned hand control and the camera off, because the ball was out of sight for a while.")
        if int(now) % 15 == 0 and any(p.kind == "drives" for p in self.all_boxes):
            self.drives = actions.drives()
        if not self.checking and (self.first_look or int(now) % 5 == 0):
            self.checking = True
            threading.Thread(target=self.look_local, daemon=True).start()
        if self.seen:
            for p in self.panels:
                p.tick()
        self.tick_floats()

    def look_local(self):
        try:
            seen = "ready" if actions.server_models() is not None else "off" if actions.bionic_open() else "closed"
        except Exception:
            seen = "closed"
        try:
            model = actions.current_model() if seen == "ready" else ""
        except Exception:
            model = ""
        self.local_seen.emit(seen, model)

    def on_local(self, seen, model=""):
        """Keeps the Brain panel right. When Bebop starts and the model program is closed, it opens the model program once."""
        self.checking = False
        self.model = model or self.model
        first, self.first_look = self.first_look, False
        if seen == "closed" and first:
            return self.start_brain()
        if seen != "ready" and time.time() - self.opened < 90:
            seen = "starting"
        if seen == "ready" and self.brain != "ready" and self.opened:
            self.tell(f"The model on your PC is ready: {self.model}.")
        if seen == "off" and self.brain != "off":
            self.tell(yours.fill("$MODELAPP is open, but its server is off. In $MODELAPP, load Qwen and turn on the server."))
        self.brain = seen
        if seen == "ready" and not self.brain_checked and not self.task and actions.WIN:
            self.brain_checked = True
            threading.Thread(target=lambda: self.write_check(hands.brain_check()), daemon=True).start()

    # ---- the models
    def show_period(self, k):
        brains.DATA["period"] = k
        brains.save()
        for p in self.all_boxes:
            p.update()

    def period_menu(self, at):
        m = self.menu()
        for k, (label, _) in brains.PERIODS.items():
            pick = m.addAction(label, lambda k=k: self.show_period(k))
            pick.setCheckable(True)
            pick.setChecked(k == brains.DATA["period"])
        m.exec(self.mapToGlobal(at))

    def pick_brain(self, b, aloud=False, quiet=False):
        """Makes this the model that gets asked first. quiet: only returns the sentence, for a task that says it itself."""
        if brains.why_not(b) == "needs a key" and not aloud and not quiet:
            return self.ask_key(b)
        if b == "reader":
            why = brains.why_not(b)
            line = "Gemma only reads files. Ask me what a file says and I'll use it by myself." if not why else f"Gemma {why}. Until then I read files on this PC."
            return self.answer_now(line) if aloud else self.tell(line)
        name, was = self.brain_name(b), brains.DATA["pick"]
        line = ""
        again = b == "big" and b in brains.RESTS    # it didn't load before
        if was != b or again or aloud or quiet:
            brains.pick(b)
            why = brains.why_not(b)
            line = f"I'm on {name} now." if not why else f"I'll use {name} first, but it {why}. Until then it's {brains.short(brains.now())}."
            if again or was != b and "big" in (was, b):    # the model program keeps one model loaded. Leaving the 9B also gives its memory back
                self.load_local("big" if b == "big" and not why else "local")
                line += " It takes up to 20 seconds to load." if b == "big" and not why else ""
            self.ready_online()
            skydive.BIG["name"] = None    # what counts as bigger depends on this choice
            self.note(f"Changed to {name}")
            if not quiet:
                self.answer_now(line) if aloud else self.tell(line)
        for p in self.all_boxes:
            p.update()
        return line

    def brain_name(self, b):
        return brains.DATA["names"].get(b) or self.real_name(b)

    def real_name(self, b):
        """The exact name, also of the models in the model program."""
        name = actions.HAVE.get(b) or (self.model if b == "local" else "")
        return actions.ANSWERED.get(name, name) or brains.BRAINS[b]["name"]

    def load_local(self, b):
        """the model program loads the model that Bebop uses from now on, so the next request doesn't have to wait for all of it."""
        if self.brain != "ready" or self.task:
            return
        turn = self.loading = Loading(b)

        def go():
            while hands.BUSY.locked():    # it's still loading the one from before
                time.sleep(.1)
            hands.LAST["at"] = 0.0
            hands.warm_up()
            self.please.emit(lambda: self.loaded(turn))
        threading.Thread(target=go, daemon=True).start()

    def loaded(self, turn):
        if turn is not self.loading:    # he changed his mind while it was loading
            return
        self.loading = ""
        line = brains.switched(brains.now()) if brains.DATA["pick"] == "big" else ""    # it didn't work
        if line:
            self.tell(line)
        for p in self.all_boxes:
            p.update()

    def my_models(self):
        name = self.brain_name
        *first, last = [name(b) for b in brains.shown() if b not in ("reader", "local") and brains.why_not(b) not in ("needs a key", yours.fill("isn't in $MODELAPP"))] + [name("local")]
        if not first:
            return f"I only have {last} right now."
        return f"I can use {', '.join(first)} or {last}. I'm on {name(brains.now())} now. Say \"switch to\" and the name."

    def brain_menu(self, b, at):
        m, info = self.menu(), brains.BRAINS[b]
        if b in brains.HOME:
            m.addAction("Use this one", lambda: self.pick_brain(b))
        else:
            have = brains.has_key(b)
            if have and b != "reader":
                m.addAction("Use this one", lambda: self.pick_brain(b))
            m.addAction("Change the key" if have else "Paste a key", lambda: self.ask_key(b))
            m.addAction(f"Get a key from {info['maker']}", lambda: actions.webbrowser.open(info["keys"]))
            m.addAction("Change the daily limit", lambda: self.ask_limit(b))
            if b == "haiku":
                m.addAction(f"Thinking: {brains.THINK[brains.DATA['think']][0]}", lambda: self.think_menu(at))
            if have:
                m.addSeparator()
                m.addAction("Remove the Google key, for all Gemini models" if b in brains.GOOGLE else "Remove the key", lambda: self.drop_key(b))
        m.addSeparator()
        if b not in (brains.DATA["pick"], *brains.DATA["hidden"]):
            m.addAction("Hide it here", lambda: self.hide_model(b))
        m.addAction("Change what this panel shows", self.customize_models)
        m.exec(self.mapToGlobal(at))

    def hide_model(self, b):
        with brains.LOCK:
            brains.DATA["hidden"] = brains.DATA["hidden"] + [b]
            brains.save()
        self.tell(f"I hid {self.brain_name(b)}. To bring it back, press Edit in the Models panel.")
        self.models_changed()

    def models_changed(self):
        for p in self.all_boxes:
            p.update()

    def customize_models(self):
        """Opens the window where he chooses what the Models panel shows."""
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        if not self.model_window:
            self.model_window = modelpanel.Editor(self, font)
            self.model_window.finished.connect(lambda _: setattr(self, "model_window", None))
            self.model_window.setModal(True)
            self.model_window.show()
        self.model_window.raise_()
        self.model_window.activateWindow()

    def think_menu(self, at):
        m = self.menu()
        for k, (label, what) in brains.THINK.items():
            pick = m.addAction(f"{label}: {what}", lambda k=k: self.set_thinking(k))
            pick.setCheckable(True)
            pick.setChecked(k == brains.DATA["think"])
        m.exec(self.mapToGlobal(at))

    def set_thinking(self, k, aloud=False):
        brains.set_thinking(k)
        for p in self.all_boxes:
            p.update()
        if aloud:
            line = {"off": "Haiku's thinking is off now.", "auto": "Haiku's thinking is on auto now.", "on": "Haiku's thinking is on now."}[k]
            self.answer_now(line + ("" if brains.now() == "haiku" else f" I'm on {brains.BRAINS[brains.now()]['short']} right now, so it counts once Haiku is back."))

    def ask_key(self, b):
        info = brains.BRAINS[b]
        if b == "reader":    # Cloudflare gives two things
            title = f"Key for {info['name']}, which only reads files"
            account, ok = QInputDialog.getText(self, title, "When you ask what a file says, its text goes to Cloudflare. They say they don't keep it and don't train on it.\nFiles with passwords or keys in the name are never sent.\n\n1 of 2: paste your Account ID. It's on Cloudflare's Workers AI page, under Use REST API.")
            if not ok or not account.strip():
                return
            value, ok = QInputDialog.getText(self, title, "2 of 2: paste the API token from the same page. It stays on this PC, locked to your Windows account.", QLineEdit.Password)
            if not ok or not value.strip():
                return
            value = brains.cloudflare_key(account, value)
            if not value:
                return self.tell("That doesn't look right. The Account ID has 32 letters and numbers, and the token is a different, longer one.")
        else:
            value, ok = QInputDialog.getText(self, f"Key for {info['name']}", f"Paste your {info['maker']} key here. It stays on this PC, locked to your Windows account.", QLineEdit.Password)
            if not ok or not value.strip():
                return
        try:
            brains.set_key(b, value)
        except (OSError, ValueError):
            return self.tell("Windows couldn't lock the key, so I didn't save it.")
        self.tell(f"Checking the {info['short']} key.")

        def check():
            wrong = brains.check_key(b)
            self.please.emit(lambda: self.tell(f"The {info['short']} key is saved, but {wrong}." if wrong else f"The {info['short']} key works."))
        threading.Thread(target=check, daemon=True).start()

    # ---- chess with friends on Lichess
    def friends_say(self, line):
        """From the threads that play there. He only says it out loud when he isn't in the middle of something."""
        def go():
            self.tell(line)
            self.note(line)
            if not self.task:
                self.speak(line)
        self.please.emit(go)

    def friends_brain(self):
        import chessplay
        return chessplay.Brain()

    def chess_friends(self, what):
        """on, off, link, key, how, trash or nice."""
        if what in ("trash", "nice"):
            chessfriends.keep(nice=what == "nice")
            return self.answer_now("Okay, I'll trash talk everybody I play chess against." if what == "trash" else "Fine, no more trash talk in chess. I'll beat them quietly.")
        if what == "off":
            on, self.friends = self.friends, None
            chessfriends.keep(on=False)
            if on:
                on.stop()
            return self.answer_now("Okay, your friends can't challenge me on Lichess anymore." if on else "Chess with friends is off already.")
        if what == "how":
            return self.answer_now(self.friends.status() if self.friends else "I'm not on Lichess right now. Say \"turn on chess with friends\".")
        if what == "link" and self.friends and chessfriends.link():
            QGuiApplication.clipboard().setText(chessfriends.link())
            return self.answer_now("I copied the link. Paste it to your friends, and they can challenge me there.")
        if what == "on" and self.friends:    # nothing to start again, that would only interrupt his games
            QGuiApplication.clipboard().setText(chessfriends.link())
            return self.answer_now(f"I'm on already, as {chessfriends.load().get('name')}. {self.friends.status()} I copied the link again.")
        if what == "key" or not chessfriends.key():
            webbrowser.open(chessfriends.NEW_KEY)
            value, ok = QInputDialog.getText(self, "Lichess key for Bebop", "Bebop needs a Lichess account of his own, a new one that has never played a game.\n\n1. Make that account on lichess.org, or sign in to it.\n2. On the page that just opened, press Create, then copy the key.\n3. Paste it here. It stays on this PC, locked to your Windows account.", QLineEdit.Password)
            if not ok or not value.strip():
                return self.answer_now("Okay, no key. Say \"turn on chess with friends\" when you have one.")
            try:
                chessfriends.set_key(value)
            except (OSError, ValueError):
                return self.answer_now("Windows couldn't lock the key, so I didn't save it.")
        self.tell("I'm connecting to Lichess.")

        def go():
            import chessplay
            wrong = chessplay.rules()
            try:
                if wrong:
                    raise chessfriends.Wrong("I couldn't get the chess rules from the internet. Check your connection and tell me again.")
                got = chessfriends.account()
                self.please.emit(lambda: self.friends_ready(got))
            except chessfriends.Wrong as e:
                line = str(e)
                self.please.emit(lambda: self.answer_now(line))
        threading.Thread(target=go, daemon=True).start()

    def friends_ready(self, got):
        name = got["name"]
        if not got["bot"]:
            if got["games"]:
                return self.answer_now(f"The Lichess account {name} has played games already, so it can't become a bot. Make a new account for me and say \"add lichess key\".")
            if QMessageBox.question(self, "Make this a bot account?", f"Turn the Lichess account {name} into Bebop's bot account?\n\nThis can't be undone. Nobody can play on it by hand after that, only Bebop.") != QMessageBox.Yes:
                return self.answer_now("Okay, I left the account as it is.")

        def go():
            try:
                if not got["bot"]:
                    chessfriends.make_bot()
                self.please.emit(lambda: self.friends_on(name))
            except chessfriends.Wrong as e:
                line = str(e)
                self.please.emit(lambda: self.answer_now(line))
        threading.Thread(target=go, daemon=True).start()

    def friends_on(self, name, quiet=False):
        chessfriends.keep(name=name, on=True)
        if quiet:
            self.tell(f"I'm on Lichess as {name}, your friends can play me.")
        if self.friends:
            self.friends.stop()
        self.friends = chessfriends.Friends(self.friends_say, self.friends_brain)
        if not quiet:
            QGuiApplication.clipboard().setText(chessfriends.link())
            self.answer_now(f"I'm on Lichess as {name}. I copied a link: send it to your friends, and they can challenge me.")

    def drop_key(self, b):
        brains.set_key(b, "")
        self.tell(f"I removed the {'Google' if b in brains.GOOGLE else brains.short(b)} key from this PC.")

    def ask_limit(self, b):
        n, ok = QInputDialog.getInt(self, "Daily limit", f"How many requests may {brains.BRAINS[b]['name']} get in a day?", brains.limit(b), 0, 100000)
        if ok:
            brains.set_limit(b, n)

    def start_brain(self):
        if actions.open_bionic():
            self.opened, self.brain = time.time(), "starting"
            self.tell(yours.fill("I'm opening $MODELAPP to get my local brain running."))
            self.note(yours.fill("Opened $MODELAPP"))
        else:
            self.brain = "closed"
            self.tell(yours.fill("I couldn't open $MODELAPP. Open it yourself and I'll connect."))

    # ---- talking and doing
    def set_state(self, s, rest=0):
        self.state = s
        self.rest.start(rest) if rest else self.rest.stop()
        self.update()

    def on_processor(self, model):
        """Says it once when the local model runs on the processor: then everything he does is slow, and only a setting in the model program helps."""
        def go():
            self.slow_told = True
            self.write_check([f"slow model: {model} runs on the processor"])
            self.tell(yours.fill(f"My model {model} runs on your processor instead of your graphics card, so I'm slow. In $MODELAPP, open its default settings, set GPU offload to the maximum and load it again."))
        if model:
            self.please.emit(go)

    def keep_chat(self, line, who):
        """last chats.txt: the last 300 lines of the conversation, only on this PC. The user chose this on 27 December 2026, so his chats can be checked when something went wrong."""
        file = HERE / "last chats.txt"
        try:
            if self.chats is None:
                self.chats = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
            self.chats = (self.chats + [f"{datetime.now():%m-%d %H:%M:%S} {who}: {' '.join(str(line).split())[:600]}"])[-300:]
            file.write_text("\n".join(self.chats), encoding="utf-8")
        except (OSError, UnicodeError):
            pass

    def tell(self, line, who="Bebop", kept=None, keep=True):
        if keep:
            self.keep_chat(kept or line, who)    # kept: without the words from his files
        if who == "Bebop":
            self.asked = time.time() if line.rstrip().endswith("?") else 0.0
        self.log.append((who, line))
        del self.log[:-200]
        for p in self.all_boxes:
            if isinstance(p, Chat):
                p.line(who, line)

    def note(self, what):
        self.done.append((datetime.now().strftime("%H:%M"), what))
        del self.done[:-50]

    def send(self):
        line = self.entry.text().strip()
        if line:
            self.entry.clear()
            self.typed = True    # so during a game he can be sure that it's for him
            try:
                self.say(line)
            finally:
                self.typed = False

    def say(self, line, quiet=False, routine=False):
        if not routine:    # something new from the user ends a routine that still runs
            self.queue = []
        if not quiet:
            self.tell(line, "You")
        if actions.hush(line):    # only his voice: a game or a task goes on
            self.ears.tell(do="hush")
            self.hushed = time.time()
            return self.bar.finish("Okay") if not self.task else None
        if actions.just_stop(line) and not self.task and time.time() - self.pause_at < 60:    # "Pause" and then "can you stop" is about what plays
            line = "pause"
        if actions.just_stop(line):
            return self.stop()
        if self.task and not quiet and line == self.said_last[0] and time.time() - self.said_last[1] < 15 and not actions.just_stop(line) and not self.playing and not self.task.waiting and not self.bar.question:
            return self.note("Still on it")    # "any new mail" three times in a row started it three times
        self.said_last = line, time.time()
        if self.meant_him(line):
            return
        moved = self.him_at
        if self.about_floats(line):    # also while he plays or works
            return
        self.him_at = 0.0 if self.him_at == moved else self.him_at    # something else came in between
        line = self.where_else(line)
        if self.tour and not quiet:    # something new: he stops reading from the card
            self.tour[1].point(None)
            self.tour = None
            self.ears.tell(do="hush")
        self.ball_steps_back()
        self.float_it = None, 0.0    # something else came in between
        if self.voice:
            self.ears.tell(do="ready")    # an answer is coming, so his voice gets its connection now
        friends = chessfriends.wants(line)
        if friends:    # it runs beside everything else
            return self.chess_friends(friends)
        if self.friends and self.friends.games and not self.playing and chessfriends.asks(line):
            return self.chess_friends("how")
        if self.playing:
            return self.while_playing(line)
        dive = skydive.wants(line)
        if dive:
            return self.set_dive(dive == "on")
        if skydive.ASKS.fullmatch(actions.plain(line).strip(" ?")):
            return self.answer_now(f"Skydive mode is {'on' if self.dive else 'off'}.")
        sales = deals.wants(line)
        if sales is not None:    # Steam's store can be asked directly, so nobody has to click around for it, also not in Skydive mode
            self.stop(quiet=True)
            return self.begin(line, lambda task: task.direct("steam sales", lambda: task.steam_sales(sales)))
        if self.task and self.task.diving and not self.beside_work(line) and not playany.chess(line) and self.while_diving(line):
            return
        if not routine and self.about_shortcuts(line):    # a step of a shortcut can't start another one, so it never goes in circles
            return
        if self.ability(line):
            return
        if self.about_himself(line):
            return
        self.skin_at = 0.0
        at = webfind.link(line)
        if at:
            self.stop(quiet=True)
            return self.begin(line, lambda task: self.read_page(task, at, line))
        slang = webfind.urban(line, self.told_of[0]["title"] if self.told_of[0] and time.time() - self.told_of[1] < 600 else "")
        if slang and not people.mentioned(slang):
            self.stop(quiet=True)
            return self.begin(line, lambda task: self.find_slang(task, slang))
        if webfind.deep(line) == "":    # the model would only say that it searched
            return self.answer_now("What should I search for?")
        topic = tellme.wants(line)
        mine = askfiles.sure(askfiles.parse(line, bool(self.current_file())), self.every[0] if self.every else ()) or re.search(r"\w\.[a-z][a-z0-9]{1,4}\b", line.lower())    # what he asks about his files never goes online
        if topic and not (mine and (tellme.WHAT.fullmatch(actions.plain(line).strip(" ?!.")) or "." in topic)):
            self.stop(quiet=True)
            return self.begin(line, lambda task: self.find_topic(task, topic))
        how = webfind.asks(line)
        if how and not mine and not people.mentioned(line):
            self.stop(quiet=True)
            return self.begin(line, lambda task: self.find_way(task, how))
        tycoon = devtycoon.wants(line)
        if tycoon == "on":
            return self.start_playing(devtycoon)
        play = tycoon or btd6.wants(line)
        if play == "on":
            return self.start_playing(btd6)
        other_game = play or playany.wants(line) or self.open_already(line)
        if other_game == "on":
            return self.start_playing(playany)
        play = play or (other_game if self.game is playany else "")
        if self.on_break and btd6.GO_ON.fullmatch(actions.plain(line)):
            return self.start_playing()
        if play or self.on_break and re.fullmatch(r"(?:quit|end|leave|stop) (?:the|this) game", actions.plain(line)):
            return self.end_playing() if self.on_break else self.answer_now("I'm not playing right now.")
        if actions.new_chat(line):
            return self.new_chat()
        if actions.not_english(line) and not actions.parse(line):    # an English order can have a Hebrew name in it
            return self.answer_now("I only understand English.")
        mode = brains.asked_thinking(actions.plain(line))
        if mode:
            return self.set_thinking(mode, aloud=True)
        other = brains.asked(actions.plain(line))
        if other:
            self.stop(quiet=True)
            return self.answer_now(f"I don't have that one. {self.my_models()}") if other == "?" else self.pick_brain(other, aloud=True)
        if modelpanel.wants(actions.plain(line)):
            self.customize_models()
            return self.answer_now("Choose what the Models panel shows, then press Save.")
        if brains.asks_which(actions.plain(line)):
            return self.answer_now(self.my_models())
        if self.task and self.task.waiting and ink.onward(line):    # "done" counts like the click he waits for
            return self.task.go_on.set()
        paint = ink.paints(line)
        if paint:
            self.stop(quiet=True)
            return self.begin(line, lambda task: task.direct("paint", lambda: task.draw_in_paint(paint)))
        new, other = ink.shapes(line), ink.change(line)
        if new or (other and self.ink.meant(other)):    # before windows, since "move it to the middle" can mean the square he just drew
            self.stop(quiet=True)
            return self.begin(line, lambda task: task.direct("draw", lambda: task.draw_shapes(new) if new else task.change_drawing(other)))
        if ink.clears(line):
            self.stop(quiet=True)
            return self.answer_now("Cleared." if self.ink.clear() else "There's nothing drawn right now.")
        if self.task and actions.small_talk(line):    # it must not throw away what he's doing
            return self.answer_now("I need a click for that: Allow or No in the small bar." if self.bar.question
                                   else "One moment, I'm still on it. Say stop if you want me to quit.")
        if self.task:
            self.tell("I left the last thing, so I can do this one.")
        self.stop(quiet=True)
        if actions.hello(line):
            self.answer_now(actions.hello(line))
            return self.set_state("speaking", 1500)
        if actions.copy_chat(line):
            QGuiApplication.clipboard().setText("\n".join(f"{who}  {said}" for who, said in self.log[:None if quiet else -1]))
            self.note("Copied the conversation")
            return self.answer_now("I copied our conversation. Paste it with Ctrl+V.")
        at = music.address(line)
        if at and re.search(r"\bplaylist\b", line.replace(at, ""), re.I):    # "my playlist is https://music.apple.com/..."
            name = re.sub(r"[\"“”]", "", (re.search(r"(?:called|named) (.+?)(?: (?:is|at)\b|$)", line.replace(at, "").strip(), re.I) or ["", ""])[1]).strip(" .:")
            self.playlist = name or self.playlist or "My playlist"
            self.playlist_at[self.playlist] = at
            self.save()
            return self.answer_now(f"Got it. That's where {self.playlist} is, so \"play my playlist\" goes straight there.")
        fav = actions.new_favorite(line)
        if fav:
            self.playlist = fav
            self.save()
            return self.answer_now(f"Got it, your favorite playlist is {fav}.")
        if actions.asks_favorite(line):
            return self.answer_now(f"Yes, it's {self.playlist}. Say \"play my playlist\" and I put it on." if self.playlist else "Not yet. Tell me: my playlist is, and then its name.")
        view = actions.parse(line)
        if view and view[0] == "look":    # before the questions, since "show my files" could also be one
            said, did = self.do(*view)
            if did:
                self.note(did)
            return self.answer_now(said)
        work = self.file_question(line)
        if work:
            return self.begin(line, work)
        if ink.wants(line):
            spot = ink.target(line)
            mine = self.ink.named(spot[1]) if spot else None
            if mine:
                return self.answer_now(self.ink.ring(spot[0], mine))
            return self.begin(line, (lambda task: task.direct("point", lambda: task.point_named(*spot))) if spot else None)
        cmd = actions.parse(line)
        said_before = [m["content"] for m in self.recent() if m["role"] == "user"]
        if (not cmd or cmd[0] == "music" and cmd[1][0] in ("whatever", "anything")) and (actions.pick_video(line, said_before) or time.time() - self.picked_at < 600 and actions.ANOTHER.fullmatch(actions.plain(line))):
            self.picked_at = time.time()
            return self.begin(line, lambda task: task.direct("pick a video", task.pick_video))
        if cmd and cmd[0] not in ("timer", "todo", "temps", "time_left", "sound", "key"):
            self.ink.let_go()
        if cmd and cmd[0] == "bye":
            return self.begin(line, lambda task: task.direct("close himself", task.close_me))
        if cmd and cmd[0] == "camera":
            return self.begin(line, lambda task: task.direct("camera", lambda: task.camera(cmd[1])))
        if cmd and cmd[0] == "sound" and quiet:    # the Mute button only switches
            cmd = "key", ("mute", 1)
        if cmd and cmd[0] == "go":
            return self.begin(line, lambda task: task.go(cmd[1]))
        if cmd == ("key", ("play", 1)) and not quiet:
            self.pause_at = time.time() if re.search(r"\b(?:pause|stop)\b", line, re.I) else 0.0
            return self.begin(line, lambda task: task.direct("play or pause", lambda: task.play_pause("pause" if re.search(r"\b(?:pause|stop)\b", line, re.I) else "play")))
        if cmd in (("key", ("next", 1)), ("key", ("previous", 1))) and not quiet:
            return self.begin(line, lambda task: task.direct(cmd[1][0], lambda: task.skip_to(cmd[1][0], bool(re.search(r"\bskip\b", line, re.I)))))
        if cmd and cmd[0] == "player":
            return self.begin(line, lambda task: task.one("video", **cmd[1]))
        if cmd and cmd[0] == "place":
            return self.begin(line, lambda task: task.direct("place", lambda: task.place(cmd[1])))
        if cmd and cmd[0] == "screens":
            return self.begin(line, lambda task: task.direct("screens", lambda: task.screens(cmd[1])))
        if cmd and cmd[0] == "window":
            return self.begin(line, lambda task: task.one("window", action=cmd[1][0], name=cmd[1][1]))
        if cmd and cmd[0] == "scroll":
            return self.begin(line, lambda task: task.direct("scroll", lambda: task.scroll_now(*cmd[1])))
        if cmd and cmd[0] == "desktop":
            return self.begin(line, lambda task: task.direct("desktop", task.show_desktop))
        if cmd and cmd[0] == "browser":
            if cmd[1][0] == "fullscreen":
                self.full_at = time.time()
            return self.begin(line, lambda task: task.one("browser", action=cmd[1][0], site=cmd[1][1]))
        if cmd and cmd[0] == "site":
            return self.begin(line, lambda task: task.one("open_site", address=cmd[1]))
        if cmd and cmd[0] == "open" and actions.site_of(cmd[1]):
            return self.begin(line, lambda task: task.direct("open", lambda: task.open_tab(actions.site_of(cmd[1]))))
        if cmd and (cmd[0] == "game" or (cmd[0] == "open" and games.exact(cmd[1]))):
            wanted = cmd[1] if cmd[0] == "game" else (cmd[1], "")
            return self.begin(line, lambda task: task.direct("game", lambda: task.do_launch_game(*wanted)))
        if cmd and cmd[0] == "steam":
            return self.begin(line, lambda task: task.one("search_steam", name=cmd[1]))
        if cmd and cmd[0] == "click":
            return self.begin(line, lambda task: task.one("click_on", name=cmd[1]))
        if cmd and cmd[0] == "thing":
            return self.begin(line, lambda task: task.direct("open", lambda: task.open_thing(*cmd[1])))
        if cmd and cmd[0] == "search":
            return self.begin(line, lambda task: task.direct("search", lambda: task.search(cmd[1])))
        if cmd and cmd[0] == "music":
            return self.begin(line, lambda task: task.one("play_music", name=cmd[1][0], kind=cmd[1][1]))
        if cmd and cmd[0] == "video":
            return self.begin(line, lambda task: task.video(*cmd[1]))
        if cmd and cmd[0] == "tool":
            return self.begin(line, lambda task: task.one(cmd[1][0], **cmd[1][1]))
        if cmd and cmd[0] == "close":
            return self.begin(line, lambda task: task.one("close_app", name=cmd[1]))
        if cmd:
            answer, did = self.do(*cmd)
            self.keep(cmd[0], [("command", did if did and cmd[0] in ("open", "key", "lock", "temps", "screenshot") else "done" if did else "didn't work")])
            if did:
                self.note(did)
            if did or cmd[0] != "open":    # an app he can't find by name goes to the model instead
                if not quiet or not did:
                    self.tell(answer)
                if not quiet:    # the music buttons stay silent
                    self.speak(answer) if self.voice else self.chime("done" if did else "failed")
                return self.set_state("working" if did else "speaking", 1500)
            return self.begin(line, lambda task: task.direct("open", lambda: task.open_thing(cmd[1], line=line)))
        if skydive.steam(line):
            return self.begin(line, lambda task: task.one("search_steam", name=skydive.steam(line)))
        if self.dive and self.last_diver and not self.on_break and time.time() - self.last_dive[1] < 300 and skydive.WRONG.fullmatch(actions.plain(line)):
            return self.begin_dive(self.last_dive[0], self.last_diver)    # "It's not": he goes on from there
        if self.dive and not self.on_break and time.time() - self.last_dive[1] < 600 and skydive.AGAIN.fullmatch(actions.plain(line)):
            return self.begin_dive(self.last_dive[0])
        if self.dive and self.gave_up[0] and time.time() - self.gave_up[1] < 300 and skydive.INSIST.fullmatch(actions.plain(line)):
            return self.begin_dive(self.gave_up[0])
        if self.dive and skydive.fits(line):
            return self.begin_dive(line)
        self.begin(line)

    QUIET = 120    # seconds after "shut up" in which he only answers questions and requests
    REMEMBER, MOST = 600, 8    # he keeps the last 8 messages, and nothing older than 10 minutes

    # ---- playing BTD6, Game Dev Tycoon or any other game by himself
    game_name = property(lambda s: getattr(s.game, "NAME", "BTD6"))
    playing = property(lambda s: s.task.playing if s.task else None)

    @property
    def shown(self):
        """The word and the color for what he does now. A game is one long task, so it has a word of its own."""
        if self.playing and self.state in ("idle", "thinking", "working"):
            return f"Playing {self.game_name}", STATES["working"][1]
        return STATES[self.state]

    def newest_btd6(self):
        """Loads btd6.py and btd6_facts.py again if they changed since the start. The user once played a whole game with the old version."""
        now = [f.stat().st_mtime for f in (HERE / "btd6_facts.py", HERE / "btd6_maps.py", HERE / "btd6.py") if f.exists()]
        if now == self.btd6_was:
            return
        try:
            if self.btd6_was is not None:
                importlib.reload(btd6.facts)
                importlib.reload(btd6.maps)
                importlib.reload(btd6)
            self.btd6_was = now
        except Exception as e:    # half a file, for example: then the old version plays
            self.write_check([f"new btd6.py: not loaded, {type(e).__name__}: {e}"])

    def newest_tycoon(self):
        """The same for Game Dev Tycoon."""
        now = [f.stat().st_mtime for f in (HERE / "devtycoon_facts.py", HERE / "devtycoon.py") if f.exists()]
        if now == self.tycoon_was:
            return
        try:
            if self.tycoon_was is not None:
                importlib.reload(devtycoon.facts)
                importlib.reload(devtycoon)
            self.tycoon_was = now
        except Exception as e:
            self.write_check([f"new devtycoon.py: not loaded, {type(e).__name__}: {e}"])

    def newest_any(self):
        """The same for the player of all other games."""
        now = [f.stat().st_mtime for f in (HERE / "gamelinks.py", HERE / "playany.py") if f.exists()]
        if now == self.any_was:
            return
        try:
            if self.any_was is not None:
                importlib.reload(playany.gamelinks)
                importlib.reload(playany)
            self.any_was = now
        except Exception as e:
            self.write_check([f"new playany.py: not loaded, {type(e).__name__}: {e}"])

    def start_playing(self, game=None):
        """He plays until the game is won, until he lost three times, or until the user takes over. After a pause he goes on where he was."""
        if self.playing:
            return
        if self.brain != "ready":
            return self.answer_now(yours.fill("I need my local model for that. Open $MODELAPP with Qwen loaded and turn its server on."))
        actions.stay("")    # games keep the model he chose
        self.newest_btd6()
        self.newest_tycoon()
        self.newest_any()
        again, self.on_break = self.on_break and game in (None, self.game), False
        self.game = game or self.game
        if self.game is playany:
            playany.begin()
        self.stop(quiet=True)
        self.answer_now("Okay, I'm going on." if again else "Okay, I'll play. Move your mouse or press Alt+B and I pause." if self.game is not devtycoon else "Okay, I'll play. You can keep using your mouse. Alt+B pauses me.")
        ready = threading.Event()
        self.begin(f"Play {self.game_name} by yourself.", lambda task: ready.wait() and self.game.Player(task).play())
        self.task.playing = btd6.Soon()    # until the player itself is there
        self.set_state("working")    # begin() said "thinking", and a game that is open already may never report a step
        ready.set()

    def open_already(self, line):
        """"on" if he says "play Plague Inc" while it's open: then he wants Bebop to play it. Only for games that Bebop has a guide for."""
        cmd = actions.parse(line)
        if not cmd or cmd[0] not in ("music", "game") or not re.match(r"play\b", actions.plain(line)) or re.search(r"\b(?:song|music|playlist|album)\b", line, re.I):
            return ""
        name = games.asked(cmd[1][0])[0]
        game = games.exact(name) or games.called(name)
        if not game or not (playany.gamelinks.named(game.name) or playany.read_guide(game.name)):
            return ""
        if not games.open_window(game, playany.windows_now()):
            return ""
        playany.ASKED.clear()
        playany.ASKED.update(name=game.name)
        return "on"

    def flip_playing(self):
        """The switch: play, pause, go on."""
        self.stop() if self.playing else self.start_playing()

    def end_playing(self):
        """Ends it for good, so BTD6 isn't waiting for him anymore. The game itself stays as it is."""
        self.on_break = False
        self.answer_now(f"Okay, I'm done with {self.game_name}.")
        self.update()

    def while_playing(self, line):
        """What the user says during a game. Only stop ends it: he may be talking to friends, or giving advice."""
        t, cmd = actions.plain(line), actions.parse(line)
        if self.game.wants(line) == "off" or btd6.STOP.fullmatch(t):    # it pauses first, and a second one ends it
            return self.stop()
        if self.game.wants(line) == "on" or self.game is not playany and playany.wants(line) == "on":
            if playany.ASKED:
                playany.ASKED.clear()
                return self.tell(f"I'm still playing {self.game_name}. Say stop playing first.")
            return self.tell("Okay, that's my next game." if self.game is btd6 and btd6.ASKED else "I'm already playing.")
        if self.game.ASKS.search(t):
            return self.answer_now(self.playing.status())
        if self.game.ADVICE.search(t):
            self.playing.hint(line)
            return self.answer_now("Okay, I'll think about that.")
        if cmd and cmd[0] in ("timer", "no_timer", "time_left", "todo", "sound", "temps", "key"):    # these don't need the screen
            said, did = self.do(*cmd)
            if did:
                self.note(did)
            return self.answer_now(said)
        if self.typed or cmd or tellme.wants(line) or skydive.WORK.match(t) or sight.question(line) and len(t.split()) > 4:    # not for every word he says to somebody else
            self.tell(f"I'm in the middle of {self.game_name}. Say stop, and then ask me again.")

    # ---- Skydive mode
    def toggle_dive(self):
        self.set_dive(not self.dive)

    def set_dive(self, on):
        """Live work on the PC, on or off. Switching it off also ends what he does live right now."""
        if not on and self.task and self.task.diving:
            self.stop(quiet=True)
        same, self.dive = self.dive == on, on
        if on:
            self.warm_dive()
        elif not same:    # back to the everyday model now, so the bigger one leaves the memory and the next request doesn't have to wait
            actions.stay("")
            if skydive.BIG["name"] and self.brain == "ready" and brains.now() in brains.HOME:
                hands.LAST["at"] = 0.0
                threading.Thread(target=hands.warm_up, daemon=True).start()
        self.save()
        self.update()
        self.answer_now(f"Skydive mode is {'already ' if same else ''}{'on' if on else 'off'}." + (" Tell me what to do on the PC, and keep talking while I work. Move your mouse and I wait. Press Esc twice and I stop." if on and not same else ""))

    def warm_dive(self):
        """A bigger model for this mode, if the model program has one. Nothing happens without it."""
        def go():
            name = skydive.warm()
            if name:
                self.please.emit(lambda: self.write_check([f"skydive uses {name}"]))
        if self.brain == "ready" and brains.now() in brains.HOME:
            threading.Thread(target=go, daemon=True).start()

    def go_on_live(self, line, task, answer):
        """The normal way couldn't do it. In Skydive mode he then works it out himself on the screen."""
        if not self.dive or task.diving or task.playing or not skydive.takes_over(line, answer, task):
            return answer
        task.trail.append(("skydive", "takes over, the normal way gave up"))
        self.last_dive = line, time.time()
        task.diving = self.last_diver = skydive.Diver(task)
        return task.diving.run(line)

    def begin_dive(self, line, wrong=None):
        """wrong: the try before this one, if the user says that it didn't get there."""
        self.last_dive = line, time.time()
        ready = threading.Event()

        def work(task):
            ready.wait()
            return task.diving.run(line)
        self.begin(line, work)
        self.task.diving = self.last_diver = skydive.Diver(self.task)
        if wrong:
            self.last_diver.go_on_from(wrong)
        ready.set()

    def while_diving(self, line):
        """What the user says while Bebop works live changes that work. Returns False for what has nothing to do with it."""
        t, cmd = actions.plain(line), actions.parse(line)
        if skydive.QUIT.fullmatch(t):
            self.stop()
        elif sight.question(line) and not cmd and not actions.hello(line) and not re.match(r"(?:what|how) about\b|why (?:not|don't)\b", t):
            self.answer_now(self.task.diving.status())
        elif actions.small_talk(line):
            self.answer_now("I need a click for that: Allow or No in the small bar." if self.bar.question else "I'm on it. Say stop if you want me to quit.")
        elif actions.new_chat(line) or actions.not_english(line):
            return False
        elif cmd and cmd[0] in ("timer", "no_timer", "time_left", "todo", "sound", "temps", "key"):    # these don't need the screen
            said, did = self.do(*cmd)
            if did:
                self.note(did)
            self.answer_now(said)
        else:
            self.task.diving.steer(line)
            self.bar.answer(False)    # an open question was about the old plan
            if self.history and self.history[-1]["role"] == "user":
                self.history[-1]["content"] += "\n" + line
            self.bar.step("Okay, changing course")
        return True

    def recent(self):
        """What he still remembers of the conversation. It always starts with something the user said."""
        keep = [m for m in self.history if time.time() - m["at"] < self.REMEMBER][-self.MOST:]
        while keep and keep[0]["role"] != "user":
            keep.pop(0)
        return keep

    def answer_now(self, line):
        self.tell(line)
        self.speak(line)

    def new_chat(self):
        """Forgets the conversation and empties the Conversation panel. To-dos, notes, timers and settings stay."""
        self.stop(quiet=True)
        self.history, self.log, self.waiting, self.about = [], [], None, None
        for p in self.all_boxes:
            if isinstance(p, Chat):
                p.view.clear()
        line = "Fresh start. I forgot our chat."
        self.tell(line)
        self.speak(line)
        self.note("Started a new chat")
        self.set_state("speaking", 1500)

    def begin(self, line, work=None):
        """Starts a task on its own thread: the model decides what to do, or work does one known thing."""
        self.history.append({"role": "user", "content": line, "at": time.time()})
        self.history = self.recent()
        self.set_state("thinking")
        helper = Helper(self, self.job)
        helper.task = self.task = hands.Task(helper)
        self.task.card = ""
        if not work and ink.wants(line) == "card":
            self.ink.wait_card()
        self.task.said, self.task.heard = line, [m["content"] for m in self.history[:-1]]
        threading.Thread(target=self.think, args=(self.job, self.task, [{"role": m["role"], "content": m["content"]} for m in self.history], work), daemon=True).start()

    def ready_online(self):
        """Loads what the online model needs, so the first question doesn't wait 20 seconds for it."""
        def go():
            line = brains.get_ready()
            if line:
                self.please.emit(lambda: self.write_check([line]))
        threading.Thread(target=go, daemon=True).start()

    def get_ready(self, _=None):
        """The user started typing or talking, so the model gets ready now and not after he's done."""
        if self.brain == "ready" and brains.now() in brains.HOME and not self.task and time.time() - hands.LAST["at"] > 45:
            threading.Thread(target=hands.warm_up, daemon=True).start()

    def speed(self, line):
        """The last few timings, in check.txt. Only times, never what was said."""
        self.checks = [c for c in self.checks if not c.startswith("speed")] + [c for c in self.checks if c.startswith("speed")][-19:]
        self.write_check(["speed " + line])

    def trail(self, task):
        """What a task did, for last tasks.txt, and how many requests it took from which model."""
        asked = ", ".join(f"{b} {task.asked.count(b)}" for b in dict.fromkeys(task.asked))
        rows = task.trail + ([("requests", f"{asked}, {sum(t for _, t in task.times):.1f} s")] if asked else [])
        if rows:
            self.keep("", rows)

    TRAILS = re.compile(r"\n(?=\d\d-\d\d \d\d:\d\d:\d\d)")

    def keep(self, about, rows):
        """last tasks.txt: which tools he used and what they answered, so a failure can be explained. Typed text isn't in it.
        It has the last 150 tasks, also from before he was restarted."""
        file = HERE / "last tasks.txt"
        try:
            if self.trails is None:
                old = file.read_text(encoding="utf-8") if file.exists() else ""
                self.trails = [t for t in self.TRAILS.split(old) if re.match(r"\d\d-\d\d ", t)]
            hide = lambda n, s: n == "list_windows" or (n == "discord_message" and not s.startswith(yours.fill("Not done: $OWNER didn't ask")))
            self.trails = (self.trails + [f"{datetime.now():%m-%d %H:%M:%S} {about}".rstrip() + "".join(
                f"\n  {n}: " + ("(not shown)" if hide(n, s) else " ".join(s.split())[:200]) for n, s in rows)])[-150:]
            file.write_text("\n".join(self.trails), encoding="utf-8")
        except (OSError, UnicodeError):
            pass

    def think(self, job, task, history, work=None):
        try:
            try:
                answer = work(task) if work else task.run(history)
            except hands.AskModel:
                answer, work = task.run(history), None
            if not work and history:
                answer = self.go_on_live(str(history[-1]["content"]), task, answer)
            self.answered.emit(job, answer, True)
            took, model = time.time() - task.born, sum(t for _, t in task.times)
            self.please.emit(lambda: self.speed(f"whole request: {took:.1f} s until the answer, {model:.1f} of it the model"))
            if not task.times:
                return
            self.please.emit(lambda: self.speed(f"request sent after {task.times[0][0] * 1000:.0f} ms, model took "
                                                + ", ".join(f"{t:.1f}" for _, t in task.times) + " s"))
        except hands.Stopped:
            self.answered.emit(job, "Okay, I stopped.", False)
        except hands.NoVision:
            self.answered.emit(job, yours.fill("I need to see the screen for that, and the model in $MODELAPP can't look at pictures. Load a Qwen with vision, like Qwen3.5-9B, and ask me again."), False)
        except (OSError, KeyError, IndexError, ValueError, TypeError) as e:
            if isinstance(e, PermissionError) and e.errno is None:    # he said no, or a safety rule did. Windows' own errors have a number. This once blamed the local model
                return self.answered.emit(job, hands.Task.plain_words("", f"Not done: {e}"), False)
            online = [f"{brains.short(b)} {brains.why_not(b)}. " for b in brains.order() if b not in brains.HOME and brains.has_key(b) and brains.why_not(b)]
            self.answered.emit(job, "".join(online) + yours.fill("My local brain isn't answering. Check that $MODELAPP is open with Qwen loaded and its server on. Simple commands still work without it."), False)
        except Exception as e:
            self.answered.emit(job, f"Something broke while I was doing that ({type(e).__name__}: {e}), so I stopped.", False)
        finally:
            self.please.emit(lambda: self.trail(task))    # also when it was stopped: that is when it matters

    def on_answer(self, job, line, ok):
        if job != self.job:
            return    # stopped, or a newer question came in
        task, self.task = self.task, None
        if task and task.playing:
            self.on_break = bool(task.playing.halted)
        spoken, kept = (task.spoken, task.kept) if ok and task else (None, None)    # words from his files stay out of the online voice and the online models
        line = line or "Hm, I came up empty. Try asking me again."
        asked = str(self.history[-1]["content"]) if self.history and self.history[-1]["role"] == "user" else ""
        if asked and not skydive.INSIST.fullmatch(actions.plain(asked)):
            self.gave_up = (asked, time.time()) if ok and task and skydive.takes_over(asked, line, task) else ("", 0.0)
        if ok:
            self.history.append({"role": "assistant", "content": kept or line, "at": time.time()})
        else:
            self.history = self.history[:-1]
        self.tell(line, kept=kept)
        if ok and task and getattr(task, "card", ""):    # "show me the weather"
            self.show_float(task.card, line)
        topic = ok and task and getattr(task, "topic", None)
        self.ink.done_waiting()
        if not topic:
            self.end_draft()
        self.bar.finish(topic["title"] if topic else line)
        if topic:
            self.show_topic(topic, job)
            self.told_of = topic, time.time()
        elif self.voice:
            self.speak(spoken or line)
        elif task and not task.playing:    # without his voice, a small sound tells how it went
            how = honest.went(task.trail, line, task.BAD) if ok and task.trail else "" if ok else "failed"
            if how:
                self.chime(how)
        self.set_state("speaking", min(6000, 1200 + len(line) * 35))

    def stop(self, quiet=False):
        """Ends the running task before its next action, and stops his voice. A game of BTD6 gets paused first, and only a second stop ends it."""
        if self.playing and not quiet and (self.playing.halt("stop") or self.pausing):
            self.pausing = False    # the player answers in a moment
            return self.hush_for_break()
        if not quiet:
            self.queue = []
        task, self.task = self.task, None
        self.job += 1
        self.end_draft()
        self.ink.done_waiting()
        if task:
            task.stop()
            if self.history and self.history[-1]["role"] == "user":
                self.history.pop()
            if not quiet:
                self.tell("Okay, I stopped.")
                self.note("Stopped")
        self.ears.tell(do="hush")
        self.ink.marks.fade()
        self.bar.answer(False)
        if task:
            self.bar.finish("Stopped")
        self.set_state("idle")

    def write_check(self, lines):
        """check.txt says which parts work on this PC. It has no pictures and nothing you typed or said."""
        self.checks += lines
        try:
            (HERE / "check.txt").write_text("\n".join(self.checks), encoding="utf-8")
        except OSError:
            pass

    def watch_stop(self):
        def pressed():
            task = self.task
            if task and task.playing and task.playing.halt("stop"):
                self.pausing = True    # it's done already, so the window only has to say it
            elif task:
                task.stop()    # at once, even if the window is busy
            self.please.emit(self.stop)
        if not pc.watch_stop_key(pressed) and actions.WIN:
            self.write_check(["stop key: taken by another program"])
            self.please.emit(lambda: self.tell("Another program already uses Ctrl+Alt+X, so use my Stop button instead."))

    def watch_playing(self):
        """Alt+B pauses BTD6 and goes on. Only while he plays or has a break, so other programs keep their Alt+B."""
        if not pc.watch_key("B", lambda: self.playing or self.on_break, self.quick_key) and actions.WIN:
            self.write_check(["Alt+B: taken by another program"])
            self.please.emit(lambda: self.tell("Another program already uses Alt+B, so use my buttons or your voice to pause my game."))

    def quick_key(self):
        """Alt+B. It never ends a game, however often it's pressed. Runs on the key's own thread."""
        player = self.playing
        if player:
            if player.halt("stop"):    # at once, even if the window is busy
                self.please.emit(lambda: self.hush_for_break())
        elif self.on_break:
            self.please.emit(lambda: self.start_playing())

    def hush_for_break(self):
        self.ears.tell(do="hush")
        self.bar.answer(False)
        self.bar.step(f"Pausing {self.game_name}")

    # ---- his look and his small sounds
    def about_himself(self, line):
        """True if this was about one of those, and is done."""
        topic, at = self.told_of
        after = lambda m: m["role"] == "user" and m.get("at", 0) > at and not actions.small_talk(str(m["content"])) and not webfind.FILLER.fullmatch(re.sub(r"[^a-z -]", "", str(m["content"]).lower()).strip())
        shown = any(isinstance(f.box, self.Topic) for f in self.floats)
        if topic and shown and time.time() - at < 600 and webfind.just_more(line) and any(isinstance(f.box, self.Topic) and f.box.got.get("title") == topic["title"] for f in self.floats):
            self.stop(quiet=True)    # the card is still there, so it's about that, whatever was said in between
            self.begin(line, lambda task: self.find_more(task, topic, "more", ""))
            return True
        if topic and time.time() - at < (600 if shown else 180) and not any(after(m) for m in self.history):    # nothing else came in between
            if CARD_AGAIN.fullmatch(actions.plain(line).strip(" ?!.")):    # the card is ready, no model has to draw it
                self.stop(quiet=True)
                self.show_float(topic["title"], topic)
                self.told_of = topic, time.time()
                self.answer_now("Here's the card.")
                return True
            more = webfind.follow(line, topic["title"])
            if more and not people.mentioned(line):    # a friend's name never goes online
                self.stop(quiet=True)
                self.begin(line, lambda task: self.find_more(task, topic, *more))
                return True
        look, small = skin.wants(line, self.overdrive, time.time() - self.skin_at < 180), sounds.wants(line)
        if look:
            self.set_overdrive(look == "on")
            self.answer_now("Overdrive." if self.overdrive else "Back to normal.")
        elif small:
            self.sounds = small == "on"
            self.save()
            self.answer_now(f"My small sounds are {small}.")
            self.chime("done")
        return bool(look or small)

    def set_overdrive(self, on):
        if on == self.overdrive:
            return
        core = next((p for p in self.panels if p.kind == "core" and not p.floating and p.isVisible()), None)
        old = self.grab() if self.seen and self.isVisible() and not self.isMinimized() else None
        self.overdrive, self.backdrop, self.skin_at = on, None, time.time()
        skin.wear(sys.modules[__name__], on)
        if self.ball_card:
            self.ball_card.back = None
        for box in self.all_boxes + self.cards:
            box.update()
        self.update()
        self.bar.update()
        if old:
            skin.Wipe(self, old, self.grab(), core.mapTo(self, core.rect().center()) if core else self.rect().center(), ACCENTS[0])
        self.note("Overdrive on" if on else "Overdrive off")
        self.save()

    def chime(self, name):
        """One of the three small sounds."""
        file = sounds.FOLDER / f"{name}.wav"
        if self.sounds and not self.playing and file.is_file():
            self.ears.tell(do="chime", file=str(file))

    # ---- "tell me about X"
    def find_topic(self, task, topic):
        """Looks it up on the task's own thread: Wikipedia, then the web, then the notes about the user's friends. A friend's own name goes to the notes right away and never online."""
        name = next((m[0] for m in [re.search(re.escape(topic), task.said, re.I)] if m), topic)    # written like the user wrote it
        name = name if name != name.lower() else name.title()
        friends = people.friend(topic)
        if friends:
            task.trail.append(("looked", "it's a friend, so only in the notes"))
            return self.from_notes(task, people.about(friends)) or f"I know {' and '.join(p['real'] or p['account'] for p in friends[:3])}, but I have nothing saved about that."
        got, unknown = None, False
        try:
            got, why = tellme.look(topic), "no article for a card"
        except tellme.Unknown:
            unknown, why = True, "Wikipedia doesn't know it"
        except (OSError, ValueError, KeyError, TypeError) as e:
            why = f"Wikipedia didn't answer: {type(e).__name__}: {e}"
        task.check()
        if got and webfind.one_of(topic, got["title"]):    # he asked three times about the 5090 and heard about its whole series
            said = self.find_one(task, topic, name, got)
            if said:
                return said
        if got:
            task.trail.append(("looked", f"card from Wikipedia: {got['title']}"))
            task.topic = got
            task.kept = f"About {got['title']}, from Wikipedia: " + " ".join(got["story"])[:900]
            return got["story"][0]
        task.trail.append(("looked", why))
        fill = self.open_draft(task, name)
        results, online = webfind.look(topic, unknown)
        task.check()
        said = webfind.answer(task.from_results(webfind.RULES, webfind.question(topic, results), feed=fill), results) if results else None
        task.trail.append(("looked", f"web: {len(results)} results, {'answered from them' if said else 'nothing about it'}" if online or results else "the search didn't answer"))
        if said:
            said["text"] = task.in_english(said["text"])
            task.topic = webfind.card(name, said)
            return f"From {said['sites']}: {said['text']}"
        task.check()
        said = self.from_notes(task, people.about(people.match(topic), topic))
        if said:
            return said
        if unknown:    # the model would only guess who that is
            return f"I found nothing about {name} on Wikipedia, on the web or in my notes about your friends." if online else f"Wikipedia has no page about {name}, my notes about your friends have nothing, and the web search didn't answer. Try again in a bit."
        task.no_look = True    # it's about the world, not about the screen
        raise hands.AskModel

    def told(self, task, title, results, rules, question, fill, **more):
        """An answer that the model writes from these results, with its card. "" if they have nothing."""
        task.check()
        said = webfind.answer(task.from_results(rules, webfind.question(question, results, "The question"), 400, fill), results) if results else None
        if not said:
            return ""
        said["text"] = task.in_english(said["text"])
        task.topic = {**webfind.card(title, said), **more}
        return f"From {said['sites']}: {said['text']}"

    def find_one(self, task, topic, name, got):
        """One of the things on a page about many of them, such as the 5090. "" if the web has nothing, then the page is still better than that."""
        name = name.upper() if re.search(r"\d", name) and len(name) < 9 else name
        try:
            fill = self.open_draft(task, name)
            results = [r for r in webfind.web(f"{topic} {got['title']}", 1100) if all(n in r["title"] + r["text"] + r["url"] for n in re.findall(r"\d{3,}", topic))][:webfind.MOST]
            said = self.told(task, name, results, webfind.HOW_RULES, f"What is special about the {name} itself, out of the {got['title']}? Its speed, memory, price and what it's good for", fill, links=got["links"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            task.trail.append(("looked", f"the search didn't answer: {type(e).__name__}: {e}"))
            return ""
        task.trail.append(("looked", f"web, {name} itself: {len(results)} results, {'answered from them' if said else 'nothing about it'}"))
        return said

    def find_slang(self, task, word):
        """What a word means by the Urban Dictionary. The model used to make this up."""
        fill = self.open_draft(task, word.title())
        try:
            results = webfind.on_site(word, webfind.SITES["urban dictionary"], "urban dictionary")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            task.trail.append(("looked", f"the search didn't answer: {type(e).__name__}: {e}"))
            return "The web search didn't answer, so I can't look at the Urban Dictionary. Try again in a bit."
        said = self.told(task, word.title(), results, webfind.SLANG_RULES, f"What does \"{word}\" mean as slang?", fill, ask=f"{word} urban dictionary")
        task.trail.append(("looked", f"urban dictionary: {len(results)} results, {'answered from them' if said else 'nothing about it'}"))
        return said or f"I couldn't find \"{word}\" on the Urban Dictionary."

    def read_page(self, task, url, line):
        """A page he sent the address of. If it can't be read he says so, instead of telling what could be on it."""
        name = webfind.in_link(url)
        title = name[:1].upper() + name[1:] if name else webfind.site(url)
        fill = self.open_draft(task, title)
        results, how = webfind.read_link(url)
        rest = " ".join(webfind.LINK.sub(" ", line).split())
        said = self.told(task, title, results, webfind.PAGE_RULES, f"What does this page say about {title}?" + (yours.fill(f" $OWNER wrote: {rest}") if rest else ""), fill)
        task.trail.append(("looked", f"{how}: {len(results)} results, {'answered from them' if said else 'nothing useful'}"))
        return said or f"I couldn't read that page on {webfind.site(url)}. Open it on your screen and ask me about it, then I'll look."

    def find_way(self, task, how):
        """"How to ... in ...": from the web, since the model makes such things up. It answers by itself only if the web has nothing."""
        title = webfind.subject(how)
        fill = self.open_draft(task, title)
        try:
            results = webfind.web(how, 1100)[:webfind.MOST]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            results = []
            task.trail.append(("looked", f"the search didn't answer: {type(e).__name__}: {e}"))
        task.check()
        said = webfind.answer(task.from_results(webfind.HOW_RULES, webfind.question(how, results, "The question"), feed=fill), results) if results else None
        task.trail.append(("looked", f"web: {len(results)} results, {'answered from them' if said else 'nothing about it'}"))
        if not said:
            task.no_look = True
            raise hands.AskModel
        said["text"] = task.in_english(said["text"])
        task.topic = {**webfind.card(title, said), "ask": how, "asked": True, "seen": [r["url"] for r in results]}
        return f"From {said['sites']}: {said['text']}"

    def more_about(self, topic):
        """The button on a card: a short summary from the web, and more with the next click."""
        self.stop(quiet=True)
        self.begin(f"Tell me more about {topic['title']}", lambda task: self.find_more(task, topic, "more" if topic.get("from") or topic.get("more") else "short", ""))

    def find_more(self, task, topic, how, ask):
        """Searches the web without opening anything, and adds the answer to the card. ask: his question, or "" for more in general."""
        look = ask or topic.get("ask") or topic["title"]
        rules, long, most = webfind.FULL[how]
        fill = self.open_draft(task, topic["title"], topic, how, ask)
        try:
            results = webfind.web(look, long)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            task.trail.append(("looked", f"the search didn't answer: {type(e).__name__}: {e}"))
            return "The web search didn't answer. Try again in a bit."
        task.check()
        close = results if topic.get("asked") else [r for r in results if webfind.about_it(topic["title"], r)]    # no page has all the words of a question like "best value laptop"
        results = close if close or topic.get("from") else results    # a name that Wikipedia doesn't know could be somebody else
        seen = topic.get("seen") or []
        results = (results if ask else webfind.fresh(results, seen))[:webfind.MOST]
        known = " ".join(w for part in (topic, *(topic.get("more") or [])) for w in part["story"])[:1500]
        words = webfind.question(look, results, yours.fill(f"It's about {topic['title']}.\n$OWNER was told already: {known}\nThe question") if ask else yours.fill(f"$OWNER was told already: {known}\nTell more about"))
        said = webfind.answer(task.from_results(rules, words, most, fill), results) if results else None
        task.trail.append(("looked", f"web, {how}: {len(results)} results, {'answered from them' if said else 'nothing about it'}"))
        if not said:
            return "I found nothing about that on the web." if ask else f"That's all I found about {topic['title']}. Ask me something exact about it and I'll look for that."
        said["text"] = task.in_english(said["text"])
        task.topic = {**webfind.add(topic, how, ask, said), "seen": [*seen, *(r["url"] for r in results)]}
        return f"From {said['sites']}: {said['text']}"

    @staticmethod
    def from_notes(task, notes):
        """Lets the model answer from these notes about friends. They stay away from Google and from his tools. "" if there are none."""
        if notes:
            task.given, task.no_look = notes, True
            raise hands.AskModel
        return ""

    def open_draft(self, task, title, *more):
        """Opens the card at once and returns what fills it in while the model writes. more: the card that it's added to, how much, and the question."""
        job, born, last = self.job, time.time(), [0.0]

        def put(text=""):
            def show():
                if job != self.job or self.task is not task:    # stopped, or done already
                    return
                self.draft = title, more[0] if more else None
                self.put_card(webfind.draft(title, *more, text=text))
            self.please.emit(show)

        def fill(said):
            text = webfind.so_far(said)
            if text and time.time() - last[0] > .12:
                if not last[0]:
                    task.trail.append(("looked", f"first words on the card after {time.time() - born:.1f} s"))
                last[0] = time.time()
                put(text)
        put()
        return fill

    def end_draft(self):
        """Nothing came of it: the card goes away, or is again what it was before."""
        (title, before), self.draft = self.draft, (None, None)
        f = next((f for f in self.floats if title and isinstance(f.box, self.Topic) and f.box.got["title"] == title), None)
        if f and f.box.got.get("draft"):
            self.put_card(before) if before else self.drop_float(f)

    def put_card(self, got):
        """The card of this topic with these words, in the same place if it's open already. There is only one at a time."""
        old = next((f for f in self.floats if isinstance(f.box, self.Topic) and f.box.got["title"] == got["title"]), None)
        for f in [f for f in self.floats if isinstance(f.box, self.Topic) and f is not old]:
            self.drop_float(f)
        if not old:
            return self.show_float(got["title"], got)
        old.resize(*old.box.put(got["title"], got))
        old.box.setGeometry(old.rect())
        room, spot = old.screen().availableGeometry(), old.pos()
        old.move(max(room.left(), min(spot.x(), room.right() - old.width())), max(room.top(), min(spot.y(), room.bottom() - old.height())))
        old.box.update()
        old.raise_()
        return old

    def show_topic(self, got, job):
        """The card, his voice with the pointer, and then the pictures as they come in."""
        self.draft = None, None
        box = self.put_card(got).box
        if self.voice:
            self.tour = f"{job}:", box
            for i, words in list(enumerate(box.words))[-(got.get("new") or len(box.words)):]:
                self.ears.tell(do="say", text=words, tag=f"{job}:{i}")

        def show(i, data):
            self.please.emit(lambda: box.floating in self.floats and box.show_picture(i, data))
        if got["links"] and not box.pics:
            threading.Thread(target=tellme.pictures, args=(got["links"], show), daemon=True).start()

    def on_tour(self, e):
        """His voice began or ended a part of the card."""
        name, box = self.tour or ("", None)
        part = str(e.get("tag", ""))
        if not box or not part.startswith(name) or box.floating not in self.floats:
            return
        i = int(part[len(name):])
        if e["event"] == "saying":
            box.point(i)
        elif i == len(box.words) - 1:
            box.point(None)
            self.tour = None

    # ---- voice
    def speak(self, line):
        if self.voice:
            self.ears.tell(do="say", text=line)

    def mic_label(self):
        return "Mic is off" if not self.mic else "No microphone" if self.mic_ok is False else "Mic is on"

    def toggle_mic(self):
        self.mic = not self.mic
        self.ears.tell(do="listen", on=self.mic)
        self.save()
        self.update()

    def toggle_free(self):
        """Off, on, on in calls too, and off again. ears.py decides when it's safe to skip "Hey Bebop"."""
        self.free, self.calls = (True, False) if not self.free else (True, True) if not self.calls else (False, False)
        self.free_why = ""
        if self.free and not self.mic:
            self.toggle_mic()
        self.ears.tell(do="free", on=self.free, calls=self.calls)
        self.tell("Hands-free is off. Say Hey Bebop first." if not self.free else
                  "Hands-free works in calls too now, when I listen through your headset. I'll take what you say to friends as requests, so switch it back when you just want to chat."
                  if self.calls else "Hands-free is on. Just talk to me. During calls you still need to say Hey Bebop. Click the button again to use it in calls too.")
        self.save()
        self.update()

    def free_label(self):
        return "Hands-free is off" if not self.free else "Hands-free: calls too" if self.calls else "Hands-free is on"

    def status(self):
        label = self.shown[0]
        if self.playing or self.state != "idle" or not self.mic:
            return label
        if self.mic_ok is None and self.ears.proc:
            return "Getting my ears ready, one moment"
        if self.muted:
            return "Your mic is silent. Is it muted on the headset?"
        if not self.free:
            return label
        if time.time() - self.missed < 6:
            if self.missed_why.startswith("that didn't sound"):
                return "I heard someone, but it didn't sound like you"
            return "I heard you, but say \"Hey Bebop\" first" + (f": {self.missed_why}" if self.missed_why else "")
        return f"Say \"Hey Bebop\": {self.free_why}" if self.free_why else "Listening, just talk"

    def toggle_voice(self):
        self.voice = not self.voice
        if self.voice:
            self.speak("Voice on.")
        else:
            self.ears.tell(do="hush")
        self.save()
        self.update()

    def on_heard(self, e):
        kind = e.get("event")
        if kind == "mic":
            self.mic_ok = bool(e.get("ok"))
            self.write_check(["microphone: " + (f"ok, {e.get('name', '')}" if self.mic_ok else str(e.get("text")))])
            if not self.mic_ok:
                self.tell(f"I can't hear you right now ({e.get('text', 'no microphone')}).")
            self.update()
        elif kind == "problem":
            self.note("Problem with " + str(e.get("text", ""))[:120])
            self.write_check(["problem: " + str(e.get("text", ""))[:200]])
        elif kind == "stuck":
            self.write_check([f"{datetime.now():%H:%M:%S} hearing got stuck and restarts: {e.get('text')}"])
            self.note("Restarting my hearing")
        elif kind == "muted":
            self.muted = bool(e.get("on"))
            self.update()
        elif kind == "ignored":
            self.missed, self.missed_why = time.time(), str(e.get("why") or "")
            self.update()
        elif kind == "fell":
            self.free_why, self.muted, self.mic_ok = "", False, None
            self.write_check([str(e.get("text"))])
        elif kind == "free":
            if str(e.get("why", "")).startswith("I can't"):
                self.write_check(["hands-free: " + e["why"]])
            self.free_why = str(e.get("why", ""))
            self.update()
        elif kind == "voiced":
            self.speed(f"voice: {e.get('took', 0)} ms until he starts talking" + (", kept from before" if e.get("kept") else "") +
                       (f" (headset ready after {e['headset']}, first sound came after {e['first']}, {e['cut']} of silence cut, connection {'open already' if e.get('warm') else 'new'})" if "first" in e else ""))
        elif kind in ("saying", "said"):    # part of a card
            self.on_tour(e)
        elif kind == "spoke":
            self.write_check([f"spoke out loud: ok, {e.get('voice')}, on {e.get('where')}"])
        elif kind == "stop":
            self.stop()
        elif kind == "called":
            self.get_ready()
            self.bar.step("Yeah? I'm listening")
            self.bar.gone.start(8000)
        elif kind == "heard" and self.mic:
            self.speed(f"hearing: {e.get('took', 0)} ms to turn {e.get('long', 0)} s of speech into text on the {e.get('on')}")
            self.bar.step(f"\"{e['text'][:80]}\"")
            self.bar.gone.start(4000)
            e["text"] = actions.heard_right(e["text"])
            word = re.sub(r"[^a-z ]", "", e["text"].lower()).strip()
            if word in ("no", "nope") and self.bar.question:    # saying no is always safe. Yes still needs a click.
                return self.bar.refuse("his voice")
            if word in ("yes", "yeah", "yep", "yup", "sure", "no", "nope", "yes please", "no thanks") and not self.task and time.time() - self.asked > 45:
                return    # nobody asked anything, so it was meant for someone else
            asked = bool(self.log) and self.log[-1][0] == "Bebop" and self.log[-1][1].rstrip().endswith("?")
            if not e.get("named") and not asked and not self.bar.question and not self.playing and not (self.task and self.task.waiting):
                if actions.unfinished(e["text"]):    # "Okay, so I think I'm like": he's thinking, or talks to somebody else
                    return self.note("Kept quiet: that broke off")
                if actions.mumbled(e["text"]):    # "Inch don't care, resolucía": another language, written down as English
                    return self.note("Kept quiet: I didn't get that")
                if time.time() - self.hushed < self.QUIET and not actions.asks_him(e["text"]) and not honest.order(e["text"]) and not webfind.follow(e["text"], (self.told_of[0] or {}).get("title", "")):
                    return self.note("Kept quiet after shut up")
            self.hushed = 0.0
            job = self.job
            self.say(e["text"])
            if self.task and self.job != job:
                now = self.job
                QTimer.singleShot(sounds.WAIT, lambda: self.chime("heard") if self.task and self.job == now else None)

    def do(self, action, v):
        """Runs one command. Returns (what Bebop says, what goes in the log or None)."""
        no = "I couldn't do that here. It only works on Windows."
        if action == "timer":
            self.add_timer(*v)
            m, s = divmod(v[0], 60)
            return "Timer set for " + (f"{m} min" if m else "") + (" " if m and s else "") + (f"{s} sec" if s else "") + ".", f"Timer: {v[1]}"
        if action == "steam_library":
            ok = actions.steam_library()
            return ("Steam's library is open.", "Opened Steam's library") if ok else (no, None)
        if action == "time_left":
            return self.time_left(v), "Told the time left"
        if action == "no_timer":
            return self.end_timers(v)
        if action == "me":
            if v == "hide":
                self.showMinimized()
                return "Okay.", "Went to the taskbar"
            said = self.resize_himself(v)
            self.raise_()
            self.activateWindow()
            return said, "Came back" if v == "show" else "Changed the size of his window"
        if action == "sound":
            if actions.set_mute(not v):
                return ("The sound is on.", "Sound on") if v else ("Muted.", "Sound off")
            return ("I pressed mute, but I can't check if the sound is on now.", "Mute on or off") if actions.press("mute") else (no, None)
        if action == "todo":
            self.add_todo(v)
            return f"Added \"{v}\" to your list.", f"To-do: {v}"
        if action == "screenshot":
            folder = Path.home() / "Pictures" / "Bebop"
            file = folder / f"screenshot {datetime.now():%Y-%m-%d %H-%M-%S}.png"
            try:
                folder.mkdir(parents=True, exist_ok=True)
                if (self.screen() or QGuiApplication.primaryScreen()).grabWindow(0).save(str(file)):
                    return "Saved it in Pictures, in the Bebop folder.", "Took a screenshot"
            except OSError:
                pass
            return "I couldn't save the screenshot.", None
        if action == "files":
            self.set_files(v)
            if v and not any(p.kind == "core" for p in self.panels):
                return "The file ball is on, but the Bebop panel isn't on the screen. Add it with Edit layout.", "File ball on"
            return ("The file ball is on.", "File ball on") if v else ("The file ball is off.", "File ball off")
        if action == "look":
            if not self.files:
                self.set_files(True)
            if v == "games":
                if self.look == "all":
                    self.set_look("neurons")
                if not self.map:
                    return "I'm still finding your games. Try again in a moment.", None
                what = ["games", "", 0, [("Everything", None)]]
                what[3].append(("Games", what))
                self.show_map(what)
                return "Here are your games.", "Showed the games"
            self.set_look(v)
            return {"stars": "Your files are constellations now.", "neurons": "Your files are neurons now.", "all": "Here are all the files."}[v], "Changed the look"
        if action == "air":
            if v and self.eye:
                return "Hand control is already on.", None
            if not v and not self.eye:
                return "Hand control is already off.", None
            said = self.set_hands(v)
            return said, None if v else "Hand control off"
        if action == "temps":
            cpu, gpu = self.stats["cpu_temp"], self.stats["gpu_temp"]
            known = [f"the {n} is at {t:.0f} degrees" for n, t in (("CPU", cpu), ("graphics card", gpu)) if t is not None]
            if not known:
                return "I can't read the temperatures on this PC yet.", None
            said = " and ".join(known) + ("." if cpu is not None else ". I can't read the CPU's temperature yet." if gpu is not None else ".")
            return said[0].upper() + said[1:], "Read the temperatures"
        if action == "lock":
            if not actions.WIN:
                return no, None
            actions.ctypes.windll.user32.LockWorkStation()
            return "Locked.", "Locked the PC"
        if action == "key":
            did = {"mute": "Mute on or off", "up": "Volume up", "down": "Volume down", "next": "Next song", "previous": "Previous song", "play": "Play or pause"}[v[0]]
            return (did + ".", did) if actions.press(*v) else (no, None)
        if action == "search":
            actions.webbrowser.open("https://www.google.com/search?q=" + actions.urllib.parse.quote(v))
            return f"Searching for {v}.", f"Searched: {v}"
        name = actions.open_app(v)
        return (f"Opening {name}.", f"Opened {name}") if name else (f"I couldn't find \"{v}\" on this PC.", None)

    # ---- the file ball
    links_on = property(lambda s: {fileball.USES, fileball.NAME, fileball.FOLDER} - set(s.links_off))

    def scan_files(self):
        """Looks for new files on a thread. The old ball stays until the new one is ready."""
        if self.scanning or not self.files:
            return
        self.scanning, old = True, self.ball

        def go():
            start, ball, said, every = time.time(), old, "", []
            try:
                ball = fileball.scan(old, found=every)
                self.every = every, time.time()
                said = f"file ball: {len(ball.files)} files, {sum(k != fileball.FOLDER for *_, k in ball.links)} links, {time.time() - start:.1f} s, " + ", ".join(
                    f"{n} {sum(f.place == n for f in ball.files)}" for n, *_ in ball.places) if ball else "file ball: no files found"
            except Exception as e:
                said = f"file ball: did not work, {type(e).__name__}: {e}"

            def done():
                self.scanning = False
                if ball is not old or not old:
                    self.write_check([said])
                self.ball, self.known_files = ball, None
                if not self.map or self.map_at is None and not any(p.kind == "core" and p.picked for p in self.panels):
                    self.show_map(None, quiet=True)
            self.please.emit(done)
        threading.Thread(target=go, daemon=True).start()

    def current_file(self):
        """The file that "it" and "this file" mean: picked on the ball, or talked about just now."""
        core = next((p for p in self.panels if p.kind == "core" and p.ball and p.picked), None)
        if core and isinstance(core.picked, fileball.File):
            return core.picked
        return self.about[0] if self.about and time.time() - self.about[1] < askfiles.ABOUT else None

    def show_on_ball(self, files):
        for p in self.panels:
            if p.kind == "core" and p.ball and files:
                p.pick(files[0])
                p.marked = files if len(files) > 1 else []
                if p.map and p.marked:
                    p.meet(files[1:])

    # ---- the calm view of the files
    def show_map(self, what, quiet=False):
        """what: None for everything at a glance, or (kind, path, page, trail). It is put together on a thread."""
        if not self.files:
            return
        self.map_job += 1
        job, every, ball = self.map_job, self.every[0] if self.every else [], self.ball

        def go():
            got, said, start = None, "", time.time()
            try:
                spots = fileball.places()
                where = lambda link: skymap.target(link.read_bytes()[:20_000])
                if what is None:
                    self.shelf = games.shelf(actions.start_menu, actions.store_apps, where)
                    if every or self.shelf:
                        recent = skymap.lately(spots)
                        got = skymap.home(spots, every, recent, self.shelf)
                        said = f"file view: {len(got.nodes)} things in {len(got.groups)} groups, {len(got.wide)} further out, {len(recent)} opened lately, games " + (", ".join(f"{s} {sum(g.shop == s for g in self.shelf)}" for s in sorted({g.shop for g in self.shelf})) or "none") + f", {time.time() - start:.1f} s" if got else ""
                elif what[0] == "games":
                    got = skymap.shelf(self.shelf, what[3], self.unowned(), what[2] - 1 if what[2] else None)
                else:
                    got = skymap.folder(what[1], what[3], spots, what[2])
            except Exception as e:    # a folder that is gone or closed to him
                said = f"file view: did not work, {type(e).__name__}"

            def done():
                if job != self.map_job:
                    return
                if said and said.rsplit(",", 1)[0] != self.map_said:
                    self.map_said = said.rsplit(",", 1)[0]
                    self.write_check([said])
                if not got:
                    if what:
                        self.note("I couldn't open that folder")
                    return
                same = quiet and self.map is not None
                if same and (self.map_at is not None or any(p.kind == "core" and (p.picked or p.moves.holding) for p in self.panels)):
                    return    # he is busy with it, so it comes next time
                self.map, self.map_at = got, what
                for p in self.panels:
                    if p.kind == "core":
                        if not same:
                            p.zoom, p.M = 1.0, fileball.START
                        p.trail = []
                        if p.picked or p.marked:
                            p.pick(None)
                        p.over = None
                if not same:
                    self.map_born = time.monotonic()
            self.please.emit(done)
        threading.Thread(target=go, daemon=True).start()

    def unowned(self):
        """Games in the library that aren't installed."""
        have = {games.plainly(g.name) for g in self.shelf}
        return sorted((g for g in games.library() if games.plainly(g.name) not in have), key=lambda g: g.name.casefold())

    def go_into(self, node):
        trail = self.map.trail
        if node.page and len(trail) > 1 and node.kind == "more":
            trail = trail[:-1]    # the next page takes the place of this one
        name = "Games" if node.kind == "games" and not node.page else "Not installed" if node.kind == "games" else os.path.basename(node.path) if node.kind == "more" else node.name
        if trail[-1][0] == name:
            trail = trail[:-1]
        what = ["games" if node.kind == "games" else "folder", node.path, node.page, None]
        what[3] = trail + [(name, what)]    # its own way back
        self.show_map(what)

    def goes_with(self, f):
        """[(file, kind, why)] for a file from any view."""
        if not self.ball:
            return []
        if self.known_files is None or self.known_files[0] is not self.ball or self.known_files[2] != len(self.ball.files):
            self.known_files = self.ball, {o.path: o for o in self.ball.files}, len(self.ball.files)
        mine = self.known_files[1].get(f.path)
        if mine:
            return self.ball.related(mine, {fileball.USES, fileball.NAME, fileball.FOLDER})
        return [(o, fileball.FOLDER, "Same folder") for o in (self.every[0] if self.every else ()) if o.folder == f.folder and o.path != f.path][:200]

    def look_for(self, words):
        """Games and files whose name has all the words, for the search box."""
        want = words.casefold().split()
        if not want:
            return []
        core = next((p for p in self.panels if p.kind == "core"), None)
        kept = core.picked if core and isinstance(core.picked, skymap.Node) else None
        play = [kept if kept and kept.game == g else skymap.Node("game", g.name, skymap.GAMES, g.shop, game=g) for g in self.shelf if all(w in g.name.casefold() for w in want)]
        for n in play:
            here = next((o for o in self.map.nodes if o.game == n.game), None)
            n.p = here.p if here else (0.0, .34, .94)
        files = fileball.Ball(self.every[0] if self.every else self.ball.files, [], []).find(words)[:60]
        return [next((o for o in self.map.nodes if o.game == n.game), n) for n in play] + files

    def next_look(self):
        order = list(skylook.LOOKS)
        self.set_look(order[(order.index(self.look) + 1) % len(order)])

    def set_look(self, look):
        for p in self.panels:
            if p.kind == "core" and p.ball:
                p.pick(None)
        self.look, self.map_born = look, time.monotonic()
        self.save()
        for p in self.panels:
            if p.kind == "core":
                p.zoom, p.mid = 1.0, None
                p.update()

    def play(self, game):
        """Starts a game from the ball. One that isn't installed goes the usual way, which needs a click on Allow."""
        if time.monotonic() - self.started.get(game.ident, -99) < 8:    # a second pinch or click must not start it twice
            return
        self.started[game.ident] = time.monotonic()
        self.ball_steps_back()
        if not game.installed:
            return self.begin(f"Install {game.name}", lambda task: task.direct("game", lambda: task.launch(game)))

        def go():
            fine = games.start(game)
            self.please.emit(lambda: (self.tell(f"Starting {game.name}."), self.note(f"Started {game.name}")) if fine else self.tell(f"I couldn't start {game.name}."))
        threading.Thread(target=go, daemon=True).start()

    def file_question(self, line):
        """The work for a question about his files, or None if it's about something else."""
        wait, self.waiting = self.waiting, None
        if wait and time.time() - wait["at"] < askfiles.WAIT:
            what = askfiles.follow(line, wait)
            if what == "no":
                return lambda task: "Okay."
            if what == "haiku":
                return askfiles.answer(lambda files: files.haiku(wait))
            if what:
                return askfiles.answer(lambda files: files.open(wait["hits"][what[1]], what[0] == "show"))
        ask = askfiles.sure(askfiles.parse(line, bool(self.current_file())), self.every[0] if self.every else ())
        return askfiles.answer(ask) if ask else None

    # ---- hands in the air. Always off when Bebop starts, so the camera only runs after he asked for it
    def set_hands(self, on, why=""):
        """Turns the camera and hand control on or off. Returns what to tell him."""
        eye, self.eye = self.eye, None
        core = next((p for p in self.panels if p.kind == "core"), None)
        if eye:
            eye.close()
            fps = sorted(self.eye_fps)
            m = core.moves if core else airhands.Moves()
            self.write_check([f"hand control off{why and ' (' + why + ')'}: {fps[len(fps) // 2] if fps else 0:.0f} pictures a second, slowest {fps[0] if fps else 0:.0f}, {m.pinches} pinches, {m.taps} quick ones, {m.opens} opened a file"])
        if core:
            core.on_hands(None)
            core.moves = airhands.Moves()
        if not on:
            self.update_core()
            return "Hand control is off, and so is the camera."
        if not core:
            return "The Bebop panel isn't on the screen. Add it with Edit layout first."
        if not airhands.PYTHON.is_file() or not (airhands.TEST / "env" / "ready.txt").is_file():
            return "Hand tracking isn't installed yet. Open start hand test.bat in the hand test folder once."
        if not self.files:
            self.set_files(True)
        self.eye_says, self.eye_free, self.eye_fps, self.eye_seen = "Starting", time.monotonic(), [], (0.0, True)
        try:
            box = []
            self.eye = airhands.Eye(lambda line: self.please.emit(lambda: self.on_eye(box, line)))
            box.append(self.eye)
        except OSError:
            self.eye = None
            return "I couldn't start hand tracking."
        self.note("Hand control on")
        self.update_core()
        return "Hand control is on. Pinch to spin, use both hands to zoom, pinch quickly on a file to pick it, and twice to open it."

    def flip_hands(self):
        self.tell(self.set_hands(not self.eye))

    def on_eye(self, box, line):
        """One line from the camera's helper, on the window's thread."""
        if not self.eye or not box or box[0] is not self.eye:    # from one that is already off
            return
        core = next((p for p in self.panels if p.kind == "core"), None)
        if "over" in line:
            self.set_hands(False, "stopped by itself, " + line["over"])
            self.tell("Hand tracking stopped by itself, so hand control is off.")
        elif "log" in line:
            self.write_check(["hands: " + str(line["log"])[:200]])
        elif "say" in line:
            if re.search(r"can't|stopped", line["say"]) and line["say"] != self.eye_says:
                self.tell(line["say"])
            self.eye_says = line["say"]
        elif "hands" in line and core:
            self.eye_says = ""
            if line["fps"] and (not self.eye_fps or self.ticks != getattr(self, "eye_tick", None)):
                self.eye_tick = self.ticks
                self.eye_fps.append(line["fps"])
            core.on_hands(line if self.hands_free(core) else None)

    def hands_free(self, core):
        """Hands only count while he can see the ball: not behind another window, and not with a menu or a question open."""
        now = time.monotonic()
        if now - self.eye_seen[0] > .25:
            app = QApplication
            win = core.window()
            seen = win.isVisible() and not win.isMinimized() and not app.activePopupWidget() and not app.activeModalWidget() and not self.bar.question
            if seen and actions.WIN:
                at, ratio = core.mapTo(win, core.rect().center()), win.devicePixelRatioF()
                seen = pc.on_top(int(win.winId()), round(at.x() * ratio), round(at.y() * ratio))
            self.eye_seen = now, bool(seen)
            if seen:
                self.eye_free = now
        return self.eye_seen[1]

    def hands_word(self):
        if not self.eye:
            return "Hand control is off"
        return "Hands paused" if not self.eye_says and not self.eye_seen[1] else "Camera is starting" if self.eye_says else "Hand control is on"

    def update_core(self):
        for p in self.panels:
            if p.kind == "core":
                p.update()

    def set_files(self, on):
        if not on:
            self.close_ball()
        if not on and self.eye:
            self.set_hands(False)
        self.files = on
        self.save()
        self.scan_files()
        for p in self.panels:
            p.update()

    def flip_links(self, kind):
        self.links_off = [k for k in self.links_off if k != kind] if kind in self.links_off else self.links_off + [kind]
        self.save()

    def open_file(self, f, in_folder=False):
        self.ball_steps_back()

        def go():
            did = fileball.open_file(f.path, in_folder)

            def done():
                if did in ("opened", "shown"):
                    self.note(f"{'Opened' if did == 'opened' else 'Showed'} {f.name}")
                else:
                    self.tell(f"{f.name} isn't there any more." if did == "gone" else "I couldn't open that file.")
            self.please.emit(done)
        threading.Thread(target=go, daemon=True).start()

    def ring(self):
        """The alarm of a timer. It also rings when his voice is off."""
        if self.ears.proc and self.ears.proc.poll() is None:
            return self.ears.tell(do="ring", file=str(next((HERE / n for n in OWN_ALARMS if (HERE / n).is_file()), ALARM)))    # through the headset, before he says it
        try:
            import winsound
            winsound.PlaySound(str(ALARM), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except (ImportError, RuntimeError):
            QApplication.beep()

    def remind(self, line, stay):
        """Says it, writes it, and shows it in the small bar above other windows, unless the bar is busy with a task."""
        self.tell(line)
        self.speak(line)
        if not self.task and not self.bar.question:
            self.bar.step(line)
            self.bar.gone.start(stay)

    def add_timer(self, secs, label):
        self.timers.append({"label": label, "end": time.time() + secs, "total": secs})
        self.timers.sort(key=lambda t: t["end"])
        self.save()

    @staticmethod
    def timer_words(s):
        return set(re.sub(r"\b(\d+)[ -]?(?:minutes?|mins?|m)\b", r"\1 min", s.lower()).replace("timer", "").split()) - {"min"}

    def named_timers(self, which):
        """The timers he can mean by "pizza" or "5 minute"."""
        w = self.timer_words(which)
        return [t for t in self.timers if w and w <= self.timer_words(t["label"]) | {str(round(t["total"] / 60))}]

    def time_left(self, which=""):
        """"How much time do I have left on my timer"."""
        if not self.timers:
            return "No timer is running."

        def left(t):
            s = max(1, round(t["end"] - time.time()))
            parts = [(s // 3600, "hour"), (s % 3600 // 60, "minute"), (s % 60 if s < 3600 else 0, "second")]
            return " and ".join(f"{n} {what}{'s' if n != 1 else ''}" for n, what in parts if n)
        found = self.named_timers(which) or self.timers
        if len(found) == 1:
            name = found[0]["label"]
            return f"You have {left(found[0])} left" + ("." if name.lower() == "timer" else f" on the {name} timer.")
        return f"You have {len(found)} timers. " + ", ".join(f"{t['label']}: {left(t)}" for t in found) + " left."

    def end_timers(self, which):
        """"Cancel the timer": which is "all", a name, or "" for the one that ends first. Without a timer it stops the alarm."""
        self.ears.tell(do="hush")
        if not self.timers:
            return "No timer is running.", "Stopped the alarm"
        gone = list(self.timers) if which == "all" else self.named_timers(which)[:1] if which else self.timers[:1]
        if not gone:
            return f"I don't see a timer called \"{which}\".", None
        for t in gone:
            self.drop_timer(t)
        name = gone[0]["label"]
        return ("All timers are gone." if len(gone) > 1 else "The timer is gone." if name.lower() == "timer" else f"The {name} timer is gone."), "Ended a timer"

    def drop_timer(self, t):
        if t in self.timers:
            self.timers.remove(t)
            self.save()

    def add_todo(self, line):
        self.todo.insert(0, {"text": line, "done": False})
        self.save()

    def toggle_todo(self, t):
        t["done"] = not t["done"]
        self.todo.sort(key=lambda i: i["done"])
        self.save()

    def drop_todo(self, t):
        self.todo[:] = [i for i in self.todo if i is not t]
        self.save()

    def closeEvent(self, e):
        winapp.mark(int(self.winId()), False)
        self.stop(quiet=True)
        if self.friends:
            self.friends.stop()
        self.usage.save()
        if self.eye:
            self.set_hands(False)
        self.bar.close()
        self.close_ball()
        for f in self.floats[:]:
            self.drop_float(f)
        self.ink.close()
        self.ears.close()
        self.sensors.quit.set()
        try:
            self.whisper.close()
        except Exception:
            pass    # closing Bebop must always work
        self.save()


FAMILY = "Segoe UI"


def main():
    global FAMILY
    if sys.platform == "win32":    # without a name of his own, Windows shows him in the taskbar under Python's icon
        try:
            actions.ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(winapp.ID)
        except (AttributeError, OSError):
            pass
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(ICON)))
    app.setStyle("Fusion")
    pal = app.palette()
    for role, c in ((QPalette.Window, "#0a2338"), (QPalette.Button, "#1a4a68"), (QPalette.Base, "#06182a"), (QPalette.Light, "#2b6d93"),
                    (QPalette.Midlight, "#235c7e"), (QPalette.Dark, "#0a2338"), (QPalette.Mid, "#123a56"), (QPalette.Shadow, "#04101d"),
                    (QPalette.WindowText, "#e4f6ff"), (QPalette.ButtonText, "#e4f6ff"), (QPalette.Text, "#e4f6ff")):
        pal.setColor(role, QColor(c))
    app.setPalette(pal)
    have = set(QFontDatabase.families())
    FAMILY = ink.FAMILY = next((f for f in ("Bahnschrift", "Segoe UI", "Saira Semi Condensed") if f in have), app.font().family())
    hud = Hud()
    hud.showMaximized()
    winapp.mark(int(hud.winId()))
    return app, hud


if __name__ == "__main__":
    if not winapp.first_one():    # he's open already
        sys.exit(0)
    try:
        app, hud = main()
        if sys.platform == "win32":
            threading.Thread(target=winapp.register_quietly, daemon=True).start()
        code = app.exec()
    except Exception:
        import traceback
        (HERE / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
    sys.exit(code)
