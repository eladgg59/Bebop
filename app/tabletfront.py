"""Keeps Bebop's window in front while it's on the user's tablet, also while he works on the other screens. On those everything stays as it was.

It never takes the keyboard. Three things let other windows come in front of him there: The user asked to put one on the tablet (a guest),
Bebop himself has to look at or click something on the tablet (then he's back when that task is over), or the user minimizes him.
Hud calls check() when the window moves or changes, and once a second."""
import time

import actions
import pc


class Front:
    def __init__(self, hud):
        self.hud, self._pc = hud, None
        self.here = {}    # his windows on the tablet: {window: (left, top, right, bottom)}
        self.pinned = set()
        self.guests = []    # the windows that the user wanted there
        self.aside = self.peeking = False
        pc.MAKE_ROOM = self.make_room

    @property
    def pc(self):
        if self._pc is None:
            self._pc = pc.PC()
        return self._pc

    def on_tablet(self, win):
        """Is most of this window of Bebop's on the tablet now?"""
        if not actions.WIN or not win or not win.isVisible() or win.isMinimized():
            return False
        try:
            return self.pc.on_tablet(int(win.winId()))
        except (OSError, AttributeError):
            return False

    def check(self):
        """Pins or unpins, whatever is right now. Only on the window's own thread."""
        ball = self.hud.ball_card
        mine = {int(w.winId()): w for w in (self.hud, ball) if self.on_tablet(w)}
        if not mine and not self.pinned:
            self.here, self.guests, self.aside = {}, [], False
            return
        boxes = {}
        for h in mine:
            x, y, w, t = self.pc.seen(h)
            boxes[h] = x, y, x + w, y + t
        self.here = boxes
        had = self.guests
        self.guests = [g for g in had if self.pc.u.IsWindow(g) and self.pc.size(g) != "minimized" and self.pc.on_tablet(g)] if mine else []
        if self.aside and not self.hud.task:
            self.aside = False
            for h in mine if self.guests else ():
                self.behind(h)
        want = set() if self.guests or self.aside else set(mine)
        for h in self.pinned - want:
            if h in mine:
                self.behind(h)
            elif ball and h == int(ball.winId()):
                pc.keep_on_top(h, ball.top)
            elif h == int(self.hud.winId()):
                self.off_the_tablet(h)
        new = [h for h in mine if h in want and (h not in self.pinned or not pc.is_on_top(h))]
        self.pinned = want
        for h in new:
            pc.keep_on_top(h, True)
        if new:
            self.cards_up()

    def cards_up(self):
        """The ball and the small cards stay above his big window."""
        ball = self.hud.ball_card
        if ball and int(ball.winId()) in self.pinned:
            pc.keep_on_top(int(ball.winId()), True)
        for f in self.hud.floats:
            pc.keep_on_top(int(f.winId()), True)

    def behind(self, h):
        """Off the top: behind the guests, or behind everything while he works there himself."""
        pc.keep_on_top(h, False)
        last = [i["id"] for i in self.pc.windows() if i["id"] in self.guests]
        pc.put_behind(h, None if self.aside or not last else last[-1])

    def off_the_tablet(self, h):
        """Back on a normal screen he's a normal window. If the tablet was unplugged, he must not land in front of a game."""
        pc.keep_on_top(h, False)
        now = self.pc.front()["id"]
        if now and now != h and not pc.is_on_top(now):
            pc.put_behind(h, now)

    def active(self):
        """The user clicked Bebop or asked for him, so he's in front of the guests again."""
        self.guests = []
        self.check()
        if self.pinned:
            self.cards_up()

    def invite(self, win):
        """The user wants this window on the tablet, so it has to be seen."""
        if self.here and win not in self.guests and self.pc.on_tablet(win):
            self.guests.append(win)
            self.check()

    def back_up(self):
        """After "show me the desktop", which puts every window down."""
        if self.hud.isMinimized():
            h, now = int(self.hud.winId()), self.pc.front()["id"]
            pc.show_quietly(h)
            if now != h and self.pc.front()["id"] == h:    # Windows gives a maximized window the keyboard anyway, so it goes back
                self.pc.u.SetForegroundWindow(now or self.pc.u.GetShellWindow())
        self.check()

    # ---- from the thread of a task
    def hand_over(self):
        """Keys must never go to Bebop himself. On the other screens he goes down for that, and Windows picks the next window. Here he stays, so this does it."""
        if self.here and self.pc.front()["id"] in self.here:
            win = next((i for i in self.pc.windows() if self.pc.size(i["id"]) != "minimized"), None)
            if win:
                self.pc.focus(win["id"])
            else:
                self.pc.u.SetForegroundWindow(self.pc.u.GetShellWindow())
            return True
        return False

    def make_room(self, left, top, right, bottom):
        """pc.py asks this before it takes a picture of a part of the screen or clicks there. True if he was over that part."""
        if not any(l < right and left < r and t < bottom and top < b for l, t, r, b in list(self.here.values())):
            return False
        if self.aside:
            return True
        if self.peeking:    # only a short look: he's left out of the picture, and peek ends that
            pc.hide_from_pictures(int(self.hud.winId()))
        else:
            self.aside = True
            for h in list(self.here):
                self.behind(h)
        time.sleep(.15)
        return True
