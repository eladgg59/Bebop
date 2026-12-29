"""Bebop plays chess against the bots on chess.com, in the user's own browser, only by looking and clicking.

He finds the board by its pattern of squares, so its size and colors don't matter. Every bot can bring pieces of its own, so he learns how the pieces look
at the start of a game, where he knows what stands where, and keeps that in "playing/chess pieces". The moves come from chessbrain.py on this PC. The local model only talks.

Only games against bots. Chess.com allows any help there, but against people the same thing is cheating and gets the account closed. So he checks that the page is
the one with the bots before he starts, and again whenever the page changes. He never resigns, never writes in a chat (his trash talk is only out loud on this PC, see chesstalk.py), and never touches anything but the board and Start, Play and Rematch."""
import importlib
import json
import random
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import actions
import btd6
import chessfriends
import chesstalk
import devtycoon
import eyes
import pc as pclib
import playany

HERE = Path(__file__).parent
PAGE = "https://www.chess.com/play/computer"
BOTS = re.compile(r"chess\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?(?:play/computer|game/computer|play/bots)\b", re.I)
SITE = re.compile(r"\bchess\.com\b", re.I)
SEARCHES = re.compile(r"[-–—] (?:Google|YouTube|Bing|Reddit)\b(?! Chrome)|\bGoogle Search\b", re.I)
PART = "chess==2.1.0"    # the rules of chess, 0.2 MB from pypi.org
LICHESS = "I don't click around on Lichess, I play there from my own account. Say \"turn on chess with friends\", then your friend challenges me."
TALK = 18    # seconds between two lines of trash talk
SECONDS = 3.0    # how long he thinks about a move
N = 40    # every square is looked at with this many pixels
KINDS = "PNBRQKpnbrqk"
WORTH = {1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 0}
OVER = re.compile(r"(?:won|win|\bdraw|drawn|stalemate|checkmate)\b.{0,3}$|\bby ?(?:resignation|checkmate|stalemate|repetition|timeout|abandonment|agreement|insufficient material|50.move rule)\b|ניצח|תיקו|המשחק בוטל", re.I)


# ---- finding the board
def find_board(pic):
    """(left, top, size of a square) in pixels, or None. It looks for the spots where four squares meet: there the light and the dark sides are across from each other."""
    import cv2
    import numpy as np
    H, W = pic.shape[:2]
    k = min(1.0, 1300 / max(W, H))
    small = cv2.resize(pic, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else pic
    a = cv2.boxFilter(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), cv2.CV_32F, (5, 5))
    d = 7
    lt, rt, lb, rb = a[:-2 * d, :-2 * d], a[:-2 * d, 2 * d:], a[2 * d:, :-2 * d], a[2 * d:, 2 * d:]
    one = np.minimum(lt, rb) - np.maximum(rt, lb)
    two = np.minimum(rt, lb) - np.maximum(lt, rb)
    best = None
    one[one < 12], two[two < 12] = 0, 0    # half of the corners look one way and half the other
    one, two = cv2.GaussianBlur(one, (0, 0), 4), cv2.GaussianBlur(two, (0, 0), 4)    # the answer is flat around a corner, this gives it one peak in the middle
    both = np.maximum(one, two)
    top = (both > 3) & (both >= cv2.dilate(both, np.ones((9, 9), np.uint8)))
    ys, xs = top.nonzero()
    if len(xs) < 20:
        return None
    order = both[ys, xs].argsort()[::-1][:400]
    pts = np.stack([xs[order] + d, ys[order] + d], 1).astype(np.float32)
    kind = one[ys[order], xs[order]] > two[ys[order], xs[order]]
    have = np.zeros((small.shape[0] + 8, small.shape[1] + 8), np.int8)    # 1 or 2 near a corner of that kind
    for (x, y), t in zip(pts.astype(int), kind):
        have[max(0, y - 2):y + 3, max(0, x - 2):x + 3] = 1 if t else 2
    steps = {}
    for i in range(len(pts)):    # neighbors in a row: their distance is the size of a square
        dx = pts[:, 0] - pts[i, 0]
        fits = (np.abs(pts[:, 1] - pts[i, 1]) <= 2) & (dx >= 18) & (dx <= 220) & (kind != kind[i])
        for v in dx[fits]:
            steps[int(round(v))] = steps.get(int(round(v)), 0) + 1
    sizes = sorted(steps, key=lambda s: -(steps[s] + steps.get(s - 1, 0) + steps.get(s + 1, 0)))[:12]
    grid = np.arange(7)
    for s0 in sizes:
        for s in (s0 - .5, s0, s0 + .5):
            for x, y in pts:
                for cx, cy in {(0, 0), (3, 3), (0, 3), (3, 0), (6, 2), (2, 6)}:    # this corner can be any of the 49, a few guesses are enough because every corner gets its turn
                    gx, gy = x - cx * s, y - cy * s
                    if gx - s < -3 or gy - s < -3 or gx + 7 * s > small.shape[1] + 3 or gy + 7 * s > small.shape[0] + 3:
                        continue
                    X, Y = np.round(gx + grid * s).astype(int), np.round(gy + grid * s).astype(int)
                    got = have[np.ix_(Y, X)]
                    odd = (grid[:, None] + grid[None, :]) % 2
                    n = max(int(((got == 1) & (odd == 0) | (got == 2) & (odd == 1)).sum()), int(((got == 2) & (odd == 0) | (got == 1) & (odd == 1)).sum()))
                    if best is None or n > best[0]:
                        best = n, gx, gy, s
        if best and best[0] >= 46:
            break
    if not best or best[0] < 24:
        return None
    _, gx, gy, s = best
    near = [(i, j, x, y) for x, y in pts for i, j in [(round((x - gx) / s), round((y - gy) / s))] if 0 <= i < 7 and 0 <= j < 7 and abs(gx + i * s - x) < 3 and abs(gy + j * s - y) < 3]
    if len(near) < 12:
        return None
    A = np.array([[i, 1] for i, *_ in near] + [[j, 1] for _, j, *_ in near], np.float32)
    m = np.zeros((len(near) * 2, 3), np.float32)    # one size for both directions, and a start for each
    m[:len(near), 0], m[:len(near), 1] = A[:len(near), 0], 1
    m[len(near):, 0], m[len(near):, 2] = A[len(near):, 0], 1
    (s, gx, gy), *_ = np.linalg.lstsq(m, np.array([x for *_, x, _ in near] + [y for *_, y in near], np.float32), rcond=None)
    s, gx, gy = s / k, (gx + .5) / k - .5, (gy + .5) / k - .5
    return float(gx - s), float(gy - s), float(s)


# ---- reading the pieces
def squares(pic, box):
    """The 64 squares as they are on the screen, row by row from the top: rows of N x N pixels."""
    import cv2
    import numpy as np
    x, y, s = box
    m = np.array([[N / s, 0, -x * N / s + (N / s - 1) / 2], [0, N / s, -y * N / s + (N / s - 1) / 2]], np.float64)
    if s > N * 1.6:    # made smaller in two steps, so thin lines don't flicker
        x0, y0 = max(0, int(x)), max(0, int(y))
        part = pic[y0:int(y + 8 * s) + 2, x0:int(x + 8 * s) + 2]
        k = N * 1.5 / s
        part = cv2.resize(part, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        x, y, s = (x - x0) * k, (y - y0) * k, s * k
        m = np.array([[N / s, 0, -x * N / s], [0, N / s, -y * N / s]], np.float64)
        pic = part
    flat = cv2.warpAffine(pic, m, (8 * N, 8 * N), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    return flat.reshape(8, N, 8, N, 3).transpose(0, 2, 1, 3, 4).reshape(64, N, N, 3)


def areas():
    """Which pixels of a square count: not the edge, and not the corners with the small letters and numbers."""
    import numpy as np
    use = np.zeros((N, N), bool)
    use[2:-2, 2:-2] = True
    use[:10, :9] = use[-10:, -9:] = False
    ring = np.zeros((N, N), bool)
    ring[1:-1, 1:-1] = True
    ring[5:-5, 5:-5] = False
    ring[:10, :9] = ring[-10:, -9:] = False
    return use, ring


def shade(i):
    return (i // 8 + i % 8) % 2


class Look:
    """How this board and these pieces look."""

    def __init__(self, empty, mask, color):
        self.empty, self.mask, self.color = empty, mask, color    # 2 squares, and for each of the 12 pieces where it is and its colors
        self.use, self.ring = areas()

    def score(self, sq):
        """(how badly each of the 12 pieces and "empty" fits each square, how much each square is lit up)"""
        import numpy as np
        bg = self.empty[[shade(i) for i in range(64)]]
        lit = np.median((sq - bg)[:, self.ring], axis=1)    # the last move and the picked piece are lit up: that color is taken out again
        flat = np.clip(bg + lit[:, None, None], 0, 255)
        out = np.empty((64, 13), np.float32)
        out[:, 12] = np.abs(sq - flat)[:, self.use].mean(axis=(1, 2))
        for p in range(12):
            m = self.mask[p][None, ..., None]
            out[:, p] = np.abs(sq - (flat * (1 - m) + self.color[p] * m))[:, self.use].mean(axis=(1, 2))
        return out, np.abs(lit).sum(axis=1)

    def save(self, file):
        import numpy as np
        np.savez_compressed(file, empty=self.empty.astype(np.uint8), mask=self.mask.astype(np.uint8), color=self.color.astype(np.uint8))

    @classmethod
    def load(cls, file):
        import numpy as np
        with np.load(file) as f:
            return cls(f["empty"].astype(np.float32), f["mask"].astype(np.float32), f["color"].astype(np.float32))


def busy(sq):
    """(which squares have a piece, how the empty squares look). Only right early in a game, when the middle is mostly empty."""
    import numpy as np
    use, ring = areas()
    empty = np.stack([np.median(sq[[i for i in range(16, 48) if shade(i) == c]], axis=0) for c in (0, 1)])
    bg = empty[[shade(i) for i in range(64)]]
    lit = np.median((sq - bg)[:, ring], axis=1)
    off = np.abs(sq - np.clip(bg + lit[:, None, None], 0, 255)).sum(axis=3)
    return (off[:, use] > 60).mean(axis=1) > .12, empty, off, lit


def learn(sq):
    """(Look, white is at the bottom, the position) at the start of a game or up to two moves later, or None."""
    import chess
    import cv2
    import numpy as np
    full, empty, off, _ = busy(sq)
    if full[:16].sum() + full[48:].sum() < 29 or full[16:48].sum() > 3:
        return None
    light = lambda rows: np.mean([sq[i][N // 4:-N // 8, N // 4:-N // 4].mean() for i in rows if full[i]])    # the squares under them are the same mix on both sides
    white = bool(light(range(48, 64)) > light(range(0, 16)))    # the lighter pieces are White's
    at = lambda s: (7 - (s >> 3)) * 8 + (s & 7) if white else (s >> 3) * 8 + 7 - (s & 7)
    want = {chess.square(*q) for q in [(i % 8, 7 - i // 8) if white else (7 - i % 8, i // 8) for i in range(64) if full[i]]}
    b, fits = chess.Board(), []
    if set(b.piece_map()) == want:
        fits.append(b.copy())
    else:
        for one in list(b.legal_moves):
            b.push(one)
            if set(b.piece_map()) == want:
                fits.append(b.copy())
            for two in list(b.legal_moves):
                b.push(two)
                if set(b.piece_map()) == want:
                    fits.append(b.copy())
                b.pop()
            b.pop()
    if not fits:
        return None
    b = min(fits, key=lambda x: len(x.move_stack))
    use, _ = areas()
    masks, colors = np.zeros((12, N, N), np.float32), np.zeros((12, N, N, 3), np.float32)
    bg = empty[[shade(i) for i in range(64)]]
    for p, letter in enumerate(KINDS):
        spots = [at(s) for s, q in b.piece_map().items() if q.symbol() == letter]
        plain = [i for i in spots if np.abs(np.median((sq[i] - bg[i])[areas()[1]], axis=0)).sum() < 20] or spots
        for c in (0, 1):    # a white piece on a light square only shows its outline, so both kinds of squares count, and outlines are filled
            far = [off[i] for i in plain if shade(i) == c]
            if far:
                lines = (np.min(far, axis=0) > 30).astype(np.uint8)
                lines[~use] = 0
                shapes, _ = cv2.findContours(lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                cv2.drawContours(lines, [s for s in shapes if cv2.contourArea(s) > 12], -1, 1, -1)
                masks[p] = np.maximum(masks[p], lines)
        colors[p] = np.median(sq[plain], axis=0)
    return Look(empty, masks, colors), white, b


# ---- the part that thinks
class Brain:
    """chessbrain.py as a program of its own, with a low priority."""

    def __init__(self):
        exe = Path(sys.executable)
        exe = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe
        self.p = subprocess.Popen([str(exe), "-B", str(HERE / "chessbrain.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))

    def ask(self, board, seconds, wait):
        out = []
        start = board.root().fen()

        def go():
            try:
                self.p.stdin.write(json.dumps({"start": start, "moves": [m.uci() for m in board.move_stack], "seconds": seconds}) + "\n")
                self.p.stdin.flush()
                out.append(json.loads(self.p.stdout.readline()))
            except (OSError, ValueError):
                out.append({"move": ""})
        t = threading.Thread(target=go, daemon=True)
        t.start()
        end = time.time() + seconds + 20
        while t.is_alive() and time.time() < end:
            wait(.05)
        return out[0] if out else {"move": ""}

    def close(self):
        try:
            self.p.kill()
        except OSError:
            pass


def rules():
    """Gets the rules of chess, once. Returns "" or what went wrong."""
    try:
        importlib.invalidate_caches()
        importlib.import_module("chess")
        return ""
    except ImportError:
        pass
    exe = Path(sys.executable)
    exe = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe
    try:
        p = subprocess.run([str(exe), "-m", "pip", "install", "--disable-pip-version-check", "--quiet", "--only-binary", ":all:", PART], capture_output=True, text=True, timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        importlib.invalidate_caches()
        importlib.import_module("chess")
        return ""
    except (OSError, ImportError, subprocess.SubprocessError) as e:
        return f"{type(e).__name__}: {e}"


class Chess(playany.Screen):
    def __init__(self, task):
        super().__init__(task)
        self.name, self.board, self.white, self.look, self.box = "Chess", None, True, None, None
        self.brain, self.title, self.odd, self.waited, self.tries, self.bot, self.score, self.strange = None, "", 0, time.time(), 0, "", 0, 0
        self.talk, self.before = chesstalk.Lines(chesstalk.VOICE), None    # before: how good his position was one move ago
        self.can_freeze = False    # never freezes the browser

    def freeze(self, on):
        pass

    # ---- trash talk
    def trash(self, kind, moment, piece="", always=False):
        """One line for the other side, about something that just happened. The model thinks of it on the side. If it can't, or says something dull, he takes a finished one."""
        if chessfriends.load().get("nice"):
            return
        if not always and time.time() - self.said < TALK or not self.talking.acquire(blocking=False):
            return
        self.said = time.time()

        def go():
            line = ""
            try:
                old = "\n".join("- " + x for x in list(self.lines)[-6:])
                own = playany.Local(self.task)
                own.about = chesstalk.roast()
                got = own(f"Your opponent is {self.bot or 'a chess bot'}, a computer player on chess.com. Right now: {moment}\nSay one line of trash talk to them, at most 16 words. Only use facts from above." + (f"\nYou already said these, so say something completely different:\n{old}" if old else ""),
                          None, {"line": {"type": "string", "say": "what you say"}}, 80, 1.0)
                line = " ".join(re.sub(r"[^\x20-\x7e]", "", str(got["line"]).replace("\u2019", "'").replace("\u2014", ", ")).split()).strip("\"' ")
                if not 3 < len(line) <= 160 or btd6.BLAND.search(line) or actions.not_english(line) or devtycoon.Player.heard(self, line):
                    line = ""
            except Exception:    # he was stopped, or the model is gone
                pass
            finally:
                if not self.halted and not self.done.is_set():
                    self.speak(line or self.talk.pick(kind, piece), True)
                self.talking.release()
        threading.Thread(target=go, daemon=True).start()

    # ---- the page
    def pages(self):
        return [w for w in self.pc.windows() if w["app"] in pclib.BROWSERS and SITE.search(w["title"]) and not SEARCHES.search(w["title"])]

    def address(self):
        """What stands in the browser's address bar, or "" if Windows can't tell."""
        try:
            u = self.pc.uia
            if not u:
                return ""
            found = u.ElementFromHandle(self.win).FindAll(4, u.CreatePropertyCondition(30003, 50004))
            for i in range(min(found.Length, 8)):
                v = found.GetElement(i).GetCurrentPropertyValue(30045)
                if isinstance(v, str) and re.match(r"(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)+(?:[/?#:]|$)", v.strip()):
                    return v.strip()
        except Exception as e:
            self.note(f"no address: {type(e).__name__}")
        return ""

    def with_bots(self, pic=None):
        """Is this really the page with the bots? "" means it can't be told."""
        at = self.address()
        if at:
            self.note(f"address: {at.split('?')[0][:80]}")
            return bool(BOTS.search(at))
        words = [w for w, *_ in self.words(eyes.pixels(self.shot()) if pic is None else pic)]
        if any(re.fullmatch(r"play ?bots|play ?the ?bots|שחק נגד .?בוטים.?", w.strip(), re.I) or BOTS.search(w.replace(" ", "")) for w in words):
            return True
        return False

    def open(self):
        if self.name == "Chess with you":
            raise playany.Quit("I can't play against you yet. I can play the bots on chess.com for you, just say \"play chess\".")
        playany.call("Chess")
        playany.TARGET.update(name="Chess", full="Chess")
        self.ui.step("Getting my chess things ready")
        if not eyes.here():
            self.ui.tell("I need a small part to see the board. That takes a minute or two, one time only.")
            if eyes.install(lambda: bool(self.halted) or self.task.stop_flag.is_set()):
                self.check()
                raise playany.Quit("I couldn't install the part that sees the board. Check your internet and tell me again.")
        wrong = rules()
        self.check()
        if wrong:
            self.note(f"rules: {wrong}")
            raise playany.Quit("I couldn't get the chess rules from the internet. Check your connection and tell me again.")
        self.remember()
        self.ui.screen_mode()
        self.go_there()
        self.title = self.title_now()
        self.brain = Brain()
        self.settle_mouse()
        threading.Thread(target=self.watch, daemon=True).start()

    def title_now(self):
        return next((w["title"] for w in self.pc.windows() if w["id"] == self.win), "")

    def go_there(self):
        """Brings the page with the bots to the front, or opens it."""
        top = next(iter(self.pc.windows()), {})
        if top.get("app") in pclib.BROWSERS and re.search(r"\blichess\b", top.get("title", ""), re.I) and not SEARCHES.search(top["title"]):
            raise playany.Quit(LICHESS)
        found = self.pages()
        if not found:    # maybe it's in a tab behind another one
            for w in [w for w in self.pc.windows() if w["app"] in pclib.BROWSERS]:
                tab = next((t for t in self.pc.tabs(w["id"]) if SITE.search(t["name"]) and not SEARCHES.search(t["name"])), None)
                if tab and self.pc.pick_tab(tab["e"]):
                    self.pause(.8)
                    found = self.pages()
                    break
        for w in found:
            self.take(w, "Chess")
            if not self.pc.focus(self.win):
                continue
            self.pause(.5)
            self.measure()
            if self.with_bots():
                return
            if re.search(r"/game/(?!computer)|/play/online|/live\b|/daily\b", self.address()):
                raise playany.Quit("That's a game against a real person. I won't play that one: chess.com counts it as cheating and closes your account, even between friends. Your friends can play me on Lichess: say \"turn on chess with friends\". And I play the bots here, just open Play Bots.")
        self.ui.step("Opening the bots on chess.com")
        actions.in_chrome(PAGE)
        end = time.time() + 25
        while time.time() < end:
            self.pause(1)
            for w in self.pages():
                self.take(w, "Chess")
                if self.pc.focus(self.win):
                    self.measure()
                    if self.with_bots():
                        self.pause(2)
                        return
        raise playany.Quit("I couldn't open the bots on chess.com. Open that page and tell me again.")

    # ---- looking
    def picture(self):
        """The page once the board stands still."""
        last, end = None, time.time() + 6
        while True:
            self.in_front()
            pic = eyes.pixels(self.shot())
            if self.box is None:
                return pic
            now = squares(pic, self.box)
            if last is not None and abs(now - last).mean(axis=(1, 2, 3)).max() < 1.5 or time.time() > end:
                return pic
            last = now
            self.pause(.18)

    def words(self, pic):
        """The words on the page and where they are. The browser knows them in every language (the user's chess.com is in Hebrew), reading the picture only works for English."""
        x, y, W, H = self.area
        try:
            got = [(t["name"], ((t["box"][0] + t["box"][2]) / 2 - x) / W, ((t["box"][1] + t["box"][3]) / 2 - y) / H, (t["box"][2] - t["box"][0]) / W, (t["box"][3] - t["box"][1]) / H)
                   for t in self.pc.page(self.win, buttons=True) if t["shown"] and t["name"]]
        except Exception as e:
            self.note(f"can't ask the browser: {type(e).__name__}")
            got = []
        return got if len(got) > 12 else eyes.read(pic)

    def press(self, spot, why):
        """A click at a spot of the window, from 0 to 1."""
        self.in_front()
        end = time.time() + 6
        while self.pc.window_at(*self.pixel(spot)) != self.win:    # Bebop's own bar or a message
            if time.time() > end:
                raise playany.Quit("Something covers the chess board. Move it away, then say \"go on\".")
            self.pause(.4)
        self.note(f"clicks {why}")
        self.to(spot)
        self.pause(.04)
        self.hold("left button", .05)
        self.pause(.06)

    def center(self, s):
        """The middle of a square, from 0 to 1 of the window."""
        x, y, z = self.box
        f, r = s & 7, s >> 3
        c, w = (f, 7 - r) if self.white else (7 - f, r)
        return (x + (c + .5) * z) / self.area[2], (y + (w + .5) * z) / self.area[3]

    # ---- what stands on the board
    def index(self, s):
        f, r = s & 7, s >> 3
        return (7 - r) * 8 + f if self.white else r * 8 + 7 - f

    def cost(self, fits, b):
        """How badly this position fits what he sees, for each square."""
        import numpy as np
        want = np.full(64, 12)
        for s, p in b.piece_map().items():
            want[self.index(s)] = KINDS.index(p.symbol())
        return fits[np.arange(64), want] - fits.min(axis=1)

    @staticmethod
    def alike(cost):
        return cost.max() < 4.5 and cost.sum() < 25

    def follow(self, fits):
        """The moves that lead from the position he knows to the one he sees: [] if nothing happened, None if no moves do."""
        if self.alike(self.cost(fits, self.board)):
            return []
        best = []
        for one in list(self.board.legal_moves):
            self.board.push(one)
            c = self.cost(fits, self.board)
            best.append((float(c.sum()), [one], self.alike(c)))
            if c.sum() < 260:    # the bot may have answered already
                for two in list(self.board.legal_moves):
                    self.board.push(two)
                    c = self.cost(fits, self.board)
                    best.append((float(c.sum()) + .01, [one, two], self.alike(c)))
                    self.board.pop()
            self.board.pop()
        best = sorted((x for x in best if x[2]), key=lambda x: x[0])
        return best[0][1] if best else None

    def read_board(self, fits, lit):
        """The position from the picture alone, for a game that is already going on. The side that moved last is the one whose piece stands on a lit square."""
        import chess
        import numpy as np
        b = chess.Board(None)
        for s in range(64):
            p = int(fits[self.index(s)].argmin())
            if p < 12:
                b.set_piece_at(s, chess.Piece.from_symbol(KINDS[p]))
        if len(b.pieces(6, True)) != 1 or len(b.pieces(6, False)) != 1 or (b.pawns & (chess.BB_RANK_1 | chess.BB_RANK_8)):
            return None
        bright = [s for s in chess.SQUARES if lit[self.index(s)] > 25]
        moved = [b.color_at(s) for s in bright if b.color_at(s) is not None]
        b.turn = not moved[0] if len(set(moved)) == 1 and len(moved) < len(bright) else self.white    # one lit square alone is only a piece that was picked
        rights = ""
        for side, king, rooks in ((True, chess.E1, ((chess.H1, "K"), (chess.A1, "Q"))), (False, chess.E8, ((chess.H8, "k"), (chess.A8, "q")))):
            if b.piece_at(king) == chess.Piece(6, side):
                rights += "".join(c for r, c in rooks if b.piece_at(r) == chess.Piece(4, side))
        b.set_castling_fen(rights or "-")
        if not b.is_valid():
            b.turn = not b.turn
            if not b.is_valid():
                return None
        return b

    def looks(self):
        folder = playany.FOLDER / "chess pieces"
        try:
            return sorted(folder.glob("*.npz"), key=lambda f: f.stat().st_mtime, reverse=True)
        except OSError:
            return []

    def keep_look(self):
        folder = playany.FOLDER / "chess pieces"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            self.look.save(folder / f"{int(time.time())}.npz")
            for old in self.looks()[12:]:
                old.unlink()
        except OSError:
            pass

    def begin(self, pic):
        """Finds the board, and out what is on it. False if there's no board in the picture."""
        self.box = find_board(pic)
        if not self.box:
            return False
        sq = squares(pic, self.box)
        got = learn(sq)
        if got:
            self.look, self.white, self.board = got
            self.keep_look()
            self.note(f"new game: I'm {'White' if self.white else 'Black'}, board at {[round(v) for v in self.box]}, moves so far {[m.uci() for m in self.board.move_stack]}")
            return True
        best = None
        for file in self.looks():    # a game that goes on: he needs pieces he has seen before
            try:
                look = Look.load(file)
            except Exception:
                continue
            fits, lit = look.score(sq)
            off = float(fits.min(axis=1).mean())
            if best is None or off < best[0]:
                best = off, look, fits, lit
        if best is None or best[0] > 9:
            self.note(f"unknown pieces, {best and round(best[0], 1)}")
            return None
        _, self.look, fits, lit = best
        import chess
        was = self.memory.get("fen", "")
        if was:    # the game from before the pause
            self.white, self.board = self.memory.get("white", True), chess.Board(was)
            moves = self.follow(fits)
            if moves is not None:
                for m in moves:
                    self.board.push(m)
                self.note("goes on with the game from before")
                return True
        for white in (True, False):
            self.white = white
            b = self.read_board(fits, lit)
            if b is None:
                continue
            king = b.king(white)
            pawns = [s >> 3 for s in b.pieces(1, white)]
            foes = [s >> 3 for s in b.pieces(1, not white)]
            down = (king >> 3 if white else 7 - (king >> 3))
            if sum(r if white else 7 - r for r in pawns) / max(1, len(pawns)) + down / 4 <= sum(7 - r if not white else r for r in foes) / max(1, len(foes)) + 1.5 or white is False:
                self.board = b
                break
        else:
            return None
        mine = self.side_below(fits)
        if mine != self.white:
            self.white = mine
            b = self.read_board(fits, lit)
            if b is None:
                return None
            self.board = b
        self.note(f"game in the middle: {self.board.fen()}, I'm {'White' if self.white else 'Black'}")
        return True

    @staticmethod
    def side_below(fits):
        """Is White at the bottom? Pawns never go back, so each side's pawns and king are mostly near its own edge."""
        tilt = 0
        for i in range(64):
            p = int(fits[i].argmin())
            if p < 12:
                w = {"P": 1, "K": 2}.get(KINDS[p].upper(), .3)
                tilt += w * (i // 8 - 3.5) * (1 if p < 6 else -1)
        return tilt > 0

    # ---- one round
    def turn(self):
        pic = self.picture()
        if self.title_now() != self.title:    # another page or tab: is it still a bot?
            self.title = self.title_now()
            if not self.with_bots(pic):
                raise playany.Quit(LICHESS if "lichess.org" in self.address().lower() else "This isn't the page with the bots anymore, so I stopped.")
        if self.board is None:
            return self.set_up(pic)
        fits, lit = self.look.score(squares(pic, self.box))
        moves = self.follow(fits)
        if moves is None:
            return self.unknown(pic)
        self.odd = 0
        for m in moves:
            self.happened(m)
        if self.finished():
            return
        self.memory.update(fen=self.board.fen(), white=self.white)
        self.save()
        if self.board.turn == self.white:
            return self.move()
        if time.time() - self.waited > 60:    # the bot never takes that long
            self.waited = time.time()
            self.unknown(pic)
        self.pause(.3)

    @staticmethod
    def button(words, want, beside=None):
        """Where a button with these words is. beside: only left or right of the board (from, to) and in the lower half, because the menu of the page has a Play too."""
        return next(((x, y) for w, x, y, *_ in words if re.fullmatch(want, w.strip(" .!"), re.I) and (not beside or y > .5 and not beside[0] <= x <= beside[1])), None)

    def set_up(self, pic):
        """Before the first move: closes the welcome box, starts the game, and learns the pieces."""
        self.tries += 1
        words = self.words(pic)
        if self.tries > 12:
            raise playany.Quit("I can't get a game going on this page. Pick a bot and press Play, then say \"go on\".")
        all_words = " | ".join(w for w, *_ in words)
        self.bot = self.bot or next((m[1] for w, *_ in words for m in [re.match(r"([A-Z][\w .'-]{1,20}?) ?\(\d{3,4}\)$", w.strip())] if m), "")
        spot = self.button(words, r"start|התחל|התחילו") if re.search(r"play ?the ?bots|challenge ?a ?bot|אתגר", all_words, re.I) else None
        again = self.button(words, r"re-?match|משחק חוזר") or self.button(words, r"new game|משחק חדש")
        if spot:
            self.press(spot, "Start")
            return self.pause(1.2)
        if again:    # the last game is over
            self.memory["fen"] = ""
            self.press(again, "Rematch")
            return self.pause(2)
        got = find_board(pic)
        if got:
            spot = self.button(words, r"play|choose|start|start ?game|שחק|בחר|התחל", (got[0] / self.area[2], (got[0] + 8 * got[2]) / self.area[2]))
            if spot:
                self.memory["fen"] = ""
                self.press(spot, "Play")
                return self.pause(2)
        ready = self.begin(pic)
        if ready is None:
            if self.tries < 4:
                return self.pause(1)
            raise playany.Quit("I don't know these pieces yet, and I can only learn them at the start of a game. Start a new game against the bot, then say \"play chess\".")
        if not ready:
            return self.pause(1.5)
        self.tries, self.waited = 0, time.time()
        self.before = None
        self.trash("start", f"the game starts. You play the {'white' if self.white else 'black'} pieces.", always=True)

    def unknown(self, pic):
        """He sees something that no move explains: a message over the board, the end, or another game."""
        self.odd += 1
        if self.odd < 3:
            return self.pause(.7)
        words = self.words(pic)
        text = [w.strip() for w, *_ in words]
        if any(OVER.search(w) for w in text) and self.button(words, r"re-?match|new ?bot|משחק חוזר|בוט חדש|משחק חדש"):
            return self.game_over(next((w for w in text if re.search(r"(?:won|win)\b|ניצח|\bdraw|תיקו", w, re.I)), ""), text)
        if self.odd > 5:
            self.strange += 1
            if self.strange > 4:
                raise playany.Quit("I can't read the board anymore. Check the page, then say \"go on\".")
            self.note("can't explain the board, so he looks at it from the start")
            try:
                (playany.FOLDER / "chess unknown.jpg").parent.mkdir(exist_ok=True)
                self.shot().save(str(playany.FOLDER / "chess unknown.jpg"), "JPG", 85)
            except OSError:
                pass
            self.board, self.box, self.odd = None, None, 0
        self.pause(.8)

    def happened(self, m):
        """A move is on the board now, his or the bot's."""
        import chess
        me, prey = self.board.turn == self.white, self.board.piece_type_at(m.to_square)
        said = self.board.san(m)
        self.board.push(m)
        self.waited, self.strange = time.time(), 0
        self.moves += 1
        self.note(f"{'I play' if me else 'the bot plays'} {said}")
        if self.board.is_game_over():
            return
        name = chess.piece_name(prey) if prey else ""
        who = self.bot or "the bot"
        how = self.standing()
        if me and prey and prey > 1:
            self.trash("took", f"you just took {who}'s {name}. {how}", name, prey == 5)
        elif not me and prey and prey > 1:
            self.trash("lost", f"{who} just took your {name}. {how}", name, prey == 5)
        elif me and self.board.is_check():
            self.trash("check", f"you just gave check. {how}")

    def standing(self):
        n = sum(WORTH[p.piece_type] * (1 if p.color == self.white else -1) for p in self.board.piece_map().values())
        if self.score > 90_000:
            return "You see a forced checkmate."
        return f"You're ahead by {n} points of pieces." if n > 0 else f"You're behind by {-n} points of pieces." if n < 0 else "The pieces are even."

    def status(self):
        if not self.board:
            return "I'm still getting the chess game ready."
        return f"I'm playing chess against {self.bot or 'a bot'} with the {'white' if self.white else 'black'} pieces, move {self.board.fullmove_number}. {self.standing()}".replace("You're", "I'm").replace("You see", "I see")

    def finished(self):
        import chess
        b = self.board
        if b.is_checkmate():
            self.game_over("won" if b.turn != self.white else "lost", ["checkmate"])
        elif b.is_stalemate() or b.is_insufficient_material() or b.is_repetition(3) or b.halfmove_clock >= 100:
            self.game_over("draw", ["stalemate" if b.is_stalemate() else "a draw"])
        return False

    def game_over(self, who, text):
        """The game is over. He says how, and stops."""
        n, bot = self.board.fullmove_number, self.bot or "the bot"
        self.memory["fen"] = ""
        end = next((m[0].lower() for t in text for m in [re.search(r"by ?[\w ]+|checkmate|stalemate", t, re.I)] if m), "")
        self.note(f"over: {who}, {end}, {n} moves")
        last = (lambda kind: "" if chessfriends.load().get("nice") else self.talk.pick(kind) + " ")
        if who == "won" or re.search(r"\byou|ניצחת", who, re.I):
            self.memory["won"] += 1
            raise playany.Quit(f"{'Checkmate! ' if 'checkmate' in end else ''}{last('won')}I beat {bot} in {n} moves. Say \"play chess\" and I do it again.")
        if not who:
            raise playany.Quit(f"The game against {bot} is over after {n} moves. Say \"play chess\" for another one.")
        if re.search(r"draw|תיקו", who, re.I):
            raise playany.Quit(f"{last('draw')}The game against {bot} is a draw after {n} moves. Say \"play chess\" for another one.")
        self.memory["lost"] += 1
        raise playany.Quit(f"{last('defeat')}I lost against {bot} after {n} moves. Say \"play chess\" and I'll take revenge.")

    def move(self):
        """Thinks, clicks, and looks whether the piece really moved."""
        import chess
        self.now = f"Move {self.board.fullmove_number}."
        self.ui.progress(f"Chess: thinking about move {self.board.fullmove_number}")
        got = self.brain.ask(self.board, SECONDS, self.pause)
        try:
            m = chess.Move.from_uci(got["move"])
        except ValueError:
            m = None
        if m not in self.board.legal_moves:
            self.note(f"no move from the brain: {got}")
            self.brain.close()
            self.brain = Brain()
            self.strange += 1
            if self.strange > 3:
                raise playany.Quit("My chess brain doesn't answer. Tell me again to play chess.")
            m = random.choice(list(self.board.legal_moves)) if self.strange > 2 else None
            if not m:
                return
        self.score = got.get("score", 0)
        feel = chesstalk.mood(self.score, self.before) if got.get("depth") else "even"    # depth 0: a move he knows by heart
        theirs = chesstalk.their_move(self.board, self.score - self.before if got.get("depth") and self.before is not None else None)[3]
        self.before = self.score if got.get("depth") else self.before
        self.trash(feel, {"mate": "you see a forced checkmate, and they don't know it yet.", "blunder": "they just made a terrible move, a real blunder.", "ahead": "you're clearly winning.", "behind": "you're losing right now, and you'd never admit it.",
                          "even": "the game is even."}[feel] + (f" With the last move {theirs}." if theirs else "") + f" It's move {self.board.fullmove_number}. {self.standing()}", always=feel == "blunder" and time.time() - self.said > 6)
        said = self.board.san(m)
        self.note(f"wants {said}, score {self.score}, depth {got.get('depth')}")
        self.ui.progress(f"Chess: {said}")
        for attempt in range(3):
            if attempt == 1:    # some people have clicking turned off: then he drags
                self.drag(m)
            else:
                self.press(self.center(m.from_square), chess.square_name(m.from_square))
                self.press(self.center(m.to_square), chess.square_name(m.to_square))
            if m.promotion:
                self.promote(m)
            if self.arrived(m):
                self.tries = 0
                return
            self.note(f"{said} didn't happen")
        self.tries += 1
        if self.tries > 2:
            raise playany.Quit("My clicks don't move the pieces here. Start a game against a bot, then say \"go on\".")
        self.board = self.box = None    # maybe the game hasn't started, or it's over

    def drag(self, m):
        self.in_front()
        a, b = self.center(m.from_square), self.center(m.to_square)
        self.to(a)
        with self.input:
            self.check()
            self.held.append("left button")
            self.pc.button(True)
        try:
            for i in range(1, 9):
                self.pause(.025)
                self.to((a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8))
            self.pause(.06)
        finally:
            self.let_go()

    def promote(self, m):
        """The choice opens on the last square with the queen first, right where the mouse is."""
        self.pause(.6)
        fits, _ = self.look.score(squares(eyes.pixels(self.shot()), self.box))
        self.board.push(m)
        done = self.cost(fits, self.board).max() < 4.5
        self.board.pop()
        if not done:
            self.press(self.center(m.to_square), "the queen")

    def arrived(self, m):
        """Waits until his move is on the board, maybe with the bot's answer already."""
        end = time.time() + 2.5
        while time.time() < end:
            self.pause(.15)
            fits, _ = self.look.score(squares(eyes.pixels(self.shot()), self.box))
            self.board.push(m)
            try:
                if self.alike(self.cost(fits, self.board)) or self.cost(fits, self.board).sum() < 260 and self.follow(fits):
                    here = True
                elif self.board.is_checkmate() and self.cost(fits, self.board)[self.index(m.from_square)] < 4.5:    # the message about the end covers the board at once
                    here = True
                else:
                    here = False
            finally:
                self.board.pop()
            if here:
                self.happened(m)
                return True
        return False

    def shut(self):
        super().shut()
        if self.brain:
            self.brain.close()
