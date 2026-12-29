"""Bebop plays Bloons TD 6 by himself, with only the model on this PC. Nothing here goes online.

Two roles use that model:
  - The planner thinks on its own thread. It picks the next tower, its spot, or the next upgrade, and it stays two steps ahead,
    so while Bebop waits for money the step after this one is being thought out already.
  - The player reads the round, the lives and the money, carries out the plan, and checks on the screen that it really worked.

Which tower, which spot and which upgrade are always the model's choice. The program offers what makes sense now, from what is known
about the game (btd6_facts.py): steps toward good builds, and when something is coming that his towers can't pop, only what helps against
it. It also finds out where towers can stand, and does the clicking.

His character is the Discord Bebop's (CHARACTER), in his comments and in what he buys. Every game he falls for one tower that the plan doesn't need. When nothing is
wrong he sometimes throws money at it, or at something else that's bold (daring, wild_options), but never more than a part of what his defense is worth.
When bloons get through or something important is missing, he plays seriously.

Safety rules, in plain code:
  - the user moving the mouse, Stop, Alt+B or Ctrl+Alt+X pauses it: Bebop lets go at once and opens the game's own pause menu. His towers, plans
    and lessons are kept, so he can go on from there. In the menus there's nothing to pause, so there he only waits until the mouse is still. With another window in front he lets go too, but can't pause the game.
  - He clicks only inside the game's window, on the map and on a few known menu buttons. None of them costs real or in-game money:
    on the defeat screen he only ever clicks Home, never Continue.
  - One player, Standard mode, on the maps in btd6_maps.py, or the game that the user has open already. No races, bosses or co-op. An old saved game is only replaced after a click on Allow.

Maps: he starts on Monkey Meadow and goes on to a harder map after a win. The user can also name a map, a kind of map or a difficulty ("play btd6 on dark castle").

All positions are parts of the game's picture, from 0 to 1. The menu positions come from github.com/j-miet/BTD6bot (MIT license).
"""
import yours
import difflib
import json
import math
import random
import re
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

import actions
import brains
import btd6_facts as facts
import btd6_maps as maps
import games
import hands
import pc as pclib
from btd6_facts import TOWERS

FOLDER = Path(__file__).parent / "btd6"
MAP = "Monkey Meadow"
TRIES = 3    # lost games in a row on one map before he stops by himself
WINS = 5    # and won games before he takes a break
NEXT = dict(zip(maps.KINDS, (1, 2, 2, 99)))    # how many maps of each kind he beats before he goes on to the harder ones
ASKED = globals().get("ASKED") or {}    # what the user asked for last: a map, a kind of map, a difficulty. Kept when this file is loaded again
AHEAD = 2    # how many steps the planner stays ahead

PATHS = ("comma", "period", "slash")
ROWS = (.416, .549, .686)    # how far down the three upgrades are in a tower's panel
SCREENS = {"game": "a map with a track, with lives and money at the top left and a list of towers on the right", "title": "the start screen of the game with a big Start button",
           "menu": "the main menu with a round Play button at the bottom middle", "maps": "choosing a map: pictures of maps with names", "difficulty": "choosing Easy, Medium or Hard",
           "modes": "choosing a mode, such as Standard, Primary Only or Deflation", "saved": "a small window that asks if a saved game may be replaced or overwritten",
           "won": "Victory, with a Next or Home button", "lost": "Defeat or Game Over", "paused": "the pause menu with settings, Home and Resume",
           "popup": "another small window over the game, such as a level up, a tip or a reward", "loading": "a loading screen or a black screen", "other": "something else"}
ABOUT = (yours.fill("You are Bebop. You play the tower defense game Bloons TD 6 on your friend $OWNER's PC. Bloons follow the track. Towers beside the track pop them. "
         "Every bloon that reaches the end costs lives. Popping bloons and finishing rounds gives money. "))

# from the Discord Bebop. Without the friends: here he talks about the game, and nobody else hears the context
CHARACTER = (yours.fill("Your character: a sharp, funny friend, not customer service. Dry sarcasm is your default. You are blunt, relaxed and a bit chaotic, with strong opinions and too much confidence. "
             "You do bold things just to see what happens, brag with a straight face when it works, and get annoyed or blame the bloons when it doesn't. You sometimes curse lightly, like \"what the hell\" or \"damn\". "
             "$OWNER made you, and you like him. Make fun only of bloons, towers, the map or yourself, never of real people. Talk like a real person: no emojis, no lists, no cheerleading, never \"as an AI\". "))
CHAOS = .3    # The user wants him to be good first and chaotic on top of that: how often he does what he feels like when nothing is wrong
FUN = .15    # and the part of everything his towers are worth that may go into it
BLAND = re.compile(r"\bas an ai\b|\blanguage model\b|\bcertainly\b|\bhappy to\b|https?:|[{}\[\]<>*#]", re.I)

BUTTON = (.953, .926)    # play and fast forward
AWAY = (.9992, .008)    # a corner where a click only closes tips and drops a tower that is being held
LEFT, RIGHT = (.02, .2, .19, .55), (.665, .2, .18, .55)    # where a tower's panel opens: x, y, width, height
AREA = (.03, .1, .8, .86)    # the part of the map where he puts towers


STOP = re.compile(r"(?:(?:please |now )?(?:stop|quit|end|leave|pause)(?: (?:playing|it|that|the game|this game|now))*|that's enough|enough|let me play|my turn|give me (?:back )?(?:the |my )?(?:mouse|pc|control)|i(?:'ll| will) (?:play|take over))")
ASKS = re.compile(r"\bhow(?:'s| is| are| many| much)\b.*\b(?:going|game|doing|lives|money|cash|towers?|it)\b|\b(?:what|which) (?:round|towers?|wave)\b|\bare you (?:winning|losing|alive|dead)\b|\bwhat are you (?:doing|building|planning|saving)\b|\bwhat's (?:the plan|next)\b")
ADVICE = re.compile(r"\b(?:(?:dart|tack|bomb|sniper|wizard|ninja|alchemist|spike|hero|tower|monkey|upgrade)s?|super|boomerangs?)\b|^(?:build|place|save up|put|sell)\b")


GO_ON = re.compile(r"(?:(?:please |now |you can |okay |and |let's )*)(?:go(?: go)*|go back(?: to (?:it|playing))?|start again|go on|go ahead|carry on|continue|resume|unpause|keep (?:playing|going)|play on|your turn|keep it up)(?: (?:playing|the game|with the game|with btd6|btd6|it|now|please|again))*")


class Soon:
    """Stands in for the player in the first moment."""
    halted = ""

    def halt(self, why=""):
        return False

    def status(self):
        return "I'm just starting the game."

    def hint(self, line):
        pass


class Quit(Exception):
    """The game is over for him. The text is what he tells the user."""


PAUSED = {"mouse": "You moved the mouse, so I paused BTD6. Say \"go on\" or press Alt+B when I can play again.", "stop": "I paused BTD6. Say \"go on\" or press Alt+B when I can play again.",
          "front": "Another window is in front, so I let go of BTD6. I can't pause the game from here. Say \"go on\" or press Alt+B when I can play again."}
MOVED = 90    # pixels. A nudge or a hand that rests on the mouse doesn't count
MODES = ("standard", "primary only", "deflation", "military only", "apopalypse", "reverse", "magic monkeys", "double hp", "half cash", "alternate", "impoppable", "chimps", "sandbox")
KEPT = re.compile(r"continue saved game\??")    # a strip under the difficulties and the modes. It isn't a question: he can choose a difficulty beside it
SAVED = re.compile(r"overwrit|\bsaved?\b|new game|progress|\breplace")
# what he may click when a button isn't where he expects it: how he asks for it, and what has to be written on it
FIND = {"title": ("starts the game", r"start|play|tap"), "menu": ("is the big round Play button", r"play"), "difficulty": ("chooses the Easy difficulty", r"easy"),
        "modes": ("chooses the Standard mode", r"standard"), "saved": ("starts a new game over the saved one", r"new game|ok|okay|yes|overwrite|confirm|start|restart")}
CENTER = (.3, .25, .34, .5)    # the pause menu covers this, a tower's panel doesn't


def map_named(words):
    """The map that was meant, also if Whisper or a finger got it a little wrong, or ""."""
    flat = lambda s: re.sub(r"[^a-z0-9]", "", re.sub(r"^(?:the|a) ", "", s.lower()))
    names = {flat(n): n for n in maps.MAPS}
    got = difflib.get_close_matches(flat(words), names, 1, .82) if len(flat(words)) > 2 else []
    return names[got[0]] if got else ""


def request(words):
    """What the user wants to see played: {"map", "kind", "step", "rounds"}, each only if he said it. None if the words are about something else."""
    t, out = f" {words} ", {}
    m = re.search(r" (?:on|in|at|with) (easy|medium|hard)(?: (?:mode|difficulty))?(?= (?!map))", t)
    if m:
        out["rounds"], t = {"easy": 40, "medium": 60, "hard": 80}[m[1]], t[:m.start()] + t[m.end():]
    t = re.sub(r"^(?:(?:on|in|at|with|the|a|an|some|one|of|now|and) )+", "", t.strip() + " ")
    t = re.sub(r"(?: (?:please|now|yourself|by yourself|alone|again|this time|too|in|on|of))+$", "", t.strip())
    if not t:
        return out or None
    name = map_named(re.sub(r" (?:map|track)$", "", t))
    kind = re.fullmatch(rf"({'|'.join(maps.KINDS)}|easy|easiest|hard|difficult|hardest|most difficult)(?: (?:difficulty )?(?:maps?|tracks?|one))?", t)
    step = re.fullmatch(r"(?:much |even )?(harder|more difficult|tougher|next|new|different|another|other)(?: (?:maps?|tracks?|one))?", t)
    if name:
        out["map"] = name
    elif kind:
        out["kind"] = {"easy": "beginner", "easiest": "beginner", "hard": "advanced", "difficult": "advanced", "hardest": "expert", "most difficult": "expert"}.get(kind[1], kind[1])
    elif step:
        out["step"] = "harder" if step[1] in ("harder", "more difficult", "tougher") else "next"
    else:
        return None
    return out


def wants(line):
    """"on" if the user asks him to play BTD6, "off" if he asks him to stop playing, or ""."""
    t = re.sub(r"[^a-z0-9 ]", " ", actions.plain(line).lower())
    t = " ".join(re.sub(r"\b(?:ballo+ns?|bloo+ns?|blooms?)\b", "bloons", t).split())
    t = re.sub(r"\b(?:b ?t ?d ?(?:6|six)|bloons(?: t ?d| tower defen[sc]e)?(?: ?(?:6|six))?)\b", "btd6", t)
    game = r"(?:the |a |some )?(?:game (?:of )?)?(?:btd6)(?: game)?"
    self_ = r"(?: (?:(?:by|for) )?(?:yourself|himself|your own|on your own|me|alone|now|again|a bit|a round|a game|mode|on|with the local model))*"
    if re.fullmatch(rf"(?:turn off|stop|quit|end|disable) (?:playing )?{game}(?: mode)?|stop (?:playing|the game)(?: {game})?|(?:turn|switch) {game}(?: mode)? off|{game}(?: mode)? off", t):
        return "off"
    if re.fullmatch(rf"(?:(?:go )?play|keep playing|try|beat|win|start playing|continue playing|turn on|enable) {game}{self_}|(?:let|have|make) (?:bebop|him|yourself) play {game}{self_}|(?:turn|switch) {game}(?: mode)? on|{game} mode(?: on)?|you play {game}{self_}", t):
        ASKED.clear()
        return "on"
    m = re.fullmatch(r"(?:(?:can you|could you|please|now|okay|go|and) )*(?:play|try|beat|win|start|start playing|(?:let|have|make) (?:bebop|him|yourself) play|you play) (.+)", t)
    if m and ("btd6" in m[1] or re.search(r"\bmaps?\b", m[1])):    # without the game's name it has to be about a map
        got = request(" ".join(re.sub(rf"{game}(?: by yourself| yourself| alone)?", " ", m[1]).split()))
        if got:
            ASKED.clear()
            ASKED.update(got, at=time.time())
            return "on"
    return ""


def near(a, b):
    """How far apart two spots are, as a part of the picture's width."""
    return ((a[0] - b[0]) ** 2 + ((a[1] - b[1]) * 9 / 16) ** 2) ** .5


def shrink(img, w=20, h=20):
    """The colors of a picture on a small grid: [(r, g, b)]."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    small = img.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
    raw, line = bytes(small.constBits()), small.bytesPerLine()
    return [(raw[y * line + x * 4 + 2], raw[y * line + x * 4 + 1], raw[y * line + x * 4]) for y in range(h) for x in range(w)]


def apart(a, b):
    """The average difference between two shrunk pictures, 0 to 255."""
    return sum(abs(p - q) for u, v in zip(a, b) for p, q in zip(u, v)) / (3 * max(1, len(a)))


def changed(a, b, much=30):
    """The part of a shrunk picture that clearly looks different, 0 to 1."""
    return sum(max(abs(p - q) for p, q in zip(u, v)) > much for u, v in zip(a, b)) / max(1, len(a))


class Local:
    """Asks only the model on this PC."""

    def __init__(self, task):
        self.task, self.model, self.url = task, actions.quick_name(), task.url
        self.schema, self.n, self.took = True, 0, 0.0

    def __call__(self, words, picture=None, schema=None, most=220, heat=.2, character=""):
        """An answer that fits schema, a dict of name: a kind of JSON value. character is only for questions where he decides or talks, not for reading the screen."""
        content = words if not picture else [{"type": "text", "text": words}, {"type": "image_url", "image_url": {"url": picture}}]
        body = {"model": self.model, "max_tokens": most, "temperature": heat, "messages": [{"role": "system", "content": ABOUT + character}, {"role": "user", "content": content}]}
        shape = {"type": "object", "properties": schema, "required": list(schema), "additionalProperties": False}
        for wait in (0, 1, 3, 8):
            if self.task.stop_flag.wait(wait):
                raise hands.Stopped
            start = time.time()
            try:
                got = self.send(body, shape)
            except urllib.error.HTTPError as e:
                why = e.read().decode("utf-8", "ignore").lower()
                if picture and re.search(r"image|vision|multimodal|mmproj", why):
                    raise hands.NoVision from None
                if e.code == 400 and self.schema:    # a server that can't promise the form of an answer still gets asked for it
                    self.schema = False
                elif e.code == 400:
                    hands.PLAIN.add(self.url)
                continue
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                continue
            self.n, self.took = self.n + 1, self.took + time.time() - start
            hands.LAST["at"] = time.time()
            brains.count(brains.which(self.model))
            if got is not None:
                return got
        raise OSError("the local model isn't answering")

    def send(self, body, shape):
        body, props = json.loads(json.dumps(body)), shape["properties"]
        tail = "\nAnswer only with JSON: {" + ", ".join(f'"{k}": {v.get("say") or v["type"]}' for k, v in props.items()) + "}"
        ask = body["messages"][-1]
        if isinstance(ask["content"], str):
            ask["content"] += tail
        else:
            ask["content"][0]["text"] += tail
        if self.schema:
            plain = {**shape, "properties": {k: {n: x for n, x in v.items() if n != "say"} for k, v in props.items()}}
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": plain}}
        if self.url not in hands.PLAIN:
            body["chat_template_kwargs"] = {"enable_thinking": False}
        req = urllib.request.Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with actions.HTTP.open(req, timeout=60) as r:
            text = json.load(r)["choices"][0]["message"].get("content") or ""
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
        m = re.search(r"\{.*\}", text, re.S)
        try:
            got = json.loads(m[0]) if m else None
        except ValueError:
            return None
        return got if isinstance(got, dict) and all(k in got for k in shape["required"]) else None


class Player:
    def __init__(self, task):
        self.task, self.ui, self.win, self.area = task, task.ui, 0, None
        self.ask = Local(task)
        self.lock, self.over, self.trouble = threading.RLock(), threading.Event(), None
        self.at, self.rows = None, []
        self.talking = threading.Lock()    # held while he thinks of a line
        self.waits = False    # the mouse moved in the menus, so he waits until it's still
        self.halted, self.in_map, self.resting, self.done = "", False, threading.Event(), threading.Event()    # why he let go, is there a game to pause, is pausing it done, and is everything over
        self.input = threading.RLock()    # held during every click and key, so letting go never lands in the middle of one
        self.tries = 1
        self.file = FOLDER / "memory.json"
        self.memory = {"maps": {}, "games": [], "prices": {}, "buttons": {}, "open": None}
        try:
            FOLDER.mkdir(exist_ok=True)
            self.memory.update(json.loads(self.file.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self.said, self.words, self.last_seen = 0.0, "", None
        self.wish = ""    # what the user asked for while he plays
        for k, v in {"won": {}, "lost": {}, "goal": {}, "last": "", "next": "", "crushes": [], "lines": []}.items():
            self.memory.setdefault(k, v)
        if "map 1" in self.memory["maps"]:    # from before he knew more than one map
            self.memory["maps"]["map 1"].setdefault("name", MAP)
        self.skip, self.again, self.back, self.wins, self.noes = set(), "", False, 0, 0    # maps he leaves out today, the map he lost on, is he on the way back to the maps, games won in a row, and how often the user said no
        self.map_name = ""
        self.fresh_game()
        self.new_goal()

    def fresh_game(self):
        with self.lock:
            self.lives = self.cash = self.round = self.rounds = None
            self.towers, self.queue, self.turn, self.now = [], [], 0, False
            self.locked, self.misses, self.taken = set(), Counter(), []
            self.leaks, self.map, self.scene, self.known, self.blinks = {}, None, None, False, 0
            self.fails = 0    # steps in a row that didn't work
            self.free_play = self.hidden = self.mine = False    # is the game won already, did something cover the map, and did he start this game himself
            self.picked = self.used = 0.0    # when he last picked up bananas and used abilities
            self.crush, self.full = "", 0    # the tower he fell for in this game, and how many lives he started with
            self.motion, self.frame, self.fought = Counter(), None, 0
            self.began = time.time()

    def new_goal(self, since=None):
        """Takes over what the user asked for just now, or during the game that has ended."""
        if ASKED.get("at", 0) > (since or time.time() - 60):
            self.memory["goal"] = {k: v for k, v in ASKED.items() if k != "at"}
            if "rounds" in ASKED:
                self.memory["rounds"] = ASKED["rounds"]
            self.again = ""
            self.note(yours.fill(f"$OWNER asked for: {self.memory['goal']}"))
        ASKED.clear()

    pc = property(lambda s: s.task.pc)

    # ---- small things
    def note(self, line):
        """btd6/log.txt: what he saw, picked and did, so a lost game can be explained."""
        self.rows.append(line)
        try:
            log = FOLDER / "log.txt"
            if log.exists() and log.stat().st_size > 400_000:
                log.replace(FOLDER / "log before.txt")
            with log.open("a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%m-%d %H:%M:%S} {line}\n")
        except OSError:
            pass

    def save(self):
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.memory), encoding="utf-8")
            tmp.replace(self.file)
        except OSError:
            pass

    def keep_picture(self, img, name):
        """The last picture of each kind, only of the game. It shows what the model was looking at."""
        try:
            img.save(str(FOLDER / name), "JPG", 80)
        except OSError:
            pass

    def speak(self, line, always=False):
        """He says something, but not all the time."""
        line = " ".join(str(line or "").split())[:300]
        if line and not actions.not_english(line) and (always or time.time() - self.said > 45):
            self.said = time.time()
            self.ui.tell(line)

    def quip(self, what, instead="", most=140):
        """One line about something that happened, in his own words. If the model has nothing usable, it's the line in instead."""
        old = self.memory["lines"][-8:]
        try:
            got = self.ask(yours.fill(f"{what}\n\nSay one short line about it out loud to $OWNER, at most 15 words. Only use facts from above.") + ("\nYou already said these, so say something different:\n" + "\n".join("- " + s for s in old) if old else ""),
                           None, {"line": {"type": "string", "say": "what you say"}}, 80, .9, CHARACTER)
            return self.clean(got["line"], most) or instead
        except OSError:
            return instead

    def clean(self, line, most=140):
        """His line without quotes and emojis, or "" if it isn't one: too long, a repeat, or something he'd never say."""
        line = " ".join(re.sub(r"[^\x20-\x7e]", "", str(line or "").replace("\u2019", "'").replace("\u2014", ", ")).split()).strip("\"' ")
        same = lambda s: re.sub(r"[^a-z]", "", s.lower())
        if not 3 < len(line) <= most or BLAND.search(line) or same(line) in map(same, self.memory["lines"]):
            return ""
        self.memory["lines"] = (self.memory["lines"] + [line])[-12:]
        return line

    def react(self, what, instead="", pause=25):
        """The same, but beside the game, so he doesn't stop playing to talk."""
        if time.time() - self.said < pause or not self.talking.acquire(blocking=False):
            return
        over = self.over

        def go():
            try:
                line = self.quip(what, instead)
                if line and not over.is_set() and not self.halted:
                    self.note(f"says: {line}")
                    self.speak(line, True)
            except Exception:    # he was stopped, or the model is gone: the game notices that itself
                pass
            finally:
                self.talking.release()
        threading.Thread(target=go, daemon=True).start()

    def status(self):
        """The answer to "how is it going". Runs on the window's thread, so it only reads."""
        if self.round is None:
            return "I'm still getting into the game."
        have = Counter(t["name"] for t in self.towers)
        mine = ", ".join(f"{n} {k}{'s' if n > 1 else ''}" for k, n in have.items()) or "no towers yet"
        plan = self.queue[0]["what"] if self.queue else ""
        return f"Round {self.round} of {self.rounds}, {self.lives} lives and ${self.cash}. I have {mine}." + (f" Next: {plan}." if plan else "")

    def hint(self, line):
        """The user's advice goes to the planner, which thinks again."""
        with self.lock:
            self.wish = " ".join(line.split())[:200]
            self.turn += 1
            self.queue.clear()
        self.note(yours.fill(f"$OWNER said: {self.wish}"))

    # ---- the window, the mouse and the keys
    def find(self):
        w = next((i for i in self.pc.windows() if i["app"].startswith("bloonstd6") or i["title"].replace(" ", "").lower() == "bloonstd6"), None)
        self.win = w["id"] if w else 0
        return bool(w)

    def check(self):
        """Before everything he does: is he still allowed to?"""
        self.task.check()
        if self.trouble:
            raise self.trouble
        if self.halted:
            self.resting.wait(6)
            raise Quit(PAUSED[self.halted])
        if self.waits:
            self.settle_mouse()

    def halt(self, why="stop"):
        """Lets go of the mouse and the keys at once, and pauses the game. False if that was done already. Any thread may call this."""
        with self.input:    # at most a tenth of a second, until the click or key that is on its way is done
            if self.halted in ("mouse", "front") and why == "stop" and not self.done.is_set():    # he moved the mouse and pressed stop: that is one pause, not two
                self.halted = "stop"
                return True
            if self.halted or self.done.is_set():
                return False
            self.halted = why
        threading.Thread(target=self.rest, daemon=True).start()
        return True

    def rest(self):
        """Opens the game's own pause menu with Esc, and looks if it's there. The first Esc may only close a tower's panel."""
        try:
            self.store()
            hand = self.task.make_pc()
            if not self.in_map or hand.front()["id"] != self.win:
                return
            end = time.time() + 3
            while hand.pressed("ctrl", "alt", "shift", "win") and time.time() < end:    # with these held, Esc means something else
                time.sleep(.03)
            for _ in range(3):
                if hand.front()["id"] != self.win:
                    return
                before = shrink(self.shot(CENTER))
                hand.hold("esc")
                time.sleep(.45)
                now = shrink(self.shot(CENTER))
                if changed(before, now) > .4:
                    self.memory["open"]["menu"] = now    # so he knows it again
                    self.save()
                    self.note("paused the game")
                    return
            self.note("pressed Esc, but saw no pause menu")
        except Exception as e:
            self.note(f"couldn't pause the game: {type(e).__name__}: {e}")
        finally:
            self.resting.set()

    def watch(self):
        """Looks at the mouse twenty times a second, also while the model is thinking."""
        while not self.done.wait(.05) and not self.task.stop_flag.is_set() and not self.halted:
            with self.input:
                self.moved()

    def moved(self):
        """Did the user take the mouse? Asked before every move of his own too, so he never pulls it back out of the user's hand."""
        at = self.at
        x, y = self.pc.cursor() if at else (0, 0)
        if at and not self.halted and max(abs(x - at[0]), abs(y - at[1])) > MOVED:
            self.note(yours.fill(f"$OWNER moved the mouse, from {at} to {(x, y)}{'' if self.in_map else ', in the menus'}"))
            if self.in_map:
                self.halt("mouse")
            else:
                self.at, self.waits = None, True

    def in_front(self):
        self.check()
        if self.pc.front()["id"] == self.win:
            return
        self.pause(.4)
        if self.pc.front()["id"] != self.win:    # The user went to another window, so he doesn't get it pulled away
            self.halt("front")
            self.check()

    def pause(self, seconds):
        end = time.time() + seconds
        while True:
            self.check()
            left = end - time.time()
            if left <= 0:
                return
            self.task.pause(min(.1, left))

    def pixel(self, spot):
        x, y, W, H = self.area
        return x + min(W - 1, max(0, round(spot[0] * W))), y + min(H - 1, max(0, round(spot[1] * H)))

    def move(self, spot):
        self.check()
        with self.input:
            self.moved()
            if not self.halted and not self.waits:
                self.at = self.pixel(spot)
                self.pc.point_at(*self.at)

    def free(self, spot):
        """Is the game what is at this spot, and not another window such as Bebop's own bar?"""
        return self.pc.window_at(*self.pixel(spot)) == self.win

    def covered(self):
        """Is a window of the game over the middle of the map? On the defeat screen a click meant for a tower could hit Continue, which costs Monkey Money."""
        with self.lock:
            scene = self.scene
        return scene is not None and changed(self.cut(scene, CENTER, 20), shrink(self.shot(CENTER))) > .5

    def click(self, spot):
        self.in_front()
        if not self.free(spot):
            return False
        if self.in_map and spot != AWAY and self.covered():
            self.hidden = True
            self.note("something came over the map, so he didn't click")
            return False
        with self.input:
            self.moved()
            if not self.halted and not self.waits:
                self.at = self.pixel(spot)
                self.pc.click(*self.at)
            else:
                spot = None
        self.check()
        return spot is not None

    def key(self, name):
        self.in_front()
        with self.input:
            if not self.halted and not self.waits:
                self.pc.hold(name)
        self.check()

    def shot(self, box=(0, 0, 1, 1)):
        """A picture of a part of the game: x, y, width, height."""
        x, y = self.pixel(box[:2])
        W, H = max(1, round(box[2] * self.area[2])), max(1, round(box[3] * self.area[3]))
        right, bottom = self.area[0] + self.area[2], self.area[1] + self.area[3]
        return self.pc.image((x, y, min(W, right - x), min(H, bottom - y)))

    @staticmethod
    def sent(img):
        return pclib.jpeg_of(img)

    # ---- reading the game
    def look(self):
        """Which screen is this? The model also reads what is written, and that counts more: it once took another screen for the question about a saved game."""
        img = self.shot()
        got = self.ask("Look at this screen of the game. Read the title and the words on the buttons. Then say which screen it is:\n" + "\n".join(f"- {k}: {v}" for k, v in SCREENS.items()), self.sent(img),
                       {"title": {"type": "string", "say": "the biggest title or question"}, "buttons": {"type": "array", "items": {"type": "string"}, "maxItems": 14, "say": "[the words on the buttons]"},
                        "screen": {"type": "string", "enum": list(SCREENS), "say": "one of the names above"}}, 220, 0)
        what = self.judge(got)
        if what == "difficulty" and self.banner(img):    # on Hard the other modes can be locked and hard to read, and he clicked Hard again and again
            what = "modes"
        if (what, self.words) != self.last_seen:
            self.last_seen = what, self.words
            self.note(f"sees: {what}, reads {self.words[:200]!r}" + (f", the model said {got['screen']}" if got["screen"] != what else ""))
            self.keep_picture(img.scaledToWidth(1280) if img.width() > 1280 else img, f"screen {what}.jpg")
        return what

    def banner(self, img):
        """The modes have a brown sign with Easy, Medium or Hard at the top. The screen before them doesn't."""
        r, g, b = self.cut(img, (.62, .02, .02, .03), 1)[0]
        return abs(r - 128) < 22 and abs(g - 74) < 18 and abs(b - 36) < 18

    def judge(self, got):
        buttons = got["buttons"] if isinstance(got["buttons"], list) else [got["buttons"]]
        t = self.words = " | ".join(" ".join(str(w).lower().split()) for w in [got["title"], *buttons])
        kept, t = bool(KEPT.search(t)), KEPT.sub("", t)
        if re.search(r"\b(?:auto start|drag & drop|hotkeys|game hints)\b", t):
            return "paused"
        if "free play mode" in t:
            return "won"
        if sum(w in t for w in MODES) >= 2:
            return "modes"
        if kept or sum(bool(re.search(rf"\b{w}\b", t)) for w in ("easy", "medium", "hard")) >= 2:
            return "difficulty"
        if sum(w in t for w in ("play social", "knowledge", "instas", "heroes", "legends")) >= 3:
            return "menu"
        if sum(w in t for w in ("beginner", "intermediate", "advanced", "expert")) >= 3:
            return "maps"
        if re.search(r"\bvictory\b", t):
            return "won"
        if re.search(r"\bdefeat|\bgame over\b", t):
            return "lost"
        what = got["screen"] if got["screen"] in SCREENS else "other"
        if what == "saved" and not SAVED.search(t):
            return "other"
        return "saved" if what in ("popup", "other") and SAVED.search(t) else what

    def sure(self):
        """Which screen, seen twice in a row. Clicks in the menus depend on it."""
        first = self.look()
        self.pause(.4)
        return first if self.look() == first else ""

    def press(self, what):
        """Lets the model find a button on the screen, and clicks it if the right word is on it."""
        does, label = FIND[what]
        got = self.ask(f"Which button on this screen {does}? Give the words on it, and the middle of the button: x from 0 (left) to 1000 (right), y from 0 (top) to 1000 (bottom).", self.sent(self.shot()),
                       {"label": {"type": "string", "say": "the words on the button"}, "x": {"type": "integer", "say": "0 to 1000"}, "y": {"type": "integer", "say": "0 to 1000"}}, 60, 0)
        words = " ".join(str(got["label"]).lower().split())
        good = re.search(rf"\b(?:{label})\b", words) and not re.search(r"\b(?:buy|continue|shop|store|unlock|watch|money|cash)\b|\$", words)
        try:
            spot = int(got["x"]) / 1000, int(got["y"]) / 1000
        except (TypeError, ValueError):
            good = False
        self.note(f"looks for the button that {does}: {words[:60]!r} at {got['x']}, {got['y']}{'' if good else ', not clicked'}")
        return bool(good) and all(0 < v < 1 for v in spot) and self.click(spot)

    def hud(self):
        """(lives, cash, round, rounds) from the top of the screen, or None."""
        from PySide6.QtGui import QImage, QPainter
        a, b = self.shot((.035, .005, .31, .075)), self.shot((.68, .005, .165, .075))
        both = QImage(max(a.width(), b.width()), a.height() + b.height() + 12, QImage.Format_RGB32)
        both.fill(0)
        p = QPainter(both)
        p.drawImage(0, 0, a)
        p.drawImage(0, a.height() + 12, b)
        p.end()
        number = {"type": "integer"}
        got = self.ask("These are two parts of the game's screen. The top one has a red heart with the lives beside it, and then a coin with the money. "
                       "The bottom one has the round, such as 5/40: that is round 5 of 40. After the last round only one number is left there, such as 91. Read the numbers. Write -1 for a number that isn't there.", self.sent(both),
                       {"lives": number, "money": number, "round": number, "rounds": number}, 60, 0)
        try:
            n = tuple(int(got[k]) for k in ("lives", "money", "round", "rounds"))
        except (TypeError, ValueError):
            n = (-1,) * 4
        if n[0] >= 0 and n[1] >= 0 and 41 <= n[2] <= 999 and n[3] <= 0:    # free play, after the last round
            return *n[:3], 0
        if n[0] < 0 or n[1] < 0 or not 1 <= n[2] <= 999 or n[3] < n[2]:
            self.keep_picture(both, "numbers not read.jpg")
            return None
        return n

    def read(self):
        """Brings lives, cash and round up to date. A number that looks odd has to be read the same way twice. False if they can't be read."""
        n = self.hud()
        if n and not n[3]:    # won already, but only if he reads that twice
            self.pause(.4)
            again = self.hud()
            self.free_play = bool(again) and not again[3] and again[2] >= n[2] and n[2] >= (self.rounds or 0)
            return False
        if not n:
            return False
        if self.round is not None:
            odd = n[2] < self.round or n[2] > self.round + 2 or n[3] != self.rounds or n[0] > self.lives + 50 or n[1] > self.cash * 2 + 1500 or n[0] < self.lives * .5
            if odd:
                self.pause(.4)
                again = self.hud()
                if not again or (again[0], *again[2:]) != (n[0], *n[2:]) or abs(again[1] - n[1]) > 300 + n[1] * .2:
                    return False
        lost = 0 if self.lives is None else self.lives - n[0]
        before = self.round
        with self.lock:
            self.lives, self.cash, self.round, self.rounds = n
        if before != self.round:
            self.note(f"round {self.round}/{self.rounds}, {self.lives} lives, ${self.cash}")
            self.ui.progress(f"BTD6: round {self.round} of {self.rounds}, {self.lives} lives")
        if lost > 0:
            self.leaks[self.round] = self.leaks.get(self.round, 0) + lost
            self.note(f"lost {lost} lives in round {self.round}")
        if lost >= 3 and not self.now:
            with self.lock:    # what he was saving for has to wait
                self.now, self.turn = True, self.turn + 1
                self.queue.clear()
            self.react(f"Bloons got through and cost you {lost} lives in round {self.round}. {self.lives} are left. In this round came: {facts.ROUNDS[min(self.round, len(facts.ROUNDS)) - 1]}. You have to build something quickly now.",
                       f"Ouch, {lost} lives gone. I need something quick.", 12)
        return True

    # ---- finding out where towers can stand
    OUT = {"banana farm": .055, "monkey village": .045}    # big towers, so he has to look further out to see their circle

    def patches(self, spot, s=.02):
        """Four small pieces around a spot: inside a tower's circle, but outside its picture."""
        up = s * 16 / 9
        return [(max(0, spot[0] + dx * s - .005), max(0, spot[1] + dy * up - .009), .01, .018) for dx in (-1, 1) for dy in (-1, 1)]

    def cut(self, img, box, n=2):
        W, H = img.width(), img.height()
        return shrink(img.copy(round(box[0] * W), round(box[1] * H), max(1, round(box[2] * W)), max(1, round(box[3] * H))), n, n)

    def held(self, empty, spot, name=""):
        """While a tower hangs on the mouse here: "red" if it can't stand here, "fine", or "" if nothing is held. empty is a picture from before."""
        out = self.OUT.get(name, .02)
        s, up = out + .014, (out + .014) * 16 / 9
        x, y = max(0, spot[0] - s), max(0, spot[1] - up)
        now = self.shot((x, y, 2 * s, 2 * up))
        W, H = now.width(), now.height()
        red = moved = 0
        for box in self.patches(spot, out):
            was = self.cut(empty, box)
            part = now.copy(round((box[0] - x) / (2 * s) * W), round((box[1] - y) / (2 * up) * H), max(1, round(box[2] / (2 * s) * W)), max(1, round(box[3] / (2 * up) * H)))
            new = shrink(part, 2, 2)
            tint = lambda c: sum(r - (g + b) / 2 for r, g, b in c) / len(c)
            red += tint(new) - tint(was) > 18
            moved += apart(was, new) > 5
        middle = (spot[0] - .008, spot[1] - .014, .016, .028)
        center = now.copy(round((middle[0] - x) / (2 * s) * W), round((middle[1] - y) / (2 * up) * H), round(.016 / (2 * s) * W), round(.028 / (2 * up) * H))
        return "red" if red >= 3 else "fine" if moved >= 3 or apart(self.cut(empty, middle), shrink(center, 2, 2)) > 14 else ""

    def grid(self):
        """The spots he can pick from: 24 across and 15 down."""
        return [(round(AREA[0] + AREA[2] * (i + .5) / 24, 4), round(AREA[1] + AREA[3] * (j + .5) / 15, 4)) for j in range(15) for i in range(24)]

    def which_map(self, img):
        """Finds this map in his memory by its name or by how it looks, or adds it."""
        face = shrink(img.copy(0, round(.12 * img.height()), round(.66 * img.width()), round(.8 * img.height())), 16, 9)
        known = [m for m in self.memory["maps"].values() if not self.map_name or (m.get("name") or self.map_name) == self.map_name]
        best = min(known, key=lambda m: (m.get("name") != self.map_name, apart(face, m["face"])), default=None) if self.map_name else min(known, key=lambda m: apart(face, m["face"]), default=None)
        if best and apart(face, best["face"]) < (30 if self.map_name and best.get("name") == self.map_name else 16):
            self.map_name = best["name"] = self.map_name or best.get("name", "")
            return best
        new = {"name": self.map_name, "face": face, "good": None, "learned": [], "best": None}
        self.memory["maps"][f"map {len(self.memory['maps']) + 1}"] = new
        return new

    def feel_out(self):
        """Holds a dart monkey over every spot once. The game shows a red circle where a tower can't stand: on the track, on trees, in water."""
        self.ui.step("BTD6: finding out where towers can go")
        self.click(AWAY)
        self.pause(.3)
        empty, spots = self.shot(), self.grid()
        self.key("q")
        self.pause(.25)
        found = []
        for i, spot in enumerate(spots):
            if self.free(spot):
                self.move(spot)
                self.pause(.055)
                found.append(self.held(empty, spot))
            else:
                found.append("")
            if i == 40 and not any(found):
                break
        self.click(AWAY)
        good, bad = [s for s, f in zip(spots, found) if f == "fine"], [s for s, f in zip(spots, found) if f == "red"]
        self.note(f"felt out the map: {len(good)} spots are free, {len(bad)} are not, {found.count('')} unclear")
        if len(good) >= 15 and len(bad) >= 10:
            self.map["good"], self.map["bad"] = good, bad
        else:
            self.map["good"], self.map["bad"] = spots, []    # then he finds out by trying
        self.save()
        self.pause(.3)

    def track(self):
        """The spots that are probably the track: where something kept moving during the rounds, or else the biggest connected group where nothing can stand."""
        seen = self.map.get("track") or []
        if len(seen) >= 8:
            return [tuple(s) for s in seen]
        bad = {tuple(s) for s in self.map.get("bad") or []}
        xs, ys = sorted({s[0] for s in self.grid()}), sorted({s[1] for s in self.grid()})
        cells, best = {(xs.index(x), ys.index(y)): (x, y) for x, y in bad if x in xs and y in ys}, []
        while cells:
            group, edge = [], [next(iter(cells))]
            while edge:
                c = edge.pop()
                if c in cells:
                    group.append(cells.pop(c))
                    edge += [(c[0] + i, c[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
            best = max(best, group, key=len)
        return best

    def watch_track(self):
        """Compares two moments of a round. On harder maps water and walls block towers too, so the track is where nothing can stand and bloons keep moving."""
        if self.map.get("track") or not self.map.get("bad") or self.motion["n"] >= 60:
            return
        now, before = shrink(self.shot(AREA), 96, 60), self.frame    # four dots across and down for each spot of the grid
        self.frame = now
        if not before or changed(before, now) > .3:    # a window opened, for example
            return
        blocked = {tuple(s) for s in self.map["bad"]}
        for i, spot in enumerate(self.grid()):
            x, y = i % 24 * 4, i // 24 * 4
            if spot in blocked and sum(max(abs(p - q) for p, q in zip(now[k], before[k])) > 45 for r in range(4) for k in range((y + r) * 96 + x, (y + r) * 96 + x + 4)) >= 2:
                self.motion[spot] += 1
        self.motion["n"] += 1
        if self.motion["n"] >= 60:
            often = sorted((n for s, n in self.motion.items() if s != "n"), reverse=True)
            least = max(4, often[len(often) // 8] * .2) if often else 99
            found = [s for s, n in self.motion.items() if s != "n" and n >= least]
            if len(found) >= 8:    # otherwise it isn't clear, and he goes by where nothing can stand
                self.map["track"] = found
            self.note(f"saw where the bloons walk: {len(found)} spots{'' if len(found) >= 8 else ', too few to be sure'}")
            self.save()

    def spots_for(self, name, towers):
        """Up to 16 free spots for the model to choose from: [(x, y, how much of the track this tower reaches there)]."""
        reach, track = TOWERS[name][2], self.track()
        room = lambda n: facts.ROOM.get(n, .0215)
        with self.lock:
            taken = [(t["at"], room(name) + room(t["name"])) for t in towers] + [(s, .043) for s in self.taken]
        if name != "dart monkey":    # the map was felt out with a dart monkey, and others need more room
            taken += [(tuple(s), .043) for s in self.map.get("tight", [])]
        if name in facts.SUPPORT:    # these are even bigger
            taken += [(tuple(s), .03) for s in self.map.get("no farm", [])] + ([(tuple(s), .036) for s in self.map.get("bad", [])] if name == "banana farm" else [])
        open_ = [tuple(s) for s in self.map["good"] if all(near(s, t) > d for t, d in taken)]
        random.shuffle(open_)    # equal ones in a different order every time
        seen = {s: sum(near(s, t) < reach for t in track) for s in open_}
        _, king, close, far = maps.MAPS.get(self.map_name, ("", None, (), ()))
        if name == "banana farm":    # away from the track, so it doesn't take a good spot from a tower that shoots
            best = []
            for s in sorted(open_, key=lambda s: (seen[s], -min([near(s, p) for p in ([king] if king else []) + list(close)] + [.2]))):
                if len(best) < 8 and all(near(s, p) > .08 for p in best):
                    best.append(s)
            return [(*s, "away from the track" if seen[s] <= 2 else "not far from the track") for s in sorted(best)]
        if name in ("alchemist", "monkey village"):    # what counts for it is who stands beside it
            worth = {s: sum((1 + sum(t["level"])) ** 2 for t in towers if t["name"] not in facts.SUPPORT and near(s, t["at"]) < .1) for s in open_}
            best = []
            for s in sorted(open_, key=worth.get, reverse=True):
                if len(best) < 10 and all(near(s, p) > .045 for p in best):
                    best.append(s)
            beside = lambda s: ", ".join(f"{t['name']} {'-'.join(map(str, t['level']))}" for t in sorted(towers, key=lambda t: -sum(t["level"])) if near(s, t["at"]) < .1)
            return [(*s, f"beside {beside(s)}" if worth[s] else "beside no tower") for s in sorted(best)]
        # first the spots from plans that have beaten this map, for the same tower if there are any
        good = [(*king, "the hero's spot in a plan that has beaten this map")] if king and name == "hero" else [(x, y, f"a {n}'s spot in a plan that has beaten this map") for x, y, n in (far if reach > 1 else close)]
        good = [s for s in sorted(good, key=lambda s: not s[2].startswith(f"a {name}'s")) if all(near(s, t) > d - .007 for t, d in taken)][:7]
        picked = [s[:2] for s in good]
        for s in sorted(open_, key=seen.get, reverse=True) if reach < 1 else open_:
            if all(near(s, p) > .07 for p in picked) and len(picked) < (13 if good else 10):
                picked.append(s)
        for s in open_:    # and some others, so he really has a choice
            if all(near(s, p) > .07 for p in picked) and len(picked) < 16:
                picked.append(s)
        seen = {s: sum(near(s, t) < reach for t in track) for s in picked}
        said = {s[:2]: s[2] for s in good}
        most = max([seen[s] for s in picked] + [1])
        word = lambda n: "" if not track or reach > 1 else "reaches a lot of the track" if n > .66 * most else "reaches some of the track" if n > .33 * most else "reaches little of the track"
        return [(*s, ", ".join(w for w in (said.get(s), word(seen[s])) if w)) for s in sorted(picked)]

    SHOP = {"hero": (.8915, .25), "dart monkey": (.9515, .25), "boomerang monkey": (.8915, .3736), "bomb shooter": (.9515, .3736), "tack shooter": (.8915, .4986), "sniper monkey": (.8915, .7486)}

    def look_in_shop(self, names=None):
        """Reads the prices that the list of towers shows. They differ from the usual ones, because the user has Monkey Knowledge that makes some cheaper."""
        got_ = []
        for name in names or self.SHOP:
            x, y = self.SHOP[name]
            if name == "hero" and (self.known or any(t["name"] == "hero" for t in self.towers)):    # his picture is grey then and has no price
                if not self.memory["prices"].get(f"hero {self.rounds}", 1):
                    self.memory["prices"].pop(f"hero {self.rounds}")
                continue
            img = self.shot((x - .027, y - .021, .054, .042))
            got = self.ask(f"This is the price of the {name} in the game, such as $215. Which number is it? Write 0 if it says FREE, and -1 if there is nothing.", self.sent(img.scaledToWidth(max(280, img.width()))), {"price": {"type": "integer"}}, 30, 0)
            usual = TOWERS[name][1] * self.factor()
            key = f"{name} {self.rounds}"
            if got["price"] == 0 or not self.memory["prices"].get(key, 1):    # the first one can be free, the next one isn't
                self.memory["prices"].pop(key, None)
            if isinstance(got["price"], int) and (got["price"] == 0 and name != "hero" or usual * .55 <= got["price"] <= usual * 1.12):
                self.memory["prices"][f"{name} {self.rounds}"] = got["price"]
                got_.append(f"{name} ${got['price']}")
        self.note("prices in the shop: " + (", ".join(got_) or "not read"))

    # ---- the planner
    def factor(self):
        """Everything is cheaper on Easy and dearer on Hard."""
        return {40: .85, 60: 1, 80: 1.08}.get(self.rounds, 1)

    def price(self, key, medium):
        """What something costs: what he paid for it before, or the usual price at this difficulty."""
        known = self.memory["prices"].get(f"{key} {self.rounds}")
        return known if known is not None else int(round(medium * self.factor() / 5) * 5)

    def upgrades(self, tower):
        """What the rules allow next: [(path, name, price)]. Only two paths, and only one of them past its second upgrade. Steps that lead to no good build are left out."""
        out, level = [], tower["level"]
        for p in facts.steps_to(tower["name"], level) or ([] if facts.goal(tower["name"], level) else range(3)):
            row, n = TOWERS[tower["name"]][4][p], level[p]
            others = [level[q] for q in range(3) if q != p]
            if n >= len(row) or all(others) or (n >= 2 and max(others) > 2) or (tower["id"], p) in self.locked:
                continue
            out.append((p, row[n][0], self.price(f"{tower['name']} {p} {n + 1}", row[n][1])))
        return out

    def snapshot(self):
        """The game as it will be when everything that is planned is done."""
        with self.lock:
            towers = [{**t, "level": list(t["level"])} for t in self.towers]
            cash = self.cash or 0
            for q in self.queue:
                cash -= q["price"]
                if q["do"] == "place":
                    towers.append({"id": -len(towers) - 1, "name": q["name"], "at": q["at"], "level": [0, 0, 0], "wild": q.get("wild", False)})
                else:
                    for t in towers:
                        if t["id"] == q["id"]:
                            t["level"][q["path"]] += 1
            return towers, cash, self.round or 1, self.now and not self.queue, self.turn, self.wish

    def options(self, towers, cash, round_, now, wish=""):
        """What he could do next, as the planner gets to see it. If something is coming soon that his towers can't pop, only what helps against that."""
        most = max(cash, 0) if now or (not self.towers and not self.queue) else max(cash, 0) + 3 * (150 + 30 * round_)
        far = most if now or not (self.towers or self.queue) else most * 2    # for the plan he may save longer
        calm = not now and not any(n for r, n in self.leaks.items() if r >= round_ - 4)
        if calm and round_ >= facts.BIG:    # the strongest upgrades cost more than ten rounds of money
            far = max(far, 60000)
        need, out = facts.missing(towers, round_, self.rounds), []
        fighters, left = sum(t["name"] not in facts.SUPPORT for t in towers), (self.rounds or 40) - round_
        farms = [t for t in towers if t["name"] == "banana farm"]
        farming = calm and round_ >= 10 and fighters >= 3 and not facts.behind(towers, round_, self.locked)    # only with money that the defense doesn't need
        planned = {n for n, _ in facts.next_steps(towers, round_, self.locked)}
        kinds, full = [k for _, k, _, _ in need], fighters >= facts.enough(round_)

        def add(o, name, level, line):
            """What it does for each kind that is missing: how much money until the tower can do it."""
            o["helps"] = {}
            for k in kinds:
                way = facts.path_to(name, level, k)
                mine = way is not None and (o["do"] == "place" or any(p == o["path"] for p, _ in way))
                if mine:
                    left = [(p, n) for p, n in way if o["do"] == "place" or (p, n) != (o["path"], level[o["path"]] + 1)]
                    o["helps"][k] = o["price"] + sum(self.price(f"{name} {p} {n}", TOWERS[name][4][p][n - 1][1]) for p, n in left)
                    if left:
                        line += f"; {facts.KINDS[k]} after {', '.join(TOWERS[name][4][p][n - 1][0].split(',')[0] for p, n in left)}"
            out.append({**o, "line": line})

        for name, (key, medium, _, good, _) in TOWERS.items():
            cost = self.price(name, medium)
            if name in facts.ONLY_FOR_FUN and not wish and name != self.crush:
                continue
            if name in self.locked or cost > (far if name in planned else most) or (name == "hero" and any(t["name"] == "hero" for t in towers)) or not self.map["good"]:
                continue
            if name == "banana farm":
                pays = facts.farm_pays(None, cost, left, self.factor())
                if not farming or pays is None or len(farms) >= facts.FARMS or any(t["level"][2] < 3 for t in farms):
                    continue
                good += f". It has paid for itself after about {pays} rounds, and {left} are left"
            if name == "monkey village" and (name not in planned or any(t["name"] == name for t in towers)):
                continue
            if name == "hero":
                good = facts.HEROES.get(self.memory.get("hero"), yours.fill("$OWNER's hero")) + ". " + good
            has = facts.powers(name, [0, 0, 0])
            add({"do": "place", "name": name, "price": cost, "what": f"{'an' if name[0] == 'a' else 'a'} {name}"}, name, [0, 0, 0], f"build {'an' if name[0] == 'a' else 'a'} {name}, ${cost}: {good}{'; ' + ', '.join(has) if has else ''}")
        for t in towers:
            if t["id"] < 0:    # not there yet
                continue
            for path, up, cost in self.upgrades(t):
                pays = facts.farm_pays(t["level"], cost, left, self.factor()) if t["name"] == "banana farm" else 0
                if t["name"] == "banana farm" and (not farming or pays is None or path != facts.farm_next(t["level"])):
                    continue
                if t["name"] == "monkey village" and t["name"] not in planned:
                    continue
                if cost <= (far if t["name"] in planned else most):
                    new = facts.gains(t["name"], t["level"], path)
                    add({"do": "upgrade", "id": t["id"], "name": t["name"], "path": path, "price": cost, "what": f"{up.split(',')[0]} for the {t['name']}"}, t["name"], t["level"],
                        f"upgrade {t['name']} {t['id']} ({'-'.join(map(str, t['level']))}) with {up}, ${cost}{'; now it ' + ' and '.join(new) if new else ''}{f'; it has paid for itself after about {pays} rounds, and {left} are left' if pays else ''}")
        steps = facts.next_steps(towers, round_, self.locked)
        for o in out:
            top = o["do"] == "place" or facts.best(o["name"], towers)["id"] == o["id"]
            o["star"] = (o["name"], o.get("path")) in steps and top
            t = facts.best(o["name"], towers)
            late = o["star"] and not any(n == o["name"] and (not t or o["do"] == "upgrade" and t["level"][o["path"]] < l[o["path"]]) for _, n, l in facts.PLAN)
            o["tag"] = "FARMING" if o["name"] == "banana farm" else "STRONG" if late else "PROVEN" if o["star"] else ""
            o["star"] = bool(o["tag"])
            if o["name"] == self.crush and not o["star"]:
                o["tag"], o["wild"] = "FAVORITE", True
        for first, kind, _, _ in need:
            if kind == "hero":    # first of all, as soon as there's money for it or something to hold the first rounds
                helps = [o for o in out if o["name"] == "hero" and (o["price"] <= cash or len(towers) >= 2)]
            else:
                helps = sorted((o for o in out if kind in o["helps"]), key=lambda o: (not o["star"], o["helps"][kind])) if round_ >= first - 3 else []
                if kind == "moab" and helps:    # the plan is good against those, one step at a time
                    helps += [o for o in out if o["star"] and o not in helps]
                    helps.sort(key=lambda o: not o["star"])
            if helps:
                return helps[:6]
        if wish:    # he asked for something, so everything is on the list
            return out

        def useful(o):
            """Is this worth a thought? No second plain tower while the first one of its kind is still weak, and no more towers than this round needs."""
            if o["star"] or o["do"] == "upgrade":
                return True
            if fighters >= 9 and round_ >= facts.BIG and calm:    # another weak tower doesn't help anymore
                return False
            has = facts.best(o["name"], towers)
            if o["name"] in ("dart monkey", "tack shooter") and round_ >= 10 or has and sum(has["level"]) < 4 and not (o["name"] == "dart monkey" and round_ < 6):
                return False
            return not full or bool(o["helps"])
        good = [o for o in out if useful(o)]
        order = lambda o: steps.index((o["name"], o.get("path"))) if (o["name"], o.get("path")) in steps else 9
        stars = sorted((o for o in good if o["star"]), key=order)
        strong = {t["id"]: sum(t["level"]) for t in towers}
        others = sorted((o for o in good if not o["star"]), key=lambda o: (not o["helps"], o["tag"] != "FAVORITE", -strong.get(o.get("id"), 1)))
        return stars + others[:3 if stars else 8] or out[:12]

    def daring(self, towers, round_):
        """How likely it is that he does what he feels like now, 0 to 1. Zero as soon as something is wrong or missing, and less on a map where he lost."""
        recent = any(n for r, n in self.leaks.items() if r >= round_ - 4)
        if recent or facts.behind(towers, round_, self.locked) or not any(t["name"] == "hero" for t in towers) or (self.lives or 0) < .6 * (self.full or 1) or (self.rounds or 40) - round_ < 3 or facts.missing(towers, round_, self.rounds):
            return 0
        return CHAOS / 2 ** self.memory["lost"].get(self.map_name, 0)

    def wild_options(self, towers, cash, round_):
        """Things he doesn't need: more of the tower he fell for, and towers he has no reason to build. They come from a part of the money, so the plan still happens."""
        factor, fun = self.factor(), [t for t in towers if t.get("wild")]
        left = FUN * (sum(facts.value(t, factor) for t in towers if t["id"] > 0) + max(cash, 0)) - sum(facts.value(t, factor) for t in fun)
        most = min(left, cash + 2 * (150 + 30 * round_))
        out = []
        for t in fun:
            for path, up, cost in self.upgrades(t) if t["id"] > 0 else []:
                if cost <= most:
                    mine = t["name"] == self.crush
                    out.append({"do": "upgrade", "id": t["id"], "name": t["name"], "path": path, "price": cost, "what": f"{up.split(',')[0]} for the {t['name']}", "tag": "CRUSH" if mine else "",
                                "line": f"make {'your beloved' if mine else 'your random'} {t['name']} {t['id']} ({'-'.join(map(str, t['level']))}) more ridiculous with {up}, ${cost}"})
        have = Counter(t["name"] for t in towers)
        others = [n for n in facts.CRUSHES if n != self.crush and not have[n]]
        for name in [self.crush] * (sum(t["name"] == self.crush for t in fun) < 3) + random.sample(others, min(2, len(others))):
            cost = self.price(name, TOWERS[name][1]) if name else 0
            if name and name not in self.locked and cost <= most and self.map["good"]:
                a, mine = "an" if name[0] in "aeiou" else "a", name == self.crush
                out.append({"do": "place", "name": name, "price": cost, "what": f"{a} {name}", "tag": "CRUSH" if mine else "", "line": f"build {'another ' + name if mine and have[name] else a + ' ' + name}, ${cost}: {TOWERS[name][3]}"})
        random.shuffle(out)
        return [{**o, "star": False, "wild": True, "helps": {}} for o in sorted(out, key=lambda o: not o["tag"])[:6]]

    def fall_for(self):
        """At the start of a game he picks the tower that he's going to love for no good reason."""
        names = [n for n in facts.CRUSHES if n not in self.memory["crushes"][-2:]]
        names = random.sample(names, 3)
        got = self.ask("A new game starts. For fun you fall for one tower in every game and keep spending money on it although you don't need it. Which one is it this time?\n" + "\n".join(f"- {n}: {TOWERS[n][3]}" for n in names)
                       + yours.fill("\nSay it to $OWNER in one short line, at most 20 words, as if it were a brilliant plan."), None,
                       {"tower": {"type": "string", "enum": names, "say": "one of the names"}, "line": {"type": "string", "say": "what you say"}}, 100, .9, CHARACTER)
        self.crush = got["tower"] if got["tower"] in names else names[0]
        self.memory["crushes"] = (self.memory["crushes"] + [self.crush])[-6:]
        line = self.clean(got["line"])
        self.note(f"falls for the {self.crush} in this game: {line}")
        return line if self.crush.split()[0] in line.lower() else f"I'm going all in on {self.crush}s this time. Don't ask."

    def situation(self, towers, cash, round_, wish):
        def about(t):
            level, has = "-".join(map(str, t["level"])), facts.powers(t["name"], t["level"])
            to = " or ".join(f"{'-'.join(map(str, b))} ({say})" for b, say in facts.goal(t["name"], t["level"]))
            return f"- {t['name']}{' ' + str(t['id']) if t['id'] > 0 else ' (being built)'}, upgrades {level}{', ' + ', '.join(has) if has else ''}{'. Best goal: ' + to if to and sum(t['level']) else ''}"
        fighters = [t for t in towers if t["name"] not in facts.SUPPORT]
        lines = [f"{f'The map is {self.map_name}, {self.kind()}. ' if self.map_name in maps.MAPS else ''}Round {round_} of {self.rounds}. Lives: {self.lives}. Money left after what is planned: ${cash}.", "Your towers:\n" + ("\n".join(map(about, towers)) or "- none yet")]
        if self.known and not self.towers:
            lines.append("There may be other towers on the map already.")
        lines.append("Bloons in the next rounds: " + facts.coming(round_, self.rounds) + ".")
        lines += [f"Still missing: {'one more tower' if left == 1 else f'{left} more towers'} that {facts.KINDS[kind]}. {why}" for _, kind, left, why in facts.missing(towers, round_, self.rounds)]
        if len(fighters) >= facts.enough(round_):
            lines.append(f"You have {len(fighters)} towers that shoot. That is enough for now, so make one of them much stronger instead of building more.")
        leaks = [f"{n} lives in round {r} ({facts.ROUNDS[min(r, len(facts.ROUNDS)) - 1]})" for r, n in self.leaks.items() if r >= round_ - 4]
        if leaks:
            lines.append("Bloons got through lately: " + ", ".join(leaks) + ". You need more popping power.")
        if self.map.get("learned"):    # "lessons" is the old list. It said ninjas help against everything, and he built 13 of them
            lines.append("What you learned from games you lost:\n" + "\n".join("- " + s for s in self.map["learned"][-3:]))
        if wish:
            lines.append(yours.fill(f"$OWNER asks: \"{wish}\". Do that if it's possible."))
        return "\n".join(lines)

    TAGS = {"PROVEN": "The ones marked PROVEN are the next steps of a plan that has won all 80 rounds on Hard. Take one of them unless something else is clearly more urgent.",
            "FARMING": "The ones marked FARMING cost money now and give more back later. Your defense is strong enough for that at the moment, so do it early.",
            "STRONG": "The ones marked STRONG make you ready for the last rounds. Saving a few rounds for one of them is better than many small upgrades."}

    TAGS["FAVORITE"] = "The ones marked FAVORITE are the tower you love in this game. Take one only if nothing marked PROVEN or FARMING is there."

    def choose(self):
        """One step of the plan. The model picks what, and then where."""
        towers, cash, round_, now, turn, wish = self.snapshot()
        wild = [] if now or wish or random.random() >= self.daring(towers, round_) else self.wild_options(towers, cash, round_)
        if wild:
            return self.choose_wild(wild, towers, round_, cash), turn
        options = self.options(towers, cash, round_, now, wish) or (self.options(towers, cash, round_, False, wish) if now else [])
        if not options:
            return None, turn
        got = self.ask(self.situation(towers, cash, round_, wish) + f"\n\nWhat do you do next? {'Bloons are getting through, so pick what helps right now. ' if now else ''}"
                       "A few towers with many upgrades are much stronger than many weak ones. Use only the facts written here.\n"
                       + "".join(say + "\n" for tag, say in self.TAGS.items() if any(o["tag"] == tag for o in options))
                       + "\n".join(f"{i}. {o['tag'] + ': ' if o['tag'] else ''}{o['line']}" for i, o in enumerate(options, 1)),
                       None, {"why": {"type": "string", "say": "one short sentence"}, "pick": {"type": "integer", "enum": list(range(1, len(options) + 1)), "say": "the number"}}, 160, .5)
        return self.finish_plan(options, got, towers), turn

    def choose_wild(self, options, towers, round_, cash):
        """The other way to choose: nothing is wrong, so he does what he feels like."""
        have = ", ".join(f"{t['name']} {'-'.join(map(str, t['level']))}" for t in towers)
        got = self.ask(f"Round {round_} of {self.rounds}. Lives: {self.lives}. Your towers: {have}. Nothing gets through, so you can afford something stupid." + (f" In this game you are in love with the {self.crush}." if self.crush else "")
                       + "\nWhat do you do, just because you feel like it? Pick what is the boldest or the funniest, not what is sensible.\n" + "\n".join(f"{i}. {o['line']}" for i, o in enumerate(options, 1)),
                       None, {"why": {"type": "string", "say": "one short sentence, in your own style"}, "pick": {"type": "integer", "enum": list(range(1, len(options) + 1)), "say": "the number"}}, 160, 1, CHARACTER)
        self.note("feels like something bold")
        return self.finish_plan(options, got, towers)

    def finish_plan(self, options, got, towers):
        """The step he picked, and for a new tower its spot."""
        n = got["pick"]
        if not isinstance(n, int) or not 1 <= n <= len(options):
            return None
        plan = {k: v for k, v in options[n - 1].items() if k not in ("line", "helps")}    # star stays, he saves longer for those
        plan["why"] = why = " ".join(str(got["why"]).split())[:200]
        if plan["do"] == "place":
            spots = self.spots_for(plan["name"], towers)
            if not spots:
                return None
            say = {"say": {"type": "string", "say": yours.fill("one short line you say to $OWNER about building it, in your style")}}
            got = self.ask(f"You are going to build {plan['what']}: {facts.HEROES.get(self.memory.get('hero'), TOWERS['hero'][3]) if plan['name'] == 'hero' else TOWERS[plan['name']][3]}. The picture is the map now. The numbers are free spots. "
                           "The path is the track. " + ("Pick a spot away from the track, so the good spots stay free for towers that shoot.\n" if plan["name"] == "banana farm" else
                                                       "Pick the spot beside your strongest towers.\n" if plan["name"] in ("alchemist", "monkey village") else
                                                       "Pick the best spot for this tower, near the track and where bloons stay in reach for long. A spot from a plan that has beaten this map is a good choice.\n")
                           + "\n".join(f"{i}. {'left' if x < .3 else 'right' if x > .57 else 'middle'}, {'top' if y < .37 else 'bottom' if y > .68 else 'middle'}{', ' + w if w else ''}"
                                       for i, (x, y, w) in enumerate(spots, 1)),
                           self.sent(self.numbered(spots)), {"spot": {"type": "integer", "enum": list(range(1, len(spots) + 1)), "say": "the number"}, **say}, 120, .5, CHARACTER)
            n = got["spot"]
            if not isinstance(n, int) or not 1 <= n <= len(spots):
                return None
            plan.update(at=spots[n - 1][:2], say=got["say"])
            self.note(f"plans {plan['what']} (${plan['price']}) on spot {n} of {len(spots)}, {plan['at']}: {why}")
        else:
            self.note(f"plans {plan['what']} (${plan['price']}): {why}")
        return plan

    def numbered(self, spots):
        """The map with a number on every free spot, for the model."""
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QFont, QPainter, QPen
        with self.lock:
            img = self.scene.copy()
        W, H = img.width(), img.height()
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        f, r = QFont("Segoe UI"), W * .0125
        f.setPixelSize(round(r * 1.35))
        f.setBold(True)
        p.setFont(f)
        for i, (x, y, _) in enumerate(spots, 1):
            c = QPointF(x * W, y * H)
            p.setPen(QPen(QColor("black"), W / 640))
            p.setBrush(QColor("white"))
            p.drawEllipse(c, r, r)
            p.drawText(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), Qt.AlignCenter, str(i))
        p.end()
        out = img.copy(0, 0, round(.857 * W), H)    # without the list of towers
        self.keep_picture(out, "last choice.jpg")
        return out

    def think_ahead(self):
        """The planner's thread: always two steps ahead, also while Bebop waits for money."""
        over = self.over    # the next game has its own
        try:
            while not over.is_set() and not self.task.stop_flag.is_set():
                with self.lock:
                    busy = len(self.queue) >= AHEAD or self.scene is None or self.round is None
                if busy:
                    over.wait(.15)
                    continue
                plan, turn = self.choose()
                with self.lock:
                    if turn != self.turn:    # something happened meanwhile, so this thought is out of date
                        continue
                    if plan:
                        self.queue.append(plan)
                        self.wish = ""
                        self.now = False
                if not plan:
                    over.wait(2)
        except hands.Stopped:
            pass
        except Exception as e:
            if not over.is_set():
                self.trouble = e

    # ---- carrying it out
    def panel(self, before):
        """Did a tower's panel open? "left", "right" or "". before is a picture without one."""
        now = self.shot()
        for side, box in (("right", RIGHT), ("left", LEFT)):
            cut = lambda img: shrink(img.copy(*(round(v * s) for v, s in zip(box, (img.width(), img.height()) * 2))), 12, 16)
            if changed(cut(before), cut(now)) > .6:
                return side
        return ""

    def open_panel(self, spot):
        """Clicks a tower and waits for its panel."""
        self.click(AWAY)
        self.pause(.2)
        before = self.shot()
        if not self.click(spot):
            return "", before
        for _ in range(5):
            self.pause(.12)
            side = self.panel(before)
            if side:
                return side, before
        return "", before

    def close_panel(self):
        self.key("esc")
        self.pause(.25)

    def paid(self, key, was, guess):
        """Learns the real price from the money that is gone. Money that came in meanwhile makes that a little too low, so only clear cases count."""
        if self.hud_after() and guess and guess * .5 <= was - self.cash <= guess * 1.7 and self.button() == "play":
            self.memory["prices"][f"{key} {self.rounds}"] = was - self.cash

    def hud_after(self):
        n = self.hud()
        if n:
            with self.lock:
                self.cash = n[1]
        return bool(n)

    def finished(self, plan):
        """Takes a step off the plan. If the plan was thrown away meanwhile, the next one has to know about this step."""
        if self.queue and self.queue[0] is plan:
            self.queue.pop(0)
        else:
            self.turn += 1
            self.queue.clear()

    def failed(self, plan, why):
        """Something didn't work. After a few times he leaves it."""
        what = plan["name"] if plan["do"] == "place" else (plan["id"], plan["path"])
        self.misses[what] += 1
        self.fails += why != "that spot isn't free"
        self.note(f"didn't work: {plan['what']}, {why}")
        with self.lock:
            self.turn += 1
            self.queue.clear()
            if self.misses[what] >= 3 and why not in ("that spot isn't free", "something came in between"):
                self.locked.add(what)
                self.note(f"leaves {plan['what']} alone in this game: maybe it isn't unlocked")

    def dearer(self, plan):
        """Nothing happened although the money should be enough, so it probably costs more than he thinks."""
        key = plan["name"] if plan["do"] == "place" else f"{plan['name']} {plan['path']} {self.tower(plan['id'])['level'][plan['path']] + 1}"
        if not plan["price"]:    # not free after all
            self.memory["prices"].pop(f"{key} {self.rounds}", None)
            return
        most = 1.35 * self.factor() * (TOWERS[plan["name"]][1] if plan["do"] == "place" else TOWERS[plan["name"]][4][plan["path"]][self.tower(plan["id"])["level"][plan["path"]]][1])
        self.memory["prices"][f"{key} {self.rounds}"] = int(round(min(plan["price"] * 1.12, most) / 5) * 5)

    def tower(self, i):
        return next(t for t in self.towers if t["id"] == i)

    def place(self, plan):
        spot, was = plan["at"], self.cash
        self.ui.step(f"BTD6: building {plan['what']}")
        self.click(AWAY)
        self.pause(.15)
        empty = self.shot()
        self.key(TOWERS[plan["name"]][0])
        self.pause(.15)
        if not self.free(spot):
            self.click(AWAY)
            self.taken.append(spot)
            return self.failed(plan, "that spot isn't free")
        self.move(spot)
        self.pause(.15)
        held = self.held(empty, spot, plan["name"])
        if held == "red":
            self.click(AWAY)
            self.taken.append(spot)
            if plan["name"] != "dart monkey":
                self.map.setdefault("no farm" if plan["name"] in facts.SUPPORT else "tight", []).append(spot)
            return self.failed(plan, "that spot isn't free")
        if not held:
            self.click(AWAY)
            self.dearer(plan)
            return self.failed(plan, "I couldn't pick it up")
        if self.held(empty, spot, plan["name"]) != "fine":    # looked at again right before the click
            self.click(AWAY)
            return self.failed(plan, "something came in between")
        self.click(spot)
        self.pause(.3)
        self.click(AWAY)    # drops it if it's still on the mouse
        side, _ = self.open_panel(spot)
        if not side:
            self.taken.append(spot)
            if plan["name"] in facts.SUPPORT:
                self.map.setdefault("no farm", []).append(spot)
            return self.failed(plan, "that spot isn't free")
        self.close_panel()
        with self.lock:
            self.towers.append({"id": max([t["id"] for t in self.towers], default=0) + 1, "name": plan["name"], "at": spot, "level": [0, 0, 0], "wild": plan.get("wild", False)})
            self.finished(plan)
        self.misses[plan["name"]] = self.fails = 0
        self.note(f"built {plan['what']} at {spot}")
        self.paid(plan["name"], was, plan["price"])
        if plan["name"] == "sniper monkey" or not plan["price"]:    # the first one can be cheaper or free
            self.look_in_shop([plan["name"]])
        if time.time() - self.said > (20 if plan.get("wild") else 45):
            self.speak(self.clean(plan.get("say")), True)

    def upgrade(self, plan):
        tower, path, was = self.tower(plan["id"]), plan["path"], self.cash
        self.ui.step(f"BTD6: upgrading, {plan['what']}")
        side, _ = self.open_panel(tower["at"])
        if not side:
            return self.failed(plan, "its panel didn't open")
        x = .678 if side == "right" else .033
        row = (x, ROWS[path] - .04, .088, .08)
        old = shrink(self.shot(row))
        done = False
        for how in ("key", "click"):    # the game's own shortcut, and otherwise the button itself
            if how == "key":
                self.key(PATHS[path])
            else:
                self.click((x + .13, ROWS[path]))
            for _ in range(5):
                self.pause(.12)
                if changed(old, shrink(self.shot(row)), 24) > .08:
                    done = True
                    break
            if done:
                break
        if not done or not self.panel_still(side):
            self.close_all()
            self.dearer(plan)
            return self.failed(plan, "nothing changed")
        self.close_panel()
        key = f"{tower['name']} {path} {tower['level'][path] + 1}"
        with self.lock:
            tower["level"][path] += 1
            self.finished(plan)
        self.misses[(plan["id"], path)] = self.fails = 0
        self.note(f"upgraded {tower['name']} {tower['id']} to {'-'.join(map(str, tower['level']))} ({'shortcut' if how == 'key' else 'button'})")
        self.paid(key, was, plan["price"])
        if tower["level"][path] >= 4 or plan.get("wild") and tower["level"][path] >= 2:
            self.react(f"You just bought {plan['what']} for ${plan['price']}." + (" You don't need it at all. You just wanted it." if plan.get("wild") else " That's one of the strongest upgrades in the game."), "", 35)

    def panel_still(self, side):
        """The panel is still there, so what changed was the upgrade and not the whole panel closing."""
        with self.lock:
            scene = self.scene
        return self.panel(scene.scaled(self.area[2], self.area[3])) == side

    def close_all(self):
        """Closes a panel without ever opening the pause menu."""
        self.click(AWAY)
        self.pause(.25)

    # ---- the rounds
    def button(self):
        """What the button at the bottom right shows: "play" between rounds, "run" or "fast" during one, "" if he can't tell."""
        now, known = self.face(), self.memory["buttons"]
        best = min(known, key=lambda k: apart(now, known[k]), default="")
        return best if best and apart(now, known[best]) < 22 else ""

    def face(self):
        return shrink(self.shot((BUTTON[0] - .02, BUTTON[1] - .035, .04, .07)))

    def learn_button(self):
        """The first time, the model says if the game waits. After that the program compares pictures."""
        if "play" not in self.memory["buttons"]:
            got = self.ask("This is the button that starts a round. Is it one triangle (play, the game is waiting) or two triangles beside each other (fast forward, the round is running)?",
                           self.sent(self.shot((BUTTON[0] - .035, BUTTON[1] - .06, .07, .12))), {"triangles": {"type": "integer", "enum": [1, 2], "say": "1 or 2"}}, 30, 0)
            if got["triangles"] == 1:
                self.memory["buttons"]["play"] = self.face()

    def go(self):
        """Starts the round. False if nothing happened."""
        waiting = self.face()
        self.key("space")
        self.pause(.7)
        now, known = self.face(), self.memory["buttons"]
        if apart(waiting, now) < 6:
            self.note("the round didn't start")
            return False
        known.setdefault("play", waiting)
        if "fast" not in known:    # the first start ever: one press runs the round, a second one makes it fast
            self.key("space")
            self.pause(.5)
            fast = self.face()
            if apart(now, fast) > 4:
                known.update(run=now, fast=fast)
        elif self.button() == "run":
            self.key("space")
        self.save()
        return True

    def pick_bananas(self):
        """Moves the mouse around his farms, because bananas are picked up by touching them and rot after 15 seconds. With the Marketplace they come in by themselves."""
        self.picked = time.time()
        for t in [t for t in self.towers if t["name"] == "banana farm" and t["level"][2] < 3]:
            for far, many in ((.035, 6), (.06, 10), (.085, 12)):
                for k in range(many):
                    a = math.tau * k / many
                    spot = t["at"][0] + far * math.cos(a), t["at"][1] + far * math.sin(a) * 16 / 9
                    if AREA[0] < spot[0] < AREA[0] + AREA[2] and .03 < spot[1] < .97:
                        self.move(spot)
                        self.pause(.02)

    def use_abilities(self):
        """Sauda's sword and other abilities wait behind the keys 1 to 4. A key without an ability does nothing."""
        if time.time() - self.used < 9 or not (facts.tough(self.round) or self.leaks.get(self.round)):
            return
        if self.fought != self.round:
            self.fought = self.round
            self.note(f"uses his abilities in round {self.round}")
        self.used = time.time()
        for k in "1234":
            self.key(k)
            self.pause(.1)

    def talk(self):
        """A new round: he says something about the big ones, and now and then when it was quiet for long."""
        if self.leaks.get(self.round) or self.leaks.get(self.round - 1):
            return
        comes, have = facts.ROUNDS[min(self.round, len(facts.ROUNDS)) - 1], ", ".join(sorted({t["name"] for t in self.towers}))
        if self.round in (40, 63, self.rounds):
            self.react(f"Round {self.round} of {self.rounds} starts, and this comes: {comes}. You have {self.lives} lives. Your towers: {have}.", "", 20)
        else:
            self.react(f"Round {self.round} of {self.rounds} on {self.map_name or 'this map'}. {self.lives} lives and ${self.cash}. This comes: {comes}. Your towers: {have}." + (f" You love your {self.crush}." if any(t.get("wild") for t in self.towers) else ""), "", 150)

    def game(self):
        """Plays one game to its end. Returns "won" or "lost"."""
        if not self.settle():
            if max(max(c) for c in shrink(self.shot())) < 6:
                raise Quit("I only get a black picture of Bloons TD 6. Set it to windowed or borderless in its settings, and try again.")
            raise Quit("I can't read the money and the round. Play the game full screen, in 16:9, and try again.")
        scene = self.shot()
        self.map = self.which_map(scene)
        self.resume()
        self.in_map = True
        self.memory["allowed"] = 0    # the next saved game needs its own yes
        if self.map["good"] is None:
            if self.cash < self.price("dart monkey", 200):
                self.map.update(good=self.grid(), bad=[])
            else:
                self.feel_out()
                scene = self.shot()
        self.learn_button()
        hero = next((h for h in facts.HEROES if h in self.words), "") or self.memory.get("hero", "")
        self.memory["hero"] = hero
        if not self.mine:
            self.memory["rounds"] = self.rounds    # The user chose this one, so the next games are as hard as it
        self.memory["goal"], self.memory["next"] = {}, ""
        self.full = self.full or self.lives
        self.memory["last"] = self.map_name or self.memory["last"]
        self.note(f"knows: facts of {facts.VERSION}, hero {hero or 'not read'}, map {self.map_name or 'without a name'}")
        facts.POWERS["hero"] = {"hero": (), **({"camo": ()} if hero == "sauda" else {})}
        self.look_in_shop()
        with self.lock:
            self.scene = scene.scaledToWidth(1280)
        if self.crush:
            self.speak(f"Okay, let's go{' on ' + self.map_name if self.map_name else ''}. Round {self.round} of {self.rounds}.", True)
        else:
            self.speak(self.fall_for(), True)
        self.store()
        threading.Thread(target=self.think_ahead, daemon=True).start()
        blind, still, seen, hold = 0, time.time(), None, None
        while True:
            self.in_front()
            if self.read():
                blind = 0
                if self.lives == 0:    # the numbers can still be there behind the defeat screen
                    end = self.clear_up()
                    if end:
                        return end
            else:
                blind += 1
                if blind >= 2:
                    end = self.clear_up()
                    if end:
                        return end
                    self.pause(.5)
                    continue
            if self.round is not None and seen and self.round != seen[0]:
                self.talk()
            if self.round is not None and (self.round, self.cash) != seen:
                seen, still, self.blinks = (self.round, self.cash), time.time(), 0
            with self.lock:
                plan = self.queue[0] if self.queue else None
            if plan and hold and hold[0] is plan and self.round > hold[1] + (min(14, max(7, plan["price"] // 2200)) if plan.get("star") else 3):    # saving for too long
                with self.lock:
                    self.turn += 1
                    self.queue.clear()
                self.note(f"stopped saving for {plan['what']}")
                continue
            if plan and self.cash >= plan["price"]:
                hold = None
                with self.lock:
                    if not self.queue or self.queue[0] is not plan:
                        continue
                (self.place if plan["do"] == "place" else self.upgrade)(plan)
                self.store()
                if self.fails >= 2 or self.hidden:    # nothing works anymore: maybe it's over, and the numbers can still be read beside the window
                    self.fails, self.hidden = 0, False
                    end = self.clear_up()
                    if end:
                        return end
                with self.lock:
                    self.scene = self.shot().scaledToWidth(1280)
                continue
            if plan:
                hold = hold if hold and hold[0] is plan else (plan, self.round)
                self.ui.progress(f"BTD6: round {self.round}, saving for {plan['what']}, ${self.cash} of ${plan['price']}")
            waits = self.button() == "play"
            if not waits:
                self.watch_track()
                self.use_abilities()
            if time.time() - self.picked > 6 and any(t["name"] == "banana farm" for t in self.towers):
                self.pick_bananas()
            if waits and (plan or time.time() - still > 15):
                started = self.go()
                still = time.time()
                if not started:    # the button is there but does nothing: maybe the game is over
                    end = self.clear_up()
                    if end:
                        return end
            elif 9 < time.time() - still < 40 and not waits:    # no money comes in: maybe it's over, or a window is in front
                end = self.clear_up()
                if end:
                    return end
            elif time.time() - still >= 40:    # nothing moves: maybe the button looks different today
                self.note("nothing moved for 40 seconds, so he pressed space")
                self.key("space")
                still = time.time()
            self.pause(1 if plan else .4)

    def settle(self):
        """Waits until the numbers of a new game can be read."""
        for _ in range(8):
            if self.read():
                return True
            self.click(AWAY)
            self.pause(1)
        return False

    def clear_up(self):
        """The numbers can't be read, so something is in front of the map. Returns "won" or "lost" when it's over."""
        if self.free_play:
            return "won"
        what = self.sure()
        if what in ("won", "lost"):
            self.free_play = "free play mode" in self.words
            return what
        if what == "paused":
            self.key("esc")
        elif what in ("popup", "game", "other"):
            self.click(AWAY)
        elif what in ("menu", "maps", "title"):
            raise Quit("The game went back to the menu, so I stopped playing.")
        self.blinks += 1
        if self.blinks > 40:
            raise Quit("I can't see the money and the round anymore, so I stopped playing.")
        return ""

    def store(self):
        """Remembers this game, so he can go on with it later, also after Bebop was closed."""
        with self.lock:
            if not self.map or self.round is None:
                return
            self.memory["open"] = {"at": time.time(), "round": self.round, "rounds": self.rounds, "face": self.map["face"], "tries": self.tries, "halted": bool(self.halted),
                                   "towers": [{"wild": t.get("wild", False), **{k: t[k] for k in ("id", "name", "at", "level")}} for t in self.towers], "queue": [dict(q) for q in self.queue],
                                   "leaks": [[r, n] for r, n in self.leaks.items()], "crush": self.crush, "full": self.full, "taken": list(self.taken), "wish": self.wish,
                                   "mine": self.mine, "locked": [w for w in self.locked if isinstance(w, str)], "closed": [list(w) for w in self.locked if not isinstance(w, str)]}
            self.save()

    def resume(self):
        """If this is the game from before, his towers and plans are still there."""
        old = self.memory.get("open")
        self.known = self.round > 1
        same = old and old["round"] <= self.round and old["face"] == self.map["face"] and time.time() - old["at"] < 43200 and (self.round > 1 or old["halted"])
        if not same:
            return
        spot = lambda d: {**d, "at": tuple(d["at"])} if "at" in d else dict(d)
        with self.lock:
            self.towers, self.queue = [spot(t) for t in old["towers"]], [spot(q) for q in old["queue"]]
            self.leaks, self.taken, self.wish = {r: n for r, n in old["leaks"]}, [tuple(t) for t in old["taken"]], old["wish"] or self.wish
            self.locked, self.tries = {*old["locked"], *map(tuple, old["closed"])}, old["tries"]
            self.mine = self.mine or old.get("mine", False)
            self.crush, self.full = old.get("crush", ""), old.get("full", 0)
        self.note(f"goes on with {len(self.towers)} towers and {len(self.queue)} plans from before")
        self.store()

    def unpause(self):
        """Closes the pause menu that he opened himself, if it's still there."""
        menu = (self.memory.get("open") or {}).get("menu")
        if menu and apart(menu, shrink(self.shot(CENTER))) < 10:
            self.key("esc")
            self.pause(.6)

    # ---- which map
    def kind(self, name=""):
        return maps.MAPS.get(name or self.map_name, ("unknown",))[0]

    def pick_map(self):
        """The map for the next game: what the user asked for, the one he just lost on, or the next one on the way from easy to hard."""
        goal, won, lost = self.memory["goal"], self.memory["won"], self.memory["lost"]
        if goal.get("map"):
            return goal["map"]
        if self.again and self.again not in self.skip:
            return self.again
        if self.memory["next"] in maps.MAPS and self.memory["next"] not in self.skip and not goal:
            return self.memory["next"]
        beaten = Counter(self.kind(n) for n in won)
        level = next(i for i, k in enumerate(maps.KINDS) if beaten[k] < NEXT[k])
        last = maps.KINDS.index(self.kind(self.memory["last"])) if self.memory["last"] in maps.MAPS else 0
        if goal.get("kind"):
            level = maps.KINDS.index(goal["kind"])
        elif goal.get("step"):
            level = min(len(maps.KINDS) - 1, last + 1) if goal["step"] == "harder" else last
        for kind in (*maps.KINDS[level:], *maps.KINDS[:level][::-1]):
            names = [n for n, m in maps.MAPS.items() if m[0] == kind and n not in self.skip and not (goal.get("step") and n == self.memory["last"])]
            if names:
                return min(names, key=lambda n: (n in won, lost.get(n, 0) // TRIES))
        return MAP

    def dare(self):
        """After a win: the next map on the way, or one that's a kind harder already. Returns its name and what he says."""
        new = self.pick_map()
        level = maps.KINDS.index(self.kind(new))
        bold = next((n for n, m in maps.MAPS.items() if m[0] == maps.KINDS[min(level + 1, 3)] and n not in self.memory["won"] and n not in self.skip and n != new), "")
        fact = f"You just won on {self.map_name or 'this map'}: all {self.rounds} rounds, {self.lives} of {self.full} lives left."
        if self.memory["goal"] or not bold or level == 3 or self.lives < .9 * (self.full or 1):    # only after a game that went really well
            return new, self.quip(f"{fact} The next map is {new}, {self.kind(new)}.")
        got = self.ask(yours.fill(f"{fact} Which map do you play next?\n1. {new}, {self.kind(new)}: the sensible one\n2. {bold}, {self.kind(bold)}: harder, and you could lose\nSay one short line to $OWNER about it, at most 15 words."), None,
                       {"pick": {"type": "integer", "enum": [1, 2], "say": "1 or 2"}, "line": {"type": "string", "say": "what you say"}}, 80, 1, CHARACTER)
        self.memory["next"] = new = bold if got["pick"] == 2 else new
        return new, self.clean(got["line"])

    def difficulty(self, name):
        """How many rounds: as hard as the user's last choice. After two lost games on a map he learns it one step easier first."""
        steps = sorted(self.LEVELS)
        at = steps.index(self.memory.get("rounds")) if self.memory.get("rounds") in steps else 0
        return steps[at if self.memory["goal"].get("rounds") else max(0, at - self.memory["lost"].get(name, 0) // 2)]

    def beaten(self, name, rounds):
        self.memory["won"][name] = max(rounds or 0, self.memory["won"].get(name, 0))
        self.memory["lost"].pop(name, None)

    def credit(self):
        """A game that he won without noticing: The user went on with it, or closed it, in the last round."""
        old = self.memory.get("open")
        if old and old["round"] >= (old.get("rounds") or self.memory.get("rounds") or 999):
            name = next((m.get("name") for m in self.memory["maps"].values() if m["face"] == old["face"]), "")
            if name:
                self.beaten(name, old["round"])
                self.note(f"had won on {name} already")
            self.memory["open"] = None
            self.save()

    def other_game(self):
        """Did the user ask for something else than the game that is open?"""
        goal = self.memory["goal"]
        if not goal or self.mine:
            return False
        self.map_name = ""
        here = self.which_map(self.shot()).get("name", "")
        self.map_name = ""
        if goal.get("map"):
            return here != goal["map"] or goal.get("rounds", self.rounds) != self.rounds
        return bool(goal.get("step")) or goal.get("rounds", self.rounds) != self.rounds or goal.get("kind", self.kind(here or MAP)) != self.kind(here or MAP)

    def leave(self):
        """From a game back to the main menu, with the pause menu's Home button. The game saves itself after every round, so it isn't lost."""
        for _ in range(8):
            what = self.sure()
            if what in ("menu", "maps", "difficulty", "modes", "title", "loading"):
                return
            if what == "paused":
                self.click((.441, .765))
                self.pause(2.5)
                return
            if "free play mode" in self.words:
                self.click((.5, .703))    # its OK button
            elif what:
                self.key("esc")
            self.pause(.8)

    # ---- the menus
    LEVELS = {40: (.3255, .3815), 60: (.5, .3815), 80: (.673, .3815)}    # Easy, Medium and Hard, by how many rounds they have
    PLACES = {"title": (.5, .9), "menu": (.5, .866), "difficulty": (.3255, .3815), "modes": (.3276, .5565), "saved": (.5984, .6843)}

    def arrive(self):
        """Goes from wherever the game is to the map. Every click only happens after seeing the same screen twice."""
        end, chosen, last, tries, opened = time.time() + 300, False, "", 0, Counter()
        self.unpause()
        self.back = False
        while time.time() < end:
            self.in_front()
            what = self.sure()
            if not what:
                self.pause(.4)
                continue
            tries = tries + 1 if what == last else 0    # how often this screen didn't change after a click
            last = what
            if what in self.PLACES and tries >= 6:
                raise Quit(f"I'm stuck in the menus, on the screen that says \"{self.words.split(' | ')[0][:50]}\". Open a map yourself, then say \"go on\".")
            if self.back and what in ("saved", "modes", "difficulty"):
                self.key("esc")
                self.pause(1)
                continue
            if what in ("difficulty", "modes") and tries >= 2 and SAVED.search(KEPT.sub("", self.words)):
                what = "saved"    # the question lies over the difficulties
            if what == "game":
                if self.read():
                    if not self.other_game():
                        return
                    self.note(yours.fill("leaves the open game, because $OWNER asked for another one"))
                    self.leave()
                    self.fresh_game()
                elif self.free_play:
                    self.credit()
                    self.leave()
                    self.fresh_game()
                else:
                    self.click(AWAY)
            elif what == "maps":
                if self.back:
                    self.back = chosen = False
                if chosen and tries < 2:
                    pass    # it may still be opening
                elif chosen:
                    self.key("esc")    # the search found nothing: back, and once more
                    chosen, last = False, ""
                else:
                    self.credit()
                    name = self.pick_map()
                    if opened[name] >= 3:    # locked, or the search doesn't know it
                        if self.memory["goal"].get("map"):
                            self.memory["goal"] = {}
                            raise Quit(f"I couldn't open {name}. Maybe it isn't unlocked yet.")
                        self.note(f"couldn't open {name}, so he takes another one")
                        self.skip.add(name)
                        continue
                    opened[name] += 1
                    if name != self.memory.get("allowed_on"):
                        self.memory["allowed"] = 0    # an Allow is only for one map
                    self.map_name = name
                    self.ui.step(f"BTD6: choosing {name}")
                    chosen = self.choose_map(name)
            elif what in self.PLACES:
                if what == "saved" and not self.may_replace():
                    end = time.time() + 300    # his time to answer doesn't count
                    if self.back:
                        continue
                self.mine = self.mine or what == "modes"
                if tries % 2 == (0 if what == "saved" else 1) and what != "difficulty" and self.press(what):    # known places first, but the saved game's question comes in more than one form
                    pass
                else:
                    self.click(self.LEVELS[self.difficulty(self.map_name)] if what == "difficulty" else self.PLACES[what])
            elif what == "paused":
                self.key("esc")
            elif what in ("popup", "other"):
                self.click(AWAY)
            elif what in ("won", "lost"):
                self.home(what)
            self.pause(1.2)
        raise Quit(f"I got lost in the menus. Open a map yourself, then say \"go on\", and I'll take over.")

    def choose_map(self, name):
        """Types the map's name in the search box and opens it. False if the user's mouse came in between, or if another map is there."""
        for spot, wait in (((.0396, .1519), .6), ((.4339, .0463), .5)):
            if not self.free(spot):
                self.ui.aside()    # Bebop's own bar lies over the search box
            if not self.click(spot):
                return False
            self.pause(wait)
        self.in_front()
        self.pc.type(name.lower().replace("spice islands", "spice island"), lambda: bool(self.halted or self.waits or self.task.stop_flag.is_set()))
        self.pause(.9)
        got = self.ask("These are maps to choose from. What is the name of the first one, at the top left? Write nothing if there is none.", self.sent(self.shot((.13, .08, .8, .6))), {"name": {"type": "string", "say": "the name"}}, 40, 0)
        found = map_named(str(got["name"]))
        if found and found != name:
            self.note(f"looked for {name}, but the first map is {found}")
            self.key("esc")
            return False
        return self.click((.2818, .3056))

    def may_replace(self):
        """Asks before a saved game is replaced. One Allow counts until the new game has started, also after a pause. True if it was there already."""
        if time.time() - self.memory.get("allowed", 0) < 1800:
            return True
        self.at = None    # he needs the mouse for his answer
        try:
            self.task.allow(f"There's a saved game on {self.map_name or 'this map'}. Start a new one? The saved one is gone then.")
        except PermissionError as e:
            self.check()
            if "said no" not in str(e):
                raise Quit("I lost sight of the game, so I stopped.") from None
            self.noes += 1
            if self.memory["goal"].get("map") or not self.map_name or self.noes > 1:
                self.memory["goal"] = {}
                raise Quit("Okay, I left your saved game alone.") from None
            self.note(f"leaves the saved game on {self.map_name} alone and takes another map")
            self.skip.add(self.map_name)
            self.back = True
            self.pc.focus(self.win)
            self.settle_mouse()
            return False
        self.memory.update(allowed=time.time(), allowed_on=self.map_name)
        self.save()
        self.settle_mouse()
        return False

    def home(self, what):
        """From the end of a game to the main menu. Only the Home button: Continue costs Monkey Money."""
        if self.free_play:
            return self.leave()
        if what == "won":
            self.click((.5, .85))
            self.pause(1.5)
        self.click((.37, .78) if what == "won" else (.33, .75))
        self.pause(2)
        if what == "lost" and self.sure() == "lost":
            self.click((.38, .75))    # after losing in the first round it's a little to the right
            self.pause(2)

    def settle_mouse(self):
        """Waits until the user's hand is off the mouse: still for a second, and no button or Alt down (Alt+Esc would switch windows). Then he may use it himself."""
        self.at, self.waits = None, False
        last, since, told = self.pc.cursor(), time.time(), False
        start = since
        while time.time() - since < 1:
            self.pause(.1)
            now = self.pc.cursor()
            if max(abs(now[0] - last[0]), abs(now[1] - last[1])) > 8 or self.pc.pressed("mouse", "alt", "ctrl", "shift", "win"):
                last, since = now, time.time()
            if not told and time.time() - start > 1.5:
                told = True
                self.ui.progress("BTD6: waiting until your mouse is still")
        self.at = self.pc.cursor()

    def open(self):
        """Gets the game in front, and starts it if it isn't running."""
        if not self.find():
            self.ui.step("Looking for Bloons TD 6")
            game = games.exact("Bloons TD 6") or next(iter(games.find("Bloons TD 6")), None)
            if not game:
                raise Quit("I couldn't find Bloons TD 6 in Steam or Epic Games on this PC.")
            said = self.task.launch(game)
            if not game.installed or said.startswith("That didn't"):
                raise Quit(said)
            end = time.time() + 120
            while not self.find():
                if time.time() > end:
                    raise Quit("Bloons TD 6 didn't open. Open it yourself and ask me again.")
                self.pause(1)
            self.pause(6)
        self.ui.screen_mode()
        if not self.pc.focus(self.win):
            raise Quit("I couldn't bring Bloons TD 6 to the front.")
        self.pause(.6)
        self.area = self.pc.inside(self.win)
        if self.area[3] < 500 or abs(self.area[2] / self.area[3] - 16 / 9) > .04:
            raise Quit("I need Bloons TD 6 in full screen, or in a window with a 16:9 size like 1920 x 1080.")

    def learn(self):
        """After a lost game he thinks about why, and keeps one sentence for the next time."""
        towers = "\n".join(f"- {t['name']} {'-'.join(map(str, t['level']))}" for t in self.towers) or "- none"
        leaks = ", ".join(f"round {r}: {n}" for r, n in self.leaks.items()) or "all at once"
        got = self.ask(f"You lost the game in round {self.round} of {self.rounds}. Your towers:\n{towers}\nLives lost: {leaks}.\n"
                       + "\n".join([f"Bloons in round {self.round}: {facts.ROUNDS[min(self.round or 1, len(facts.ROUNDS)) - 1]}."] + [f"What was missing: a tower that {facts.KINDS[k]}. {why}" for f, k, _, why in facts.missing(self.towers, self.round or 1, self.rounds)]) + "\nThe towers you can build: " + ", ".join(TOWERS) + ".\nWhy did you lose, and what will you do differently next time?",
                       None, {"why": {"type": "string", "say": "one short sentence"}, "next_time": {"type": "string", "say": "one short sentence, something you can do in the game"}}, 160, .4)
        lesson = " ".join(str(got["next_time"]).split())[:200]
        gaps = facts.missing(self.towers, self.round or 1, self.rounds)
        weak = [t for t in self.towers if t["name"] != "hero" and sum(t["level"]) < 2]
        if gaps:    # what is certain counts more than what the model thinks of
            lesson = "Have a tower that " + " and one that ".join(facts.KINDS[k] for _, k, _, _ in gaps) + f" before round {max(1, min(self.leaks, default=self.round or 1) - 2)}."
        elif len(weak) > 5:
            lesson = f"Upgrade more. {len(weak)} of the {len(self.towers)} towers had almost no upgrades."
        self.map["learned"] = (self.map.get("learned", []) + [f"(lost in round {self.round}) {lesson}"])[-6:]
        return " ".join(str(got["why"]).split())[:200], lesson

    def play(self):
        """The whole thing. Returns what he says at the end."""
        self.task.playing = self
        self.note("---- starts")
        try:
            self.open()
            self.settle_mouse()
            threading.Thread(target=self.watch, daemon=True).start()
            while True:
                self.arrive()
                end = self.game()
                name = self.map_name
                self.in_map, n = False, self.tries
                self.over.set()    # the planner of this game
                self.memory["games"] = (self.memory["games"] + [{"at": f"{datetime.now():%Y-%m-%d %H:%M}", "map": name, "end": end, "round": self.round, "of": self.rounds,
                                                                 "towers": [[t["name"], t["level"]] for t in self.towers]}])[-50:]
                self.memory["open"] = None
                self.note(f"{end} in round {self.round}")
                self.new_goal(self.began)
                if end == "won":
                    self.wins, self.again = self.wins + 1, ""
                    if name:
                        self.beaten(name, self.rounds)
                    self.save()
                    said = f"I won{' on ' + name if name else ''}! All {self.rounds} rounds, with {self.lives} lives left."
                    if self.wins >= WINS:
                        return f"{said} {self.quip(said)}".strip() + (f" That was {WINS} in a row, so I'm taking a break." if WINS > 1 else "")
                    new, line = self.dare()
                    self.speak(f"{said} {line} Next is {new}, {self.kind(new)}.", True)
                    self.pause(3)
                    self.home("won")
                    self.over = threading.Event()
                    self.fresh_game()
                    self.tries = 1
                    continue
                self.again = name
                if name:
                    self.memory["lost"][name] = self.memory["lost"].get(name, 0) + 1
                why, lesson = self.learn()
                self.save()
                if n >= TRIES:
                    return f"I lost again, in round {self.round}. That was try {n}, so I'm taking a break. Next time: {lesson}"
                line = self.quip(f"You lost on {name or 'this map'} in round {self.round} of {self.rounds}. Why: {why} You try again now.", why)
                self.speak(f"I lost in round {self.round}. {line} One more try.", True)
                self.pause(3)
                self.home("lost")
                self.over = threading.Event()
                self.fresh_game()
                self.tries = n + 1
        except Quit as q:
            self.note(f"stops: {q}")
            if not self.halted:
                self.store()
            return str(q)
        finally:
            self.over.set()
            self.done.set()
            self.save()
            self.note(f"---- ends after {self.ask.n} requests to the local model, {self.ask.took / max(1, self.ask.n):.2f} s each")
            self.task.trail += [("btd6", r) for r in self.rows[-12:]]
