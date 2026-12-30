"""Floating cards: "show me my timers" puts that part of Bebop's window on the screen, above the other windows.

The file ball gets a card of its own, over the whole screen and with hand control: see BallCard.
A card is the same box as in his window, in a small window of its own. It's drawn once a second or less, and costs nothing once it's closed.
Hud is built on the class Floats. His abilities that answer with words, such as the weather, get a card with the answer."""
import re
import time

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import QWidget

import abilities as A
import actions
import ink
import pc
import places
import tellme

# what he can call each box. The second pattern is too common a word on its own ("show me the music"), so it needs "card", "box" or "panel" behind it
NAMES = {
    "stats": (r"(?:pc|computer|system) ?(?:stats|statistics|gauges|usage|performance|status|temps?|temperatures?)?|stats|statistics|gauges|(?:cpu|gpu|ram|processor|graphics(?: card)?|memory|vram|disk)(?:(?: and)? (?:cpu|gpu|ram|processor|graphics card))*(?:'s)? (?:usage|use|load|stats|temps?|temperatures?)|cpu|gpu|ram|temps?|temperatures?", ""),
    "clock": (r"clock|time|date|time and date", ""),
    "timers": (r"timers?|countdowns?|time left(?: on my timers?)?", ""),
    "todo": (r"to[- ]?do'?s?(?: list)?|to[- ]?do lists?|tasks?(?: list)?", "list"),
    "notes": (r"notes?|notepad notes", ""),
    "commands": (r"(?:quick )?commands|(?:quick|shortcut) buttons|short ?cuts?", "buttons"),
    "music": (r"music (?:controls?|buttons)|volume buttons", "music|music player"),
    "brain": (r"models?(?: usage| limits?)?|(?:requests|questions)(?: left| today)?|(?:haiku|gemini|helium|hydrogen)(?:'s)? (?:usage|limit|requests)", "brain|haiku|gemini|helium|hydrogen"),
    "activity": (r"activity|what (?:you|he|bebop) (?:did|have done|has done|'ve done)|what you(?:'ve| have) done", ""),
    "network": (r"(?:internet|network|wi-?fi|download|upload)(?: and upload)? speeds?|network(?: usage)?|internet usage", "internet|wi-?fi"),
    "drives": (r"drives?|disks?|hard drives?|(?:disk|drive|storage|free) space|storage|space left", ""),
    "chat": (r"(?:our|this) (?:chat|conversation)|conversation|what (?:we|i) said", "chat"),
    "reminders": (r"reminders?|alarms?", ""),
    "memory": (r"memories|what you (?:remember|know)(?: about me)?|remembered things", "memory"),
    "routines": (r"routines?", ""),
    "mail": (r"(?:e-?)?mail ?box|(?:e-?)?mail|gmail|inbox|(?:(?:new |unread )?(?:e-?)?mails? )(?:count|counter|number)|(?:number of|how many) (?:new |unread )?(?:e-?)?mails?(?: (?:do )?i (?:have|got|'ve got))?(?: (?:new|unread))?", "calendar|mail and calendar"),
    "used": (r"screen ?time|app usage|(?:programs?|apps?)(?: that)? i(?:'ve)? used?(?: today)?|(?:what|which) (?:programs|apps) i(?:'ve)? used(?: today)?|time (?:on|in) (?:my )?(?:apps|programs|games)", ""),
    "answer": (r"(?:your|the|his) last answer|last answer|what you (?:just )?said", "answer"),
    "care": ("pc care", ""), "look": ("camera and clipboard", "camera|clipboard"), "day": ("", "day"),
}
BOX = r"(?:card|box|panel|widget|window)"
SMALL = r"(?:(?:all|of|my|the|your|a|current|bebop's|floating|little|small) )*"
SHOW = re.compile(rf"(?:show|pull up|bring up|pop up|float|pin)(?: me| us)? (.+?)(?: (?:on|to|in) (?:the|my) (?:screen|desktop|monitor)| as a (?:floating )?card| in a (?:floating )?card| floating)?")
PUT = re.compile(r"(?:put|get|have|keep) (.+?) (?:up )?on (?:the|my) screen|(?:make|open|give me) (.+? " + BOX + r")(?: on (?:the|my) screen)?")
HIDE = re.compile(rf"(hide|close|remove|dismiss|clear|take away|take off|get rid of) (.+?)(?: (?:from|off) (?:the|my) screen)?")
# what gets a card with his answer, because his window has no box that shows it
SAID = {"weather": "Weather", "news": "News", "brief": "Your day", "calendar": "Calendar", "next_event": "Calendar", "mail": "Mail", "top": "What uses the most", "startup": "Startup programs"}
SIZE = {"stats": (430, 270), "clock": (360, 150), "timers": (320, 240), "todo": (340, 320), "commands": (380, 200), "music": (300, 170), "brain": (440, 380), "activity": (340, 270),
        "network": (340, 220), "drives": (360, 200), "notes": (360, 300), "chat": (440, 380), "answer": (440, 150)}
TYPED = ("todo", "notes")    # he can write in these, so they may take the keyboard when he clicks them
LIVE = ("stats", "clock", "timers", "network")    # these change every second
MOST = 8
BALL = actions.BALL.replace("ball|ball of", "(?:ball|bowl)|ball of")    # Whisper sometimes hears a bowl
FULL = r"(?:(?:in|on|to|as)? ?(?:a )?full ?screen(?: card)?|on (?:the|my) screen|as a card|with (?:my )?(?:hands?|hand controls?)|up|again|now)"
BALL_ON = re.compile(rf"(?:(?:show|open|give|get|pull|bring|pop|put|start|launch|turn|switch|see|i want|i want to see|let me see|make|have)(?: me)?(?: up| on)? )?{BALL}(?: on)?(?: (?:and )?{FULL})*")
BALL_OFF = re.compile(rf"(?:(?:close|hide|exit|leave|remove|stop|minimi[sz]e|dismiss|get rid of|turn off|switch off|put away)(?: down)? {BALL}(?: card)?|(?:turn|switch) {BALL} off|{BALL} off)")
BACK = re.compile(r"(?:close|exit|leave|minimi[sz]e)(?: (?:it|this|that|the card|this card|the ball|full ?screen))?|go back|(?:exit|leave|get out of|out of) full ?screen")    # only while the ball covers the screen


def tidy(line):
    """"Show me: timers" is "show me timers"."""
    return re.sub(r"(\bshow(?: me)?)\s*[:,]\s*(?=\w)", r"\1 ", line, flags=re.I)


def box_of(name):
    """The box he means with these words, or None."""
    name = re.sub(rf"^{SMALL}", "", name.strip()) if not re.match(r"(?:the|your) last answer", name) else name
    named = re.fullmatch(rf"(.+?) {BOX}s?", name)
    for kind, (sure, only_named) in NAMES.items():
        if sure and re.fullmatch(sure, name) or named and re.fullmatch("|".join(f"(?:{x})" for x in (sure, only_named) if x), named[1]):
            return kind
    return None


def wants(line):
    """("show", boxes) or ("hide", boxes, "all" or "last"), otherwise None. Only what Bebop's own window has counts, so "show me the desktop" and "show me my games" stay what they were."""
    t = " ".join(A.said(tidy(line)).lower().split())
    m = SHOW.fullmatch(t) or PUT.fullmatch(t)
    if m:
        name = next(g for g in m.groups() if g)
        kinds = [box_of(name)]
        if not kinds[0]:
            kinds = [box_of(x) for x in re.split(r",? and |, ", name)]
        return ("show", list(dict.fromkeys(kinds))) if all(kinds) else None
    m = HIDE.fullmatch(t)
    if m:
        if re.fullmatch(rf"{SMALL}(?:these |those )?(?:cards|widgets|floating cards)", m[2]):
            return "hide", "all"
        if re.fullmatch(r"(?:the|this|that|your) (?:floating )?(?:card|widget)", m[2]):
            return "hide", "last"
        kind = box_of(m[2])
        if kind and (m[1] == "hide" or re.search(rf" {BOX}$", m[2])):    # "close the timer" ends the timer, "close the timer card" only the card
            return "hide", [kind]
        said = next((k for k, title in SAID.items() if re.fullmatch(rf"{SMALL}(?:{k}|{title.lower()})(?: {BOX})?", m[2])), None)
        if said and (m[1] == "hide" or re.search(rf" {BOX}$", m[2])):
            return "hide", [SAID[said]]
    return None


HIMSELF = r"bebop(?:'s)?(?: (?:app|window|program|desktop))?|yourself|you|your (?:app|window|program)"
IT = r"it|this|that|this one|that one|the card|this card|that card|the window|this window"


def move_ask(line):
    """(what, which screen or "", (left/right/middle or "", top/bottom or "")) for "bring the file ball to the right screen" and "move it to the left", otherwise None.
    what is "" when he only says where: "the other screen"."""
    t, _ = places.tablet(actions.plain(tidy(line)).replace("-", " "))
    if re.fullmatch(r"(?:swap|switch|change)(?: to the)?(?: (?:other|next))? (?:screens?|monitors?|displays?)", t):
        return "it", "other", ("", "")
    verb = places.MOVES.match(t)
    on = places.SCREEN.search(t) or places.BARE.search(t)
    which = next((g for g in on.groupdict().values() if g), "") if on else ""
    rest = " ".join((t[:on.start()] + " screen " + t[on.end():]).split()) if on else t
    words = places.MOVES.sub("", rest).split()
    n, small = len(words), places.WORDS | {"onto", "over", "there", "back", "instead", "please", "full", "whole", "up"}
    while n and words[n - 1] in small:
        n -= 1
    what, tail = " ".join(words[:n]), " ".join(words[n:])
    side = next((w for w in ("left", "right") if re.search(rf"\b{w}\b", tail)), "middle" if re.search(r"\b(?:middle|cent(?:er|re))\b", tail) else "")
    level = "top" if re.search(r"\b(?:top|upper)\b", tail) else "bottom" if re.search(r"\b(?:bottom|lower)\b", tail) else ""
    if not (which or side or level) or len(what.split()) > 6 or not verb and (what or not which):
        return None
    return what, places.ORDER.get(which, which), (side, level)


CARD = r"(?:the |this |that |your |my |a |his )?(?:(?P<name>.+?)(?:'s)? )?(?:card|box)"
COPIES = [re.compile(x) for x in (rf"(?:copy|save) (?:me )?{CARD}(?: (?:as|to|like) (?:a |an |the |my )?(?P<how>pictures?|images?|photos?|text|words|clipboard))?",
                                  rf"copy (?:all )?(?:the )?(?P<how>text|words|picture|image|facts|info) (?:of|on|from|in|inside) {CARD}", rf"copy {CARD}(?:'s)? (?P<how>text|words|picture|image|facts|info)",
                                  r"copy (?:it|this|that) as (?:a |an )?(?P<how>picture|image|photo|text|words)", rf"(?:can i |let me |i want to )copy {CARD}")]


def copy_ask(line):
    """("picture" or "text", the name of the card or "") for "copy the card", otherwise None."""
    t = actions.plain(line)
    if t.startswith("save") and "clipboard" not in t:    # that could be a file
        return None
    for rule in COPIES[1:] + COPIES[:1]:    # the widest one last, or "the text of the" would be a card's name
        m = rule.fullmatch(t)
        if m:
            got = m.groupdict()
            return "text" if re.match(r"text|words|facts|info", got.get("how") or "") else "picture", got.get("name") or ""
    return None


def ball_ask(line, is_open, in_view):
    """"show" or "hide" if this is about the ball's card, otherwise ""."""
    t = " ".join(A.said(tidy(line)).lower().split())
    return "hide" if is_open and BALL_OFF.fullmatch(t) or in_view and BACK.fullmatch(t) else "show" if BALL_ON.fullmatch(t) else ""


def answer_card(line):
    """The title for a card with his answer if he said "show me" before an ability, otherwise ""."""
    m = re.match(r"show(?: me)? (.+)", A.said(tidy(line)), re.I)
    ask = m and (A.wants(tidy(line)) or A.wants(m[1]))
    return SAID.get(ask[0], "") if ask else ""


class Float(QWidget):
    whole = False
    """The small window around one box. Drag it anywhere, and the X closes it."""

    def __init__(self, hud, kind, box, size):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | (Qt.Widget if kind in TYPED else Qt.WindowDoesNotAcceptFocus))
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Bebop")
        self.hud, self.kind, self.box, self.grip, self.born = hud, kind, box, None, time.monotonic()
        box.floating = self
        box.setParent(self)
        self.resize(*size)
        box.setGeometry(self.rect())
        box.show()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen); p.setBrush(QColor(4, 16, 29, 238))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 9)

    def close_card(self):
        self.hud.drop_float(self)

    # ---- the box hands these on when he grabs an empty spot of it
    def hold(self, at):
        self.grip = at - self.pos()

    def drag_to(self, at):
        if self.grip is not None:
            self.move(at - self.grip)

    def let_go(self):
        if self.grip is not None:
            self.grip = None
            self.hud.keep_spot(self)


class BallCard(QWidget):
    """The file ball over the whole screen. It's the same ball as in his window, moved here and back, so it's never drawn twice."""
    whole = True

    def __init__(self, hud, core, screen, night):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Bebop file ball")
        self.hud, self.box, self.night, self.back, self.top, self.seen = hud, core, night, None, True, True
        self.setGeometry(screen)
        core.floating = self
        core.setParent(self)
        core.setGeometry(self.rect())
        core.show()
        QShortcut(QKeySequence("Esc"), self, activated=self.close_card)

    def sky(self):
        """The picture behind the ball, drawn once."""
        if not self.back:
            self.back = self.night(self.width(), self.height(), self.devicePixelRatioF())
        return self.back

    def resizeEvent(self, e):
        self.back = None
        self.box.setGeometry(self.rect())

    def moveEvent(self, e):
        self.hud.front.check()

    def look_around(self):
        """Is any of it in sight? Behind an opened file it isn't drawn."""
        self.seen = pc.in_sight(self.winId())
        return self.seen

    def in_view(self):
        """Is it what the user looks at now? After he opened something, that can be in front of it."""
        if self.top or not actions.WIN:
            return self.top
        if self.hud.front.on_tablet(self):    # always in sight there, so that doesn't tell what he's busy with
            return False
        at, ratio = self.rect().center(), self.devicePixelRatioF()
        return pc.on_top(int(self.winId()), round(at.x() * ratio), round(at.y() * ratio))

    def in_front(self, on):
        """Above all windows, or not any more, so that a file or game he opened from the ball can be seen."""
        self.top = on
        if on:
            self.hud.front.guests = []
        if on or not self.hud.front.on_tablet(self):    # on the tablet it stays, since what he opened is on another screen
            pc.keep_on_top(self.winId(), on)
        if on:
            self.raise_()

    def go(self, screen):
        """To another screen, also one with letters of another size."""
        self.back, self.box.mid = None, None
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.box.setGeometry(self.rect())
        QTimer.singleShot(200, lambda: self.settle(screen))

    def settle(self, screen):    # Windows may have changed its size on the way
        if self.isVisible() and self.geometry() != screen.geometry():
            self.setGeometry(screen.geometry())
        self.back = None

    def close_card(self):
        self.hud.close_ball()

    def closeEvent(self, e):    # Alt+F4
        e.ignore()
        self.hud.close_ball()

    # it can't be dragged
    def hold(self, at): pass
    def drag_to(self, at): pass
    def let_go(self): pass


def said_box(ui):
    """A box with an answer of his in it. ui is bebop_hud."""
    class Said(ui.Panel):
        words, at = "", ""
        WRAP = int(Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop)

        def build(self):
            self.px = 16

        def put(self, title, words):
            self.title, self.words, self.at, self.px = title, words, time.strftime("%H:%M"), 16
            while True:
                tall = ui.QFontMetricsF(ui.font(self.px)).boundingRect(QRectF(0, 0, 388, 9999), self.WRAP, words).height()
                if tall <= 440 or self.px <= 12:
                    return 420, int(min(tall, 440)) + 84
                self.px -= 1

        def tick(self): pass

        def draw(self, p, r):
            p.setFont(ui.font(self.px)); p.setPen(ui.INK)
            p.drawText(r.adjusted(0, 0, 0, -16), self.WRAP, self.words)
            ui.text(p, QRectF(r.x(), r.bottom() - 12, r.width(), 18), f"From {self.at}", 12, ui.DIM)
            if not self.still:
                self.hud.copy_buttons(self, p, ui)

        def as_text(self):
            return f"{self.title}\n{self.words}"
    return Said


class Floats:
    """The part of the window that has to do with the floating cards. bebop_hud.Hud is built on this."""

    def floats_ready(self, ui, kinds, at):
        self.floats, self.float_kinds, self.float_at, self.Said = [], kinds, {k: v for k, v in at.items() if isinstance(v, list) and len(v) == 2 and all(isinstance(n, int) for n in v)}, said_box(ui)
        self.Topic = tellme.card_box(ui)
        self.ball_card, self.ball_was, self.night, self.new_core = None, (True, False), ui.night, kinds["core"]
        self.float_it = None, 0.0    # the card that "it" means, and since when

    all_boxes = property(lambda s: s.panels + [f.box for f in s.floats])

    def floating(self, kind):
        return next((f for f in self.floats if f.kind == kind), None)

    def about_floats(self, line):
        """True if this was about the floating cards, and is taken care of. What he's doing goes on."""
        ball = ball_ask(line, bool(self.ball_card), bool(self.ball_card and self.ball_card.in_view()))
        if ball and not self.playing:
            if self.task:
                self.stop(quiet=True)
            self.answer_now(self.open_ball() if ball == "show" else self.close_ball() or "Okay.")
            return True
        look = re.fullmatch(r"(?:(?:swap|switch|change|go|turn|show|make)(?: me)?(?: it)?(?: back)?(?: (?:to|into))?(?: the)? )?(stars?|constellations?|neurons?|all (?:the |my )?files)(?: (?:look|view|mode))?", actions.plain(tidy(line)))
        if look and self.ball_card and self.ball_card.in_view() and not self.playing:    # a bare "stars" can only be the ball's look now
            self.set_look({"n": "neurons", "a": "all"}.get(look[1][0], "stars"))
            self.answer_now({"stars": "Your files are constellations now.", "neurons": "Your files are neurons now.", "all": "Here are all the files."}[self.look])
            return True
        said = self.copy_by_voice(line) or self.move_floating(line)
        if said:
            self.answer_now(said)
            return True
        ask = wants(line)
        if ask == ("hide", "all") and self.ball_card:
            self.close_ball()
            if not self.floats:
                self.answer_now("Okay.")
                return True
        if not ask:
            return False
        if ask[0] == "show":
            for kind in ask[1]:
                self.show_float(kind)
            self.answer_now("Gmail isn't connected yet, so I can't count your mails. Click Connect on the card." if ask[1] == ["mail"] and not A.DATA["mail"] else "It's on your screen." if len(ask[1]) == 1 else "They're on your screen.")
            return True
        gone = self.floats[:] if ask[1] == "all" else self.floats[-1:] if ask[1] == "last" else [f for f in self.floats if f.kind in ask[1]]
        if not gone:    # maybe he means something else, like a chart that Bebop drew
            return False
        for f in gone:
            self.drop_float(f)
        if ask[1] == "all" and self.ink.cards:
            self.ink.clear()
        self.answer_now("Okay.")
        return True

    # ---- to the clipboard
    def copy_buttons(self, box, p, ui):
        """Two small buttons at the bottom right of a card. The one he clicked says Copied for a moment."""
        x = box.width() - 14
        for how, wide in (("text", 78), ("picture", 96)):
            x -= wide
            r = QRectF(x, box.height() - 32, wide - 6, 24)
            done = getattr(box, "copied", ("", 0.0))
            box.button(p, r, "Copied" if done[0] == how and time.monotonic() - done[1] < 1.5 else f"Copy {how}", lambda how=how: self.copy_card(box.floating, how), px=12)

    def copy_card(self, f, how):
        """Puts a card on the clipboard. Twice as sharp as on the screen, so its small letters stay readable in a chat."""
        box, board = f.box, QGuiApplication.clipboard()
        if how == "text":
            board.setText(box.as_text())
        else:
            pic = QPixmap(f.size() * 2)
            pic.setDevicePixelRatio(2)
            pic.fill(QColor(4, 16, 29))    # no see-through corners: some programs make them black
            box.still = True
            try:
                f.render(pic)
            finally:
                box.still = False
            board.setPixmap(pic)
        box.copied = how, time.monotonic()
        box.update()
        QTimer.singleShot(1600, box, box.update)
        self.note(f"Copied a card as {'text' if how == 'text' else 'a picture'}")

    def copy_by_voice(self, line):
        """Copies the card he means, or the newest one. Returns what to say, or "" if it's about something else."""
        ask = copy_ask(line)
        if not ask:
            return ""
        how, name = ask
        title = lambda c: (c.box.title if c in self.floats else c.spec["title"]).lower()
        cards = self.floats + self.ink.cards    # his floating ones, and the charts and drawings
        if name:
            kind = box_of(name)
            cards = [c for c in cards if name == title(c) or len(name) > 3 and name in title(c) or c in self.floats and kind and c.kind == kind]
            if not cards:
                return ""
        if not cards:
            return "There's no card open that I could copy."
        last, since = self.float_it
        c = max(cards, key=lambda c: since if c is last else getattr(c, "born", 0.0))
        if how == "text":
            words = (c.box.as_text() if hasattr(c.box, "as_text") else "") if c in self.floats else c.words()
            if not words:
                how, only = "picture", True
            else:
                only = False
                if c not in self.floats:
                    QGuiApplication.clipboard().setText(words)
                    return "I copied the text. Paste it with Ctrl+V."
        else:
            only = False
        self.copy_card(c, how) if c in self.floats else c.copy()
        return "I copied the text. Paste it with Ctrl+V." if how == "text" else ("That one has no text I can copy, so I" if only else "I") + " copied it as a picture. Paste it with Ctrl+V."

    # ---- to another place or screen
    def screens_here(self):
        """The screens in the user's order: [{id, name, area, main}]. id is the screen as Qt knows it."""
        found = QGuiApplication.screens()
        try:
            real = pc.PC().screens() if actions.WIN else []
        except (OSError, AttributeError):
            real = []
        if not real:
            return places.number([{"id": s, "name": s.name(), "area": s.geometry().getRect(), "main": s == QGuiApplication.primaryScreen()} for s in found])
        same = lambda r: next((s for s in found if (s.geometry().x(), s.geometry().y()) == tuple(r["area"][:2])), None)    # Windows and Qt share only the top left corner
        return [{**r, "id": same(r)} for r in places.number(real) if same(r)]

    def move_floating(self, line):
        """Moves the ball or a card if that's what he means. Returns what to say, or "" if it's about something else."""
        ask = move_ask(line)
        if not ask:
            return ""
        what, which, (side, level) = ask
        if which and re.fullmatch(HIMSELF, what):
            return self.move_himself(which, Qt.WindowFullScreen if re.search(r"\bfull", line, re.I) else Qt.WindowMaximized if re.search(r"\bmaximi", line, re.I) else None)
        it, ball = not what or bool(re.fullmatch(IT, what)), self.ball_card
        if re.fullmatch(BALL, what) or it and ball and ball.in_view():
            if self.playing:
                return ""
            screens = self.screens_here()
            if not ball:
                self.open_ball()
                ball = self.ball_card
            now = ball.screen()
            to = places.find_screen(which or side or level, screens, now)    # it fills the screen, so "to the right" is the right screen
            if not to:
                return places.NO_TABLET if which == "tablet" else "I only see one screen." if len(screens) < 2 else f"I don't see a {which or side or level} screen."
            ball.in_front(True)
            if to["id"] != now:
                ball.go(to["id"])
                self.look_around()
            self.keep_spot(ball)
            return f"The file ball is on {places.call_screen(to, screens)}."
        f, since = self.float_it
        if it:
            f = f if f in self.floats and time.monotonic() - since < 300 else None
        else:
            title = next((x for x in self.floats if x.box.title and re.fullmatch(rf"(?:the |my )?{re.escape(x.box.title.lower())}(?: {BOX})?", what)), None)
            kind = box_of(what)
            f = title or self.floating(kind) if kind or title else None
            if not f and kind and re.match(r"show\b", actions.plain(line)):    # "show me my timers on the left screen"
                f = self.show_float(kind)
        if not f:
            return ""
        screens = self.screens_here()
        now = QGuiApplication.screenAt(f.geometry().center()) or f.screen()
        to = places.find_screen(which, screens, now) if which else next((s for s in screens if s["id"] == now), None)
        if not to:
            return places.NO_TABLET if which == "tablet" else "I only see one screen." if len(screens) < 2 else f"I don't see a {which} screen."
        old, new, gap = now.availableGeometry(), to["id"].availableGeometry(), 14
        far = lambda at, a, size, wide: (at - a) / max(1, size - wide)    # the same place on the other screen, if he names none
        x = {"left": 0, "middle": .5, "right": 1}[side] if side else .5 if level and not which else far(f.x(), old.x(), old.width(), f.width())
        y = {"top": 0, "bottom": 1}[level] if level else .5 if side == "middle" else far(f.y(), old.y(), old.height(), f.height())
        put = lambda k, a, size, wide: round(a + gap + max(0.0, min(1.0, k)) * max(0, size - wide - 2 * gap))
        f.move(put(x, new.x(), new.width(), f.width()), put(y, new.y(), new.height(), f.height()))
        f.raise_()
        self.keep_spot(f)
        return "I moved it." if not which else f"It's on {places.call_screen(to, screens)}."

    def move_himself(self, which, size=None):
        """His own window to another screen, as it is: a maximized one stays maximized. Says where it really is afterwards."""
        screens, now = self.screens_here(), QGuiApplication.screenAt(self.frameGeometry().center()) or self.screen()
        to = places.find_screen(which, screens, now)
        if not to:
            return places.NO_TABLET if which == "tablet" else "I only see one screen." if len(screens) < 2 else f"I don't see a {which} screen."
        big = self.windowState() & (Qt.WindowMaximized | Qt.WindowFullScreen)
        big = big | size if size == Qt.WindowFullScreen else size or big
        self.showNormal()
        if to["id"] != now:
            old, new, frame = now.availableGeometry(), to["id"].availableGeometry(), self.frameGeometry()
            x, y, w, h = places.moved(frame.getRect(), old.getRect(), new.getRect())
            edge_w, edge_h = frame.width() - self.width(), frame.height() - self.height()
            self.setScreen(to["id"])
            self.move(x, y)
            self.resize(w - edge_w, h - edge_h)
        if big:
            self.setWindowState(big)
        self.raise_()
        self.activateWindow()
        self.him_at = time.time()    # "full screen" right after this means him
        x, y, w, h = pc.PC().seen(int(self.winId())) if actions.WIN else self.frameGeometry().getRect()
        a, b, c, d = to["area"]
        there = a <= x + w / 2 < a + c and b <= y + h / 2 < b + d
        return f"I'm on {places.call_screen(to, screens)}." if there else "Windows didn't let me move my window."

    def keep_spot(self, f):
        """He put it there, so it opens there the next time, and "it" means this one."""
        self.float_at["ball" if f is self.ball_card else self.spot_name(f.kind, f)] = [f.x(), f.y()]
        self.float_it = f, time.monotonic()
        self.save_soon.start(800)

    def show_float(self, kind, words=None):
        """Puts a box on the screen. With words it's a card with an answer, and kind is its title."""
        old = self.floating(kind)
        if old and words is None:
            old.raise_()
            self.float_it = old, time.monotonic()
            return old
        if old:
            self.drop_float(old)
        while len(self.floats) >= MOST:
            self.drop_float(self.floats[0])
        box = (self.Topic if isinstance(words, dict) else self.Said if words is not None else self.float_kinds[kind])(self, [kind, 0, 0, 1, 1, len(self.floats) % 6])
        size = box.put(kind, words) if words is not None else SIZE.get(kind, (430, 240))
        f = Float(self, kind, box, size)
        f.move(self.float_spot(kind, f))
        self.floats.append(f)
        self.float_it = f, time.monotonic()
        if kind == "mail":
            self.mail_at = 0.0
            self.count_mail()
        f.show()
        f.raise_()
        pc.hide_from_pictures(f.winId())
        return f

    # ---- the file ball over the whole screen
    def open_ball(self):
        """Opens the ball's card and turns hand control on. Returns what to say."""
        if self.editing:
            self.toggle_edit()
        if not self.ball_card:
            self.ball_was = self.files, bool(self.eye)    # how it goes back afterwards
            core = next((p for p in self.panels if p.kind == "core"), None)
            if not core:    # he took it out of his layout, so this one is only for the card
                core = self.new_core(self, ["core", 0, 0, 1, 1, 0])
                core.guest = True
                self.panels.append(core)
            core.grab, core.mid = None, None
            if not self.files:
                self.set_files(True)
            at = self.float_at.get("ball")    # the screen he put it on the last time, or else the one with the mouse
            on = (QGuiApplication.screenAt(QPoint(*at)) if at else None) or QGuiApplication.screenAt(ink.Ink.screen_at().center()) or QGuiApplication.primaryScreen()
            self.ball_card = BallCard(self, core, on.geometry(), self.night)
            self.ball_card.show()
            pc.hide_from_pictures(self.ball_card.winId())    # the names of his files stay out of the pictures for the models
        self.ball_card.in_front(True)
        self.ball_card.activateWindow()    # for Esc and the search box, and so that what he opens from the ball may come in front
        if actions.WIN:
            try:
                pc.PC().focus(int(self.ball_card.winId()))
            except (OSError, AttributeError):
                pass
        for f in self.floats:
            f.raise_()
        self.look_around()
        said = "" if self.eye else self.set_hands(True)
        return "Here's your file ball, and hand control is on." if self.eye else f"Here's your file ball. {said}"

    def close_ball(self):
        """Puts the ball back into his window. The camera goes off again, unless it was on before."""
        card, self.ball_card = self.ball_card, None
        if not card:
            return
        core = card.box
        card.hide()
        core.floating, core.grab, core.mid = None, None, None
        if getattr(core, "guest", False):
            if self.eye:
                self.set_hands(False)
            self.panels.remove(core)
        else:
            core.setParent(self)
            self.arrange()
            core.setVisible(not self.page)
        card.deleteLater()
        files, eye = self.ball_was
        if self.eye and not eye:
            self.set_hands(False)
        if self.files and not files:
            self.set_files(False)
        self.look_around()
        self.update()

    def ball_steps_back(self):
        """Something may open now, and that has to come in front of the ball. The ball is there again when the user closes it."""
        if self.ball_card and self.ball_card.top:
            self.ball_card.in_front(False)

    def spot_name(self, kind, f):
        """All cards about a topic share one place."""
        return "topic" if isinstance(f.box, self.Topic) else kind

    def float_spot(self, kind, f):
        """Where he left this card the last time, or else a free place on the right of the screen with the mouse."""
        at = self.float_at.get(self.spot_name(kind, f))
        if at and any(s.availableGeometry().contains(QRect(QPoint(*at), f.size()).center()) for s in QGuiApplication.screens()):
            return QPoint(*at)
        g, gap = ink.Ink.screen_at(), 14
        taken = [x.geometry() for x in self.floats]
        x = g.right() - f.width() - gap
        while x >= g.left():
            y, lefts = g.top() + gap, []
            while y + f.height() <= g.bottom():
                q = QRect(QPoint(x, y), f.size())
                hit = next((t for t in taken if t.intersects(q)), None)
                if not hit:
                    return q.topLeft()
                y = hit.bottom() + gap
                lefts.append(hit.left())
            if not lefts:
                break
            x = max(lefts) - f.width() - gap    # just past the nearest card in the way
        n = len(self.floats)
        return QPoint(g.left() + 40 + 30 * n, g.top() + 40 + 30 * n)    # it's full, so on top of the others

    def drop_float(self, f):
        if self.tour and self.tour[1] is f.box:    # he stops reading from a card that's gone
            self.tour = None
            self.ears.tell(do="hush")
        if f in self.floats:
            self.floats.remove(f)
        f.hide()
        f.deleteLater()

    def tick_floats(self):
        for f in self.floats:
            if f.kind in LIVE or self.ticks % 3 == 0:
                f.box.tick()
