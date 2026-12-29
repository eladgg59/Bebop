"""Hands in the air for the file ball.

Started by itself ("python airhands.py", with the hand test's own Python) it watches the camera and writes one line for each picture: where the hands are and if they pinch.
Imported by Bebop it starts that helper (Eye) and turns the lines into moves (Moves). Pictures never leave the helper: they are looked at and forgotten, only points come out.
"""
import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).parent
TEST = HERE / "hand test"
PYTHON = TEST / "env" / "Scripts" / "python.exe"
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
         (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17), (17, 18), (18, 19), (19, 20)]


# ---------------------------------------------------------------- the helper, with the camera
def watch():
    sys.path[0] = str(TEST)    # not Bebop's folder: its hands.py is something else
    import tracker
    lock = threading.Lock()

    def out(**line):
        """Ends the helper, and with it the camera, as soon as nobody listens any more."""
        try:
            with lock:
                sys.stdout.write(json.dumps(line) + "\n")
                sys.stdout.flush()
        except (OSError, ValueError):
            os._exit(0)

    def show(_, hands, facts):
        out(t=round(time.perf_counter(), 4), fps=round(facts["fps"], 1),
            hands=[{"id": h.ident, "x": round(h.x, 4), "y": round(h.y, 4), "pinch": h.pinch, "points": [[round(x, 3), round(y, 3)] for x, y in h.points]} for h in hands])
    t = tracker.Tracker(show, lambda text: out(say=text), lambda text: out(log=text))
    t.start()
    while t.is_alive():    # no reading from Bebop here: a thread that waits for input can freeze Python on Windows
        t.join(1)
        out(alive=True)


# ---------------------------------------------------------------- Bebop's side
class Eye:
    """The helper while hand control is on. got(line) is called on its own thread, and got({"over": why}) once if it ends by itself."""

    def __init__(self, got, command=None):
        self.got, self.over = got, False
        self.proc = subprocess.Popen(command or [str(PYTHON), "-u", str(HERE / "airhands.py")], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, encoding="utf-8",
                                     stderr=open(HERE / "hands error.txt", "w", encoding="utf-8"), creationflags=0x08000000 if sys.platform == "win32" else 0)
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        with self.proc.stdout as lines:    # closed at the end: a venv's python.exe on Windows only starts the real one, which ends when it can't write any more
            for line in lines:
                if self.over:
                    return
                try:
                    got = json.loads(line)
                except ValueError:
                    continue
                if isinstance(got, dict):
                    self.got(got)
        if not self.over:
            self.got({"over": f"code {self.proc.wait() & 0xFFFFFFFF:#x}"})

    def close(self):
        """The camera goes off with the helper."""
        self.over = True
        try:
            self.proc.kill()
            self.proc.wait(3)
        except (OSError, subprocess.SubprocessError):
            pass


TAP, AGAIN = 1.2, 1.6    # seconds: a longer pinch isn't a tap, and a second tap within this time opens. Both are long, so they also work with few pictures a second


class Moves:
    """Turns hands into moves for the ball. No drawing and no files here, so it can be tested alone.

    update() gives a list of: ("turn", dx, dy), ("throw", dx, dy) in points for 1/30 s, ("zoom", factor), ("tap", x, y, twice), ("scroll", dy).
    """

    def __init__(self):
        self.hands, self.apart, self.last = {}, None, None
        self.taps = self.pinches = self.opens = 0

    def clear(self):
        self.hands, self.apart, self.last = {}, None, None

    @property
    def holding(self):
        return any(h["on"] for h in self.hands.values())

    def update(self, seen, now, wide, scrolls=lambda x, y: False):
        """seen: list of (ident, x, y, pinching) in points of the panel, which is wide points wide. scrolls: is this spot on the list beside the ball."""
        out, here = [], {i for i, *_ in seen}
        slop = max(24, wide * .03)
        self.hands = {i: h for i, h in self.hands.items() if i in here}    # a hand that left lets go, without a tap
        for i, x, y, pinch in seen:
            h = self.hands.get(i)
            if h is None:    # one that comes in already closed has to open first
                self.hands[i] = {"on": False, "spent": pinch, "aim": (x, y), "at": (x, y), "t": now, "speed": (0.0, 0.0)}
                continue
            if not pinch:
                if h["on"] and not h["spent"] and not h["both"]:
                    if h["drag"]:
                        if not h["list"] and now - h["moved"] < .3:
                            out.append(("throw", *h["speed"]))
                    elif now - h["since"] <= TAP + .1:
                        ax, ay = h["start"]
                        twice = bool(self.last and h["since"] - self.last[2] <= AGAIN and math.dist(self.last[:2], (ax, ay)) < wide * .14)
                        self.last = None if twice else (ax, ay, now)
                        self.taps += 1
                        out.append(("tap", ax, ay, twice))
                h.update(on=False, spent=False, aim=(x, y))
            elif not h["on"]:
                if not h["spent"]:
                    self.pinches += 1
                    near = math.dist(h["aim"], (x, y)) < wide * .08    # closing the fingers moves them a bit, so the spot from just before counts
                    h.update(on=True, start=h["aim"] if near else (x, y), since=now, drag=False, both=False, moved=now, speed=(0.0, 0.0), list=scrolls(*h["aim"]))
            h["was"], h["at"], h["before"], h["t"] = h["at"], (x, y), h["t"], now
        held = [h for h in self.hands.values() if h["on"] and not h["spent"]]
        if len(held) == 2:
            d = max(60, math.dist(held[0]["at"], held[1]["at"]))
            if self.apart:
                out.append(("zoom", d / self.apart))
            self.apart = d
            held[0]["both"] = held[1]["both"] = True    # letting go is no tap then
            return out
        if self.apart:    # after a zoom the other hand has to open too, so the ball doesn't jump
            self.apart = None
            for h in held:
                h["spent"] = True
            return out
        for h in held:
            if h["since"] == now:
                h["from"] = h["at"]
                continue
            if not h["drag"] and math.dist(h["at"], h.get("from", h["start"])) > slop * (1.8 if now - h["since"] < .35 else 1):    # a quick pinch shakes more. On 26 December only 7 of his 92 counted as quick
                h["drag"] = True    # the way up to here isn't made up for, that would be a jump
                continue
            if h["drag"]:
                dx, dy = h["at"][0] - h["was"][0], h["at"][1] - h["was"][1]
                if h["list"]:
                    out.append(("scroll", dy))
                    continue
                k = min(1, 1 / 30 / max(now - h["before"], 1e-3))
                h["speed"] = tuple(a * .5 + b * k * .5 for a, b in zip(h["speed"], (dx, dy)))
                if abs(dx) + abs(dy) > 1:
                    h["moved"] = now
                out.append(("turn", dx, dy))
        return out


if __name__ == "__main__":
    watch()
