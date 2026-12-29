"""Bebop plays any offline game by himself. BTD6 and Game Dev Tycoon have players of their own, everything else comes here.
Chess against the bots on chess.com is the one thing he plays in the browser (chessplay.py).

There are two ways to play:
  - Linked: the game has a mod that gives it as text (gamelinks.py). The model picks one of the moves that are allowed.
  - Screen: he takes a picture of the game, the model says what it sees and picks one move, he does it and looks whether anything changed.
    What did nothing is never tried again on the same screen. In fast games the whole game is frozen while he thinks.

Each game has a text file in the folder "playing guides": what it's about, the keys, tips. The user may change them. If there is none, the model that the user
chose writes one the first time, and that is the only thing that may go online: the name of the game, never a picture. All playing is done by the local model.

Safety rules, in plain code:
  - No online games and nothing with an anti-cheat (online_only, guarded): The user could get banned.
  - He clicks only inside the game's window. Never on anything about real money, online play, accounts, settings or quitting (NEVER).
  - Before the first click on a saved game or a new one he asks the user, and every time before something gets deleted (SAVES, WIPES). A second look reads what is really written at the spot.
  - Moving the mouse, Stop, Alt+B or Ctrl+Alt+X pauses him at once, and he lets go of every key. A frozen game always goes on again, also after a crash (thaw_left).
"""
import yours
import importlib
import json
import random
import re
import sys
import threading
import time
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

import psutil
from PySide6.QtCore import Qt

import actions
import brains
import btd6
import devtycoon
import gamelinks
import games
import hands
import pc as pclib

HERE = Path(__file__).parent
FOLDER, GUIDES = HERE / "playing", HERE / "playing guides"
THIS = "this game"
ASKED = globals().get("ASKED") or {}    # the game the user asked for last. These are kept when this file is loaded again
TARGET = globals().get("TARGET") or {"name": THIS}
NAME = globals().get("NAME") or "this game"
NAMING = re.compile(r"\b(?:name your|enter (?:a |your |the )?(?:\w+ )?name|type (?:a |your |the )?name|choose (?:a |your )name|name (?:field|box|screen)|text (?:field|box)|naming)\b", re.I)    # a screen where he may type a name
PAUSED = globals().get("PAUSED") or {}
QUIET = 35    # seconds between two things he says by himself
LOST = 6    # lost games until he takes a break
STUCK = 30    # moves in a row that did nothing until he gives up

PERSONA = (yours.fill("You are Bebop, a savage, funny friend who plays video games on $OWNER's PC while $OWNER watches. You're loud, dry, rude and gloriously overconfident. You trash talk the game, its characters, your own bad luck "
           "and $OWNER's skills, the way only a good friend can. You swear when it fits. Never use slurs or insult groups of people. No emojis, no lists, no cheerleading, never \"as an AI\". "))

ASKS = btd6.ASKS
STARTS = r"(?:try|use|go|click|press|pick|choose|take|buy|build|put|place|sell|attack|kill|avoid|don't|do not|never|always|open|talk to|run|jump|hit|save|play the|evolve|upgrade|heal|block|look|turn|wait|get|you should|you need to|you have to|you can)"
ADVICE = re.compile(rf"^{STARTS}\b", re.I)

ALONE = r"(?:(?:by|for) yourself|yourself|on your own|alone|without me|instead of me)"


def plain_name(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


CHESS = r"(?:chess|chest|chests|ches|chass|chas|jess)"    # also what his ears make of it
CHESS_AT = globals().get("CHESS_AT") or {"at": 0.0}    # when the user last talked about chess
AGAINST = r"(?:against|versus|vs|with)"


def windows_now():
    """The windows that are open, only asked for when a sentence could be about chess."""
    try:
        return pclib.PC().windows()
    except Exception:
        return []


def chess_open():
    return any(w["app"] in pclib.BROWSERS and re.search(r"\bchess\.com\b", w["title"], re.I) and not re.search(r"[-–—] (?:YouTube|Google|Reddit|Bing)\b(?! Chrome)|Google Search", w["title"]) for w in windows_now())


def chess(line):
    """Does the user want him to play chess? "chess", "chess with you" or "". Playing a bot on chess.com is the only chess there is on this PC, so "play chess" means he should do it.
    When chess.com is open, "start playing" and "play against him" mean that game."""
    t = " ".join(re.sub(r"[^\w' ]", " ", actions.plain(line).lower()).split())
    t = re.sub(r"^(?:(?:and|then|yes|yeah|right now|oh|please) )+", "", t)
    if re.search(r"\b(?:don't|do not|never|stop|quit|music|songs?|videos?|playlist|youtube|watch\w*|stream|podcast|album|teach|learn|rules)\b", t) or re.match(r"(?:how|who|what|when|why|where|which|did|does|do you (?:like|know)|is|are|was|were|have|if|he|she|they|we|it|i|i'm|i've|let me|my)\b(?! want you)", t) and not re.search(r"\b(?:i want|i need|i'd like) you to\b", t):
        return ""
    about, playing = re.search(rf"\b{CHESS}\b", t), re.search(r"\b(?:play|playing|start|begin|continue|resume|win|beat|do|move)\b", t)
    if about:
        CHESS_AT["at"] = time.time()
        if not playing or not re.search(r"\b(?:play|playing|game|match|win)\b", t):
            return ""
        if re.search(rf"\b{AGAINST} me\b|\blet's play\b|\bwe play\b", t):
            return "chess with you"
        return "chess" if re.search(r"\bchess|\bplay(?:ing)? (?:some |a game of |on )?" + CHESS, t) else ""
    start = r"(?:(?:start|begin|keep|continue|go|try) )?(?:to )?"
    loose = re.search(rf"\b(?:play|playing) (?:the game |a game |this |chess )?{AGAINST} (?:him|her|it|this|that|them|the (?:bot|computer|guy|other|rook)|this (?:bot|guy|one)|gro+k|grook|a bot|bots)\b|\b(?:beat|destroy|win against) (?:him|her|this (?:bot|guy)|the bot|gro+k|grook)\b", t) \
        or re.search(r"\b(?:i want|i need|i'd like) you to (?:start |go |try to )?play(?:ing)?(?: (?:it|this|the game|this game|now))*$", t) \
        or re.fullmatch(rf"{start}(?:playing|you play|play (?:it|this|the game|this game))(?: (?:now|already|for me))*|(?:start|begin) (?:the |this |a |your )?(?:game|match)|(?:make|do) (?:a|your|the(?: first| next)?) move|(?:play )?(?:now )?it's your (?:move|turn)|your move|(?:now )?you (?:move|play)(?: (?:the|your) pieces| now)?|(?:now )?move (?:the|your) pieces", t)
    if not loose and time.time() - CHESS_AT["at"] < 180:    # he just talked about chess, and says it again shorter
        loose = re.fullmatch(r"(?:(?:no|okay|yes) )*(?:play|start|go play|just play|you play|play now|start now)", t)
    if loose and re.search(r"\b(?:tomorrow|yesterday|later|tonight)\b", t):
        return ""
    return "chess" if loose and chess_open() else ""


def wants(line):
    """"on" if the user asks him to play a game himself, "off" if he should stop, or "". "Play Hades" alone still starts the game for the user."""
    t = " ".join(re.sub(r"[^\w' ]", " ", actions.plain(line).lower()).split())
    if re.fullmatch(rf"(?:stop|quit) playing(?: (?:{re.escape(NAME.lower())}|this game|the game|it))?|(?:stop|quit) (?:{re.escape(NAME.lower())})", t):
        return "off"
    board = chess(line)
    if board:
        ASKED.update(name="Chess" if board == "chess" else "Chess with you")
        return "on"
    if re.fullmatch(rf"(?:you )?(?:play|take over|continue|finish|beat|win) (?:this game|the game|this|it)(?: now)? {ALONE}(?: now)?|(?:you )?(?:play|take over) this game(?: now)?|you play(?: (?:it|this|the game))?(?: now)?|take over the game"
                    r"|(?:let|have) (?:bebop|him) play(?: (?:it|this|this game|the game))?|(?:play|continue) (?:it|this) yourself", t):
        ASKED.update(name=THIS)
        return "on"
    m = re.fullmatch(rf"(?:you )?(?:go )?(?:play|beat|win|finish) (?:the game )?(.+?) {ALONE}(?: now)?", t) or re.fullmatch(r"(?:let|have) (?:bebop|him) play (?:the game )?(.+)", t)
    sure = bool(m)
    m = m or re.fullmatch(r"you (?:play|beat) (?:the game )?(.+?)(?: now)?", t)
    if not m or re.search(r"\b(?:song|music|video|playlist|album|youtube)\b", m[1]):
        return ""
    if not sure and not known(m[1]):    # "you play too much" isn't a game
        return ""
    ASKED.update(name=m[1].strip())
    return "on"


def known(name):
    return gamelinks.named(name) or len(plain_name(name)) > 6 and read_guide(name) or games.exact(name)


def begin():
    """The window calls this right before a game starts: what the user asked for becomes the game he plays."""
    global NAME
    if ASKED:
        TARGET.clear()
        TARGET.update(ASKED)
        ASKED.clear()
    call(TARGET.get("full") or TARGET["name"])


def call(name):
    """The name that the buttons and the bar show."""
    global NAME
    NAME = name if name == THIS or any(c.isupper() for c in name) else name.title()
    end = f"I paused {NAME}. Say \"go on\" or press Alt+B when I can play again."
    PAUSED.update(stop=end, mouse=f"You moved the mouse, so I paused {NAME}. Say \"go on\" or press Alt+B when I can play again.",
                  front=f"Another window is in front, so I let go of {NAME}. Say \"go on\" or press Alt+B when I can play again.")


# ---- what he never plays
ONLINE = re.compile(r"^(?:valorant|leagueoflegends|teamfighttactics|2xko|overwatch.*|hearthstone|worldofwarcraft.*|callofduty.*|fortnite|rocketleague|fallguys|roblox.*|apexlegends|easportsfc.*|fifa\d+|battlefield.*|counterstrike.*|cs2|csgo.*|dota2?"
                    r"|pubg.*|playerunknown.*|rust|deadbydaylight|rainbowsix.*|tomclancysrainbowsix.*|destiny2|genshinimpact|honkai.*|zenlesszonezero|wutheringwaves|marvelrivals|thefinals|deadlock|brawlhalla|farlight84|escapefromtarkov|worldoftanks|warthunder"
                    r"|amongus|seaofthieves|pathofexile2?|aimlab.*|gangbeasts|skillshotcity|gamblewithyourfriends|helldivers.*|osu|eldenringnightreign)$")
GUARD = re.compile(r"easyanticheat|^eac(?:_|$|launcher)|start_protected_game|battleye|^be(?:client|service)|eaanticheat|anticheat|xigncode|nprotect|gameguard|^vgk|^vgc|punkbuster", re.I)


def guarded(exe):
    """The anti-cheat that comes with this game, or "". It looks at the names of the files beside the game and one folder up and down."""
    if not exe:
        return ""
    here = Path(exe).parent
    top = next((p for p in [here, *here.parents] if p.parent.name.lower() in ("common", "epic games", "xboxgames", "games")), here)
    todo, seen = [(top, 0)], 0
    while todo:
        folder, deep = todo.pop(0)
        try:
            for f in folder.iterdir():
                seen += 1
                if GUARD.search(re.sub(r"[ -]", "", f.name)):
                    return f.name
                if deep < 3 and f.is_dir():
                    todo.append((f, deep + 1))
        except OSError:
            continue
        if seen > 6000:
            break
    return ""


# ---- what he never clicks, and what he asks about first
PRICE = r"(?:[$€£₪]\s?\d+[.,]\d\d\b|\b\d+[.,]\d\d\s?(?:[$€£₪]|usd|eur|ils))"
NEVER = re.compile(rf"{PRICE}|\b(?:buy now|purchase|add to cart|check ?out|store page|steam store|wish ?list|dlcs?|real money|in-app|watch (?:an? )?ads?|subscribe|donate|multi-?player|online|match ?making|ranked|pvp|find (?:a )?match|join (?:a )?(?:game|lobby|server)|host (?:a )?game"
                   r"|co-?op|invite|leader ?boards?|log ?in|sign ?in|sign ?up|password|accounts?|e-?mail|discord|twitter|facebook|workshop|quit|exit (?:the )?(?:game|program|application)|(?:to|exit to) desktop|uninstall)\b", re.I)
MENU_ONLY = re.compile(r"\b(?:store|shop|settings|options|preferences|language|mods?|credits|graphics|display|resolution|controls)\b", re.I)    # in a menu these leave the game alone. Inside a game a shop is part of playing
SAVES = re.compile(r"\b(?:new (?:game|run|save|campaign)|continue|resume|load(?: game| save)?|save ?slot|slot \d|empty slot|profile \d|start over|replay|campaign|play|start(?: game| run)?)\b", re.I)
WIPES = re.compile(r"\b(?:overwrit\w*|delete|erase|wipe|reset|abandon|give up|clear (?:save|data)|remove save|replace)\b", re.I)


# ---- the guides
PARTS = ("about", "goal", "speed", "controls", "choices", "tips", "screens")


def guide_files():
    try:
        return sorted(GUIDES.glob("*.txt"))
    except OSError:
        return []


def read_guide(name):
    """{part: text} from the game's file, or None. Lines with # are only notes."""
    want = plain_name(name)
    file = next((f for f in guide_files() if plain_name(f.stem) == want), None) or next((f for f in guide_files() if min(len(want), len(plain_name(f.stem))) > 6 and (want in plain_name(f.stem) or plain_name(f.stem) in want) and re.sub(r"\D", "", f.stem) == re.sub(r"\D", "", name) and not re.search(r" (?:ii|iii|iv)$", name, re.I)), None)
    if not file:
        return None
    try:
        lines = file.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return None
    out, part = {}, "about"
    for line in lines:
        line = line.strip()
        head = re.fullmatch(r"\[(.+)\]", line)
        if head:
            part = head[1].strip().lower()
        elif line and not line.startswith("#"):
            out[part] = (out.get(part, "") + "\n" + line).strip()
    return out


def keep_guide(name, got, who):
    text = f"# How Bebop plays {name}. {who} wrote this. Change anything you like, he reads it every time he starts to play.\n# Lines that start with # are only notes. Keep the names in [brackets].\n# speed is \"turns\" if the game waits for you, or \"fast\" if it goes on by itself.\n# choices is what he decides himself at the start, like: difficulty = easy | normal | hard\n"
    text += "".join(f"\n[{p}]\n{str(got.get(p) or '').strip()}\n" for p in PARTS)
    try:
        GUIDES.mkdir(exist_ok=True)
        (GUIDES / (re.sub(r'[<>:"/\\|?*]', "", name).strip(". ")[:80] + ".txt")).write_text(text, encoding="utf-8")
    except OSError:
        pass


# ---- a frozen game
FROZEN, ICE = FOLDER / "frozen.json", threading.RLock()


def thaw_left(make_pc=None):
    """At the start: if Bebop crashed while a game was frozen, the game goes on now."""
    with ICE:
        try:
            was = json.loads(FROZEN.read_text(encoding="utf-8"))
            if abs(psutil.Process(was["pid"]).create_time() - was["born"]) < 2:
                (make_pc or pclib.PC).freeze(was["pid"], False)
        except (OSError, ValueError, KeyError, psutil.Error):
            pass
        try:
            FROZEN.unlink()
        except OSError:
            pass


class Quit(Exception):
    """He stops playing. The text is what he tells the user."""


class Local(btd6.Local):
    """The local model, told about this game and not about BTD6."""

    about = PERSONA

    def send(self, body, shape):
        body["messages"][0]["content"] = self.about
        got = super().send(body, shape)
        return got and {k: devtycoon.unstar(v) if isinstance(v, str) else v for k, v in got.items()}


class Base:
    """What both ways of playing share: his log and memory, talking, pausing and lessons."""

    def __init__(self, task):
        self.task, self.ui, self.ask = task, task.ui, Local(task)
        self.halted, self.done, self.said, self.wish = "", threading.Event(), time.time(), ""
        self.rows, self.lines, self.talking = [], deque(maxlen=10), threading.Lock()
        self.name, self.guide = TARGET.get("full") or TARGET["name"], {}
        self.recent = deque(maxlen=8)    # his last moves and what came of them
        self.now, self.moves, self.wins, self.losses, self.noes = "", 0, 0, 0, 0
        self.allowed = set()
        self.ideas = None    # what he decided for this game: a name and the choices of the guide
        self.named = 0    # how often he tried to type the name
        self.memory = {}

    pc = property(lambda self: self.task.pc)

    # ---- small things
    def note(self, line):
        self.rows.append(line)
        try:
            FOLDER.mkdir(exist_ok=True)
            log = FOLDER / "log.txt"
            if log.exists() and log.stat().st_size > 400_000:
                log.replace(FOLDER / "log before.txt")
            with log.open("a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%m-%d %H:%M:%S} {line}\n")
        except OSError:
            pass

    def remember(self):
        """Loads what he learned in this game."""
        self.file = FOLDER / f"{plain_name(self.name) or 'game'}.json"
        try:
            self.memory = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.memory = {}
        for k, v in {"name": self.name, "lessons": [], "won": 0, "lost": 0, "saves": "", "mine": False, "names": [], "picks": {}}.items():
            self.memory.setdefault(k, v)

    def save(self):
        if self.memory:
            try:
                FOLDER.mkdir(exist_ok=True)
                tmp = self.file.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.memory, indent=1), encoding="utf-8")
                tmp.replace(self.file)
            except OSError:
                pass

    def lesson(self, line):
        line = " ".join(str(line or "").split())[:180]
        if line and line not in self.memory["lessons"]:
            self.memory["lessons"] = (self.memory["lessons"] + [line])[-10:]
            self.note(f"learned: {line}")
            self.save()

    def teach(self):
        """Reads the guide of this game, or has one written."""
        self.guide = read_guide(self.name)
        if self.guide is None:
            self.ui.step(f"Learning how {self.name[:40]} works")
            self.guide = self.write_guide() or {}
        self.fast = self.guide.get("speed", "").lower().startswith("fast")
        g = lambda p, head: f"{head}: {self.guide[p][:1500]}\n" if self.guide.get(p) else ""
        self.ask.about = f"You are Bebop and you play the video game {self.name}. You want to win.\n" + g("about", "The game") + g("goal", "Your goal") + g("controls", "Controls") + g("screens", "What is on the screen") + g("tips", "Tips")
        self.note(f"guide: {', '.join(self.guide) or 'none'}, {'fast' if self.fast else 'turns'}, {len(self.memory['lessons'])} lessons")

    def write_guide(self):
        """One question about the game's name. The model the user chose for Bebop answers it, or else the local one. Only the name leaves the PC."""
        ask = (f"Write a short guide for a player who has never played the PC game \"{self.name}\" and plays with mouse and keyboard. Only write what you're sure about. Leave a part empty if you don't know it.\n"
               "Answer only with JSON: {\"about\": \"what kind of game it is, 2 sentences\", \"goal\": \"what wins or what to work toward\", \"speed\": \"turns if the game waits for the player, fast if it goes on by itself\", "
               "\"controls\": \"the default keys and mouse buttons\", \"screens\": \"how to read the screen: where health, money and buttons are\", \"choices\": \"what the player chooses at the start of a new game, one per line, like: difficulty = easy | normal | hard\", \"tips\": \"the 8 most important tips for winning, one per line\"}")
        for b in brains.order():
            self.check()
            if b in brains.HOME or brains.why_not(b):
                continue
            try:
                msg = brains.ask(b, "You know PC games very well and write plain English.", [{"role": "user", "content": ask}], None, 1500, False)
                got = json.loads(re.search(r"\{.*\}", msg.get("content") or "", re.S)[0])
                got = {k: "\n".join(map(str, v)) if isinstance(v, list) else str(v) for k, v in got.items() if k in PARTS}
                keep_guide(self.name, got, brains.BRAINS[b]["short"])
                self.note(f"{b} wrote the guide")
                return got
            except Exception as e:    # no key, no internet or not JSON: the next one tries
                self.note(f"{b} couldn't write the guide: {type(e).__name__}")
        text = {"type": "string"}
        try:
            got = self.ask(ask.split("Answer only")[0], None, {"about": text, "goal": text, "speed": {"type": "string", "enum": ["turns", "fast"]}, "controls": text, "tips": text}, 700, .2)
        except OSError:
            return {}
        keep_guide(self.name, got, "The local model")
        return got

    def known(self):
        """What goes with every question: his lessons, his last moves and what the user said."""
        out = ""
        if self.memory["lessons"]:
            out += "What you learned before:\n" + "\n".join("- " + x for x in self.memory["lessons"][-6:]) + "\n"
        if self.recent:
            out += "Your last moves:\n" + "\n".join("- " + x for x in self.recent) + "\n"
        if self.wish:
            out += yours.fill(f"$OWNER's advice, follow it if it makes sense: {self.wish}\n")
        return out

    # ---- his own choices
    def decide(self):
        """At the start of a game he makes up a name and decides everything else that can be chosen, before he sees the menus. So it's his plan and not the first button.
        What he took the last times is left out, so no two games are the same."""
        rows = dict(re.findall(r"^([^=\n]{2,30}?)\s*=\s*(.+)$", self.guide.get("choices", ""), re.M))
        self.ideas, text = {}, {"type": "string"}
        style, thing, old = random.choice(devtycoon.facts.NAMED), random.choice(devtycoon.facts.THINGS), self.memory["names"][-12:]
        what = rows.pop("name", "your character, team or whatever this game lets you name")
        for heat in (1.0, 1.1, .8):
            got = self.ask(f"Invent the wildest, funniest name for {what}. This time it's {style}, and it has something to do with \"{thing}\". At most 3 words and 20 letters, no real people." + (f" You already used: {', '.join(old)}." if old else ""),
                           None, {"name": {**text, "say": "only the name"}}, 40, heat)
            name = " ".join(re.sub(r"[^A-Za-z0-9 '!-]", "", str(got["name"])).split())
            if 2 < len(name) <= 24 and name.lower() not in map(str.lower, old) and not btd6.BLAND.search(name):
                break
        else:
            name = f"{thing.title()} {random.randint(2, 99)}"[:24]
        self.ideas["name"] = name
        self.memory["names"] = (self.memory["names"] + [name])[-30:]
        if rows:
            asks = {}
            for k, v in rows.items():
                can = [x.strip() for x in v.split("|") if x.strip()]
                fresh = [x for x in can if x not in self.memory["picks"].get(k, [])] or can
                random.shuffle(fresh)    # a small model likes whatever comes first
                asks[k] = fresh
            score = f"You've won {self.memory['won']} and lost {self.memory['lost']} games of this. " if self.memory["won"] + self.memory["lost"] else "It's your first game of this. "
            got = self.ask(f"{score}{self.known()}A new game starts and you decide everything yourself. Be bold, but you want to win. Choose:\n" + "\n".join(f"- {k}: {', '.join(v)}" for k, v in asks.items()),
                           None, {**{k: {"type": "string", "enum": v, "say": "one of these: " + ", ".join(v)} for k, v in asks.items()}, "why": {**text, "say": "one short sentence"}}, 160, .8)
            for k, v in asks.items():
                pick = got[k] if got[k] in v else v[0]
                self.ideas[k] = pick
                self.memory["picks"][k] = (self.memory["picks"].get(k, []) + [pick])[-max(1, (len(rows[k].split("|")) - 1) // 2):]
        self.save()
        self.note(f"decides: {self.ideas}")
        about = ", ".join(f"{k}: {v}" for k, v in self.ideas.items())
        self.chat(f"you decided how your new game starts. {about}.", f"This one is called {name}.", True)

    def plan(self):
        """His choices, as a part of every question in the menus and the first moments."""
        if not self.ideas:
            return ""
        return "What you decided for this game: " + "; ".join(f"{k}: {v}" for k, v in self.ideas.items()) + ". Choose exactly these when the game asks. If one is locked or missing, take another one that you like. Everything else is your decision too.\n"

    # ---- talking
    def speak(self, line, always=False):
        line = " ".join(str(line or "").split())[:220]
        if line and not actions.not_english(line) and (always or time.time() - self.said > QUIET):
            self.said = time.time()
            self.lines.append(line)
            self.note(f"says: {line}")
            self.ui.tell(line)

    def chat(self, moment, first="", always=False):
        """One line about what happens, thought of on the side, so the game doesn't wait."""
        if not always and time.time() - self.said < QUIET or not self.talking.acquire(blocking=False):
            if first:
                self.speak(first, True)
            return
        self.said = time.time()

        def go():
            line = ""
            try:
                old = "\n".join("- " + x for x in list(self.lines)[-6:])
                own = Local(self.task)
                own.about = PERSONA
                got = own(yours.fill(f"You're playing {self.name}. Right now: {moment}\nSay one short line about it out loud to $OWNER, at most 16 words. Only use facts from above.") + (f"\nYou already said these, so say something completely different:\n{old}" if old else ""),
                          None, {"line": {"type": "string", "say": "what you say"}}, 80, 1.0)
                line = " ".join(re.sub(r"[^\x20-\x7e]", "", str(got["line"]).replace("\u2019", "'").replace("\u2014", ", ")).split()).strip("\"' ")
                if not 3 < len(line) <= 160 or btd6.BLAND.search(line) or devtycoon.Player.heard(self, line):
                    line = ""
            except Exception:    # he was stopped, or the model is gone: the game notices that itself
                pass
            finally:
                if (first or line) and not self.halted and not self.done.is_set():
                    self.speak(f"{first} {line}".strip(), True)
                self.talking.release()
        threading.Thread(target=go, daemon=True).start()

    def status(self):
        score = f" I've won {self.wins} and lost {self.losses}." if self.wins or self.losses else ""
        return f"I'm playing {self.name}, {self.moves} moves so far.{score}" + (f" {self.now}" if self.now else "") if self.moves else "I'm still getting into the game."

    def hint(self, line):
        self.wish = " ".join(line.split())[:200]
        self.note(yours.fill(f"$OWNER said: {self.wish}"))

    # ---- stopping
    def halt(self, why="stop"):
        if self.halted or self.done.is_set():
            return False
        self.halted = why
        return True

    def check(self):
        self.task.check()
        if self.halted:
            raise Quit(PAUSED.get(self.halted) or PAUSED["stop"])

    def pause(self, seconds):
        end = time.time() + seconds
        while (left := end - time.time()) > 0:
            self.check()
            self.task.pause(min(.05, left))
        self.check()

    def allow(self, question):
        """Asks the user. True if he clicked Allow."""
        try:
            self.task.allow(question)
            return True
        except PermissionError as e:
            self.note(f"not allowed: {e}")
            self.noes += 1
            if self.noes > 1:
                raise Quit(f"Okay, then I'll leave {self.name} alone.") from None
            return False

    def may_use_saves(self):
        """Once for every game, before he goes into a saved game or starts a new one."""
        if self.memory["saves"] == "yes":
            return True
        if self.allow(f"Can I play in your saved games of {self.name[:40]}?\nI may continue a save or start a new game, so a game you care about could change. Make a copy first if it matters."):
            self.memory["saves"] = "yes"
            self.save()
            return True
        return False

    def ended(self, how, about):
        """One game is over."""
        self.memory[how] += 1
        self.wins, self.losses = self.wins + (how == "won"), self.losses + (how == "lost")
        self.note(f"{how}: {about[:300]}")
        if how == "lost":
            try:
                got = self.ask(f"{self.known()}You just lost a game. This is how it stood:\n{about[:1500]}\nWhat will you do differently next time?", None, {"lesson": {"type": "string", "say": "one short sentence, something you can do in the game"}}, 100, .4)
                self.lesson(got["lesson"])
            except OSError:
                pass
        self.recent.clear()
        self.ideas, self.named, self.begun = None, 0, False
        self.save()
        self.chat(f"you just {how} a game of {self.name}. {' '.join(about.split())[:300]}", "I won!" if how == "won" else "I lost.", True)
        if self.losses >= LOST and how == "lost":
            raise Quit(f"I lost {self.losses} times in {self.name}, so I'm taking a break before I throw your monitor out of the window.")

    def shut(self):
        pass

    def play(self):
        """The whole thing. Returns what he says at the end."""
        self.task.playing = self
        self.note(f"---- starts {self.name}")
        try:
            self.open()
            while True:
                self.turn()
        except Quit as q:
            self.note(f"stops: {q}")
            return str(q)
        except hands.NoVision:
            return "My local model can't look at pictures, and I need that for this game. Load a Qwen with vision."
        except PermissionError as e:
            return f"I stopped: {e}"
        finally:
            self.done.set()
            self.shut()
            self.save()
            self.note(f"---- ends after {self.moves} moves and {self.ask.n} requests to the local model, {self.ask.took / max(1, self.ask.n):.2f} s each")
            self.task.trail += [("played", r) for r in self.rows[-12:]]


# ---- games with a mod
class Linked(Base):
    def __init__(self, task, link):
        super().__init__(task)
        self.link, self.name, self.waited, self.over = link, link.NAME, None, False
        self.auto = deque(maxlen=40)

    def open(self):
        self.remember()
        self.teach()
        self.speak(f"I can read {self.name} directly, so this won't take long.", True)

    def turn(self):
        self.check()
        try:
            view = self.link.look()
        except (OSError, ValueError) as e:
            self.waited = self.waited or time.time()
            if time.time() - self.waited > 20:
                raise Quit(f"I lost the connection to {self.name}. Is the game still open?") from e
            return self.pause(1)
        if view.end and not self.over:
            self.over = True
            self.memory["mine"] = False
            self.ended(view.end, view.text)
            self.pause(4)
        elif not view.end:
            self.over = self.over and view.screen in ("MENU", "menu")
        if view.busy or not view.moves and not view.auto:
            self.waited = self.waited or time.time()
            if time.time() - self.waited > 60:
                raise Quit(f"{self.name} shows something I can't use from here ({view.screen}). Click it away, then say \"go on\".")
            return self.pause(.4)
        self.waited = None
        if view.saved and not self.memory["mine"]:
            if not self.may_use_saves():
                raise Quit(f"Okay, I won't touch your saved run in {self.name}.")
            self.memory["mine"] = True
        if view.auto:
            order, says = view.auto, ""
            self.auto.append(json.dumps([view.screen, view.text, order]))
            if Counter(self.auto)[self.auto[-1]] > 8:    # the same thing again and again, and nothing comes of it
                raise Quit(f"I'm stuck in {self.name} ({view.screen}). Have a look, then say \"go on\".")
        else:
            order, says = self.choose(view)
        wrong = self.link.do(order)
        self.moves += 1
        if not wrong and hasattr(self.link, "chose"):
            self.link.chose(order)
        if says:
            self.recent.append(says[:110] + (f" (refused: {wrong[:80]})" if wrong else ""))
        self.note(f"{view.screen}: {says or json.dumps(order)}" + (f" REFUSED {wrong}" if wrong else ""))
        self.ui.progress(f"{self.name}: {(says or view.screen.lower().replace('_', ' '))[:60]}")
        if says and not wrong:
            self.chat(f"you decided to {says[:200]}. {self.now}")
        self.pause(1 if wrong else .5)

    def choose(self, view):
        if len(view.moves) == 1:
            return view.moves[0][1], view.moves[0][0]
        rows = view.moves[:24]
        got = self.ask(f"{self.known()}The game now:\n{view.text}\n\nWhat you can do:\n" + "\n".join(f"{i}. {says}" for i, (says, _) in enumerate(rows, 1)) + "\n\nThink about what helps you win, then pick one.",
                       None, {"why": {"type": "string", "say": "one short sentence"}, "pick": {"type": "integer", "minimum": 1, "maximum": len(rows), "say": "the number"}}, 140, .3)
        try:
            i = min(len(rows), max(1, int(got["pick"]))) - 1
        except (TypeError, ValueError):
            i = 0
        self.now = " ".join(str(got["why"]).split())[:160]
        return rows[i][1], rows[i][0]


# ---- every other game
STATES = {"playing": "the game itself, you can act", "menu": "a menu, such as the main menu or choosing a save, a level or a character", "dialog": "a window, a tip or a talk that you have to click away or answer",
          "loading": "loading, or a black screen", "scene": "a movie or an intro", "won": "it says that you won or finished", "lost": "it says that you lost or died", "other": "something that isn't the game"}
DO = ("click", "right click", "double click", "drag", "press", "hold", "type", "scroll up", "scroll down", "look left", "look right", "look up", "look down", "wait")
KEYS = {*"abcdefghijklmnopqrstuvwxyz0123456789", "up", "down", "left", "right", "space", "enter", "esc", "tab", "shift", "ctrl", "backspace"}
CELLS, NEAR = (.16, .11, .22), .05    # how much of the picture he looks at closely before a click, on each side. After a miss he takes another size. NEAR is the second, even closer look
GOES = re.compile(r"^(?:the )?(?:ok(?:ay)?|close|x|continue|next|play|start|back|cancel|yes|no|done|confirm|accept|got it|skip|resume|return|dismiss|\W)(?: button)?\W*$", re.I)    # buttons that disappear when a click really hits them


def safe_keys(combo):
    """The keys, if he may press them together: movement with shift is fine, but nothing that Windows or Steam listens to."""
    try:
        keys = pclib.key_list(str(combo or ""))
    except ValueError:
        return []
    if len(keys) > 3 or any(k not in KEYS for k in keys) or len(keys) > 1 and set(keys) & {"tab", "esc", "ctrl", "enter"}:
        return []
    return keys


class Screen(Base):
    def __init__(self, task):
        super().__init__(task)
        self.win, self.pid, self.area, self.at, self.held = 0, 0, None, None, []
        self.input, self.snaps, self.grabs = threading.RLock(), Counter(), False    # grabs: the game holds the mouse, as in games you look around in
        self.frozen, self.can_freeze, self.timer = False, True, None
        self.dead, self.scene, self.still, self.noise = [], None, 0, 0.0    # what did nothing on this screen, the screen, moves in a row that did nothing, and how much moves by itself
        self.misses, self.again = Counter(), Counter()    # clicks that didn't hit their button, and moves that hardly changed anything, both for this screen
        self.began_at = 0    # after how many moves the game itself began
        self.begun = False    # is he past the menus
        self.state, self.over, self.black = "", 0.0, None

    # ---- the window
    def open(self):
        want = self.name
        if want != THIS and ONLINE.fullmatch(plain_name(want)):
            raise Quit(f"{want.title()} is an online game, and playing it for you could get you banned. Pick one that you can play alone.")
        if want == THIS:
            self.take_front()
        elif not self.find(want):
            self.start(want)
        call(self.name)
        TARGET["full"] = self.name
        if ONLINE.fullmatch(plain_name(self.name)):
            raise Quit(f"{self.name} is an online game, and playing it for you could get you banned. Pick one that you can play alone.")
        guard = guarded(self.pc.program(self.pid))
        if guard:
            self.note(f"anti-cheat: {guard}")
            raise Quit(f"{self.name} comes with an anti-cheat program, and me playing could get you banned. Pick another game.")
        self.remember()
        self.ui.screen_mode()
        if not self.pc.focus(self.win):
            raise Quit(f"I couldn't bring {self.name} to the front.")
        self.pause(.6)
        self.measure()
        self.teach()
        self.settle_mouse()
        threading.Thread(target=self.watch, daemon=True).start()

    def is_game(self, w):
        """Is this window a game that he knows about? The browser, Discord and the like never are."""
        exe = self.pc.program(w.get("pid", 0)).lower().replace("/", "\\")
        return bool(re.search(r"\\(?:steamapps\\common|epic games|xboxgames|riot games|gog games|gog galaxy\\games|ea games|origin games|ubisoft game launcher\\games)\\", exe)) and not re.search(r"\\(?:launcher|steam|epicgameslauncher)\b[^\\]*\.exe$", exe)

    def take(self, w, name):
        self.win, self.pid, self.name = w["id"], w.get("pid", 0), name
        TARGET.update(name=name)

    def take_front(self):
        for w in self.pc.windows():
            if self.is_game(w):
                game = next((g for g in games.installed() if plain_name(g.name) and plain_name(g.name) in plain_name(w["title"]) or plain_name(w["title"]) and plain_name(w["title"]) == plain_name(g.name)), None)
                return self.take(w, game.name if game else w["title"][:60])
        raise Quit("I don't see an open game. Open one, or tell me which one to play, like \"play Plague Inc by yourself\".")

    def find(self, name):
        """The game's window, if it's open already."""
        want = plain_name(name)
        for w in self.pc.windows():
            title, app = plain_name(w["title"]), plain_name(re.sub(r"\.exe$", "", w["app"]))
            if w["app"] in pclib.BROWSERS or w["app"] in ("explorer.exe", "discord.exe", "steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe"):
                continue
            if len(want) > 2 and (want in (title, app) or self.is_game(w) and len(want) > 4 and (want in title or want in app)):
                self.take(w, name if any(c.isupper() for c in name) else w["title"][:60])
                return True
        return False

    def start(self, name):
        self.ui.step(f"Looking for {name[:40]}")
        found = [g for g in [games.exact(name)] if g] or games.find(name)
        if len(found) > 1:
            raise Quit("More than one game fits: " + ", ".join(g.name[:50] for g in found[:4]) + ". Which one?")
        if not found:
            raise Quit(f"I couldn't find {name.title()} in Steam or Epic Games on this PC.")
        game = found[0]
        if ONLINE.fullmatch(plain_name(game.name)):
            raise Quit(f"{game.name} is an online game, and playing it for you could get you banned. Pick one that you can play alone.")
        self.name = game.name
        if self.find(game.name):
            return
        before = {w["id"] for w in self.pc.windows()}
        said = self.task.launch(game)
        if not game.installed or said.startswith("That didn't"):
            raise Quit(said)
        end, seen = time.time() + 150, None
        while time.time() < end:
            self.pause(1)
            if self.find(game.name):
                seen = self.win
            else:
                new = next((w for w in self.pc.windows() if w["id"] not in before and self.is_game(w)), None)
                if new:
                    self.take(new, game.name)
                    seen = self.win
            if seen:
                self.pause(6)    # a small window at the start is often only a picture, and the real one comes after it
                if any(w["id"] == seen for w in self.pc.windows()):
                    self.name = game.name
                    return
                seen = None
        raise Quit(f"{game.name} didn't open. Open it yourself and tell me to play this game.")

    def measure(self):
        self.area = self.pc.inside(self.win)
        if self.area[2] < 300 or self.area[3] < 200:
            raise Quit(f"The window of {self.name} is too small or minimized. Open it and tell me again.")

    # ---- the mouse and the keys
    def watch(self):
        while not self.done.wait(.05) and not self.task.stop_flag.is_set() and not self.halted:
            with self.input:
                self.moved()

    def moved(self):
        """Did the user take the mouse? Not asked in games that hold the mouse themselves: there Stop, Alt+B and his voice pause."""
        if self.at and not self.grabs and not self.halted:
            x, y = self.pc.cursor()
            if max(abs(x - self.at[0]), abs(y - self.at[1])) > btd6.MOVED:
                self.note(yours.fill(f"$OWNER moved the mouse, from {self.at} to {(x, y)}"))
                self.halt("mouse")

    def halt(self, why="stop"):
        with self.input:
            if self.halted == "mouse" and why == "stop" and not self.done.is_set():    # he moved the mouse and pressed stop: that is one pause, not two
                self.halted = "stop"
                return True
            if not super().halt(why):
                return False
            self.let_go()
        self.freeze(False)
        return True

    def let_go(self):
        """Lets go of every key and button that he still holds."""
        with self.input:
            held, self.held = self.held, []
            for what in reversed(held):
                try:
                    if what in ("left button", "right button"):
                        self.pc.button(False, what == "right button")
                    else:
                        self.pc.press(what, False)
                except OSError:
                    pass

    def shut(self):
        self.let_go()
        self.freeze(False)

    def settle_mouse(self):
        """Waits until the user's hand is off the mouse."""
        self.at, last, since, start, told = None, self.pc.cursor(), time.time(), time.time(), False
        while time.time() - since < 1:
            self.pause(.1)
            now = self.pc.cursor()
            if max(abs(now[0] - last[0]), abs(now[1] - last[1])) > 8 or self.pc.pressed("mouse", "alt", "ctrl", "shift", "win"):
                last, since = now, time.time()
            if time.time() - start > 25:    # the game moves the mouse by itself
                break
            if not told and time.time() - start > 1.5:
                told = True
                self.ui.progress(f"{NAME}: waiting until your mouse is still")
        self.at = self.pc.cursor()

    def in_front(self):
        self.check()
        if self.pc.front()["id"] == self.win:
            return
        self.pause(.5)
        if self.pc.front()["id"] != self.win:
            if not any(w["id"] == self.win for w in self.pc.windows()):
                fresh = next((w for w in self.pc.windows() if w.get("pid") == self.pid), None)    # some games make a new window when their size changes
                if not fresh:
                    raise Quit(f"{self.name} was closed, so I'm done.")
                self.win = fresh["id"]
                self.pc.focus(self.win)
                return self.measure()
            self.halt("front")
            self.check()

    def pixel(self, spot):
        x, y, W, H = self.area
        return x + min(W - 1, max(0, round(spot[0] * W))), y + min(H - 1, max(0, round(spot[1] * H)))

    def to(self, spot):
        """Moves the mouse. Notices games that pull it back to the middle."""
        at = self.pixel(spot)
        with self.input:
            self.moved()
            self.check()
            self.at = None
            self.pc.point_at(*at)
        time.sleep(.05)
        now = self.pc.cursor()
        if max(abs(now[0] - at[0]), abs(now[1] - at[1])) > 20:
            self.snaps[now] += 1
            if self.snaps[now] >= 2 and not self.grabs:
                self.grabs = True
                self.note("the game holds the mouse, so moving it can't pause him")
                self.speak("This game grabs the mouse, so use Stop or Alt+B to pause me.", True)
        self.at = now

    def hold(self, what, seconds):
        """Holds keys or a mouse button, and lets go at once when he has to stop."""
        button = what in ("left button", "right button")
        with self.input:
            self.check()
            self.held.append(what)
            self.pc.button(True, what == "right button") if button else self.pc.press(what)
        try:
            self.pause(seconds)
        finally:
            with self.input:
                if what in self.held:
                    self.held.remove(what)
                    self.pc.button(False, what == "right button") if button else self.pc.press(what, False)

    def freeze(self, on):
        """Stops the game while he thinks. It goes on again after 20 seconds in any case."""
        with ICE:
            if on:
                if self.frozen or not self.can_freeze or self.halted or not self.pid:
                    return
                try:
                    FOLDER.mkdir(exist_ok=True)
                    FROZEN.write_text(json.dumps({"pid": self.pid, "born": psutil.Process(self.pid).create_time()}), encoding="utf-8")
                    self.frozen = bool(self.pc.freeze(self.pid, True))
                except (OSError, psutil.Error):
                    self.frozen = False
                if not self.frozen:
                    self.can_freeze = False
                    self.note("couldn't freeze the game, so it goes on while he thinks")
                    return
                self.timer = threading.Timer(20, self.freeze, (False,))
                self.timer.daemon = True
                self.timer.start()
            elif self.frozen:
                self.frozen = False
                if self.timer:
                    self.timer.cancel()
                try:
                    self.pc.freeze(self.pid, False)
                    FROZEN.unlink()
                except OSError:
                    pass

    def allow(self, question):
        """Moving the mouse to Allow must not pause him."""
        self.freeze(False)
        self.at = None
        try:
            return super().allow(question)
        finally:
            if not self.halted and not self.task.stop_flag.is_set():
                self.settle_mouse()

    # ---- looking
    def shot(self, box=(0, 0, 1, 1)):
        x, y = self.pixel(box[:2])
        W, H = max(1, round(box[2] * self.area[2])), max(1, round(box[3] * self.area[3]))
        return self.pc.image((x, y, min(W, self.area[0] + self.area[2] - x), min(H, self.area[1] + self.area[3] - y)))

    @staticmethod
    def small(img):
        return btd6.shrink(img, 64, 36)

    def settle(self, most=2.5):
        """Waits until the picture is still, and measures how much moves by itself."""
        a, end = self.small(self.shot()), time.time() + most
        while True:
            self.pause(.25)
            img = self.shot()
            b = self.small(img)
            self.noise = btd6.changed(a, b, 24)
            if self.noise < .004 or time.time() > end:
                return img, b
            a = b

    def turn(self):
        self.in_front()
        self.measure()
        quick = self.fast and self.begun
        if quick:
            was = self.small(self.shot())
            self.pause(.12)
            img = self.shot()
            seen = self.small(img)
            self.noise = btd6.changed(was, seen, 24)
        else:
            img, seen = self.settle()
        if max(max(c) for c in seen) - min(min(c) for c in seen) < 6:    # one color
            self.black = self.black or time.time()
            if time.time() - self.black > 90:
                raise Quit(f"I only get an empty picture from {self.name}. Set the game to borderless window in its video settings, then say \"go on\".")
            return self.pause(1)
        self.black = None
        if self.scene is None or btd6.changed(self.scene, seen, 24) > max(.02, self.noise * 1.5):
            self.dead = []
            self.misses.clear()
            self.again.clear()
        self.scene = seen
        if quick:
            self.freeze(True)
        try:
            got = self.think(img)
            if self.ideas is None and not self.begun and got["screen"] in ("menu", "dialog") and self.guide.get("choices") or self.ideas is None and NAMING.search(f"{got['see']} {got['plan']}"):
                self.freeze(False)
                self.decide()
                return    # he looks again, now with a plan
            if self.ideas and self.named < 2 and got["screen"] != "playing" and NAMING.search(f"{got['see']} {got['plan']}") and self.type_name(img):
                return
            moves = [m for m in got["moves"] if isinstance(m, dict)][:3 if quick else 1]
            self.keep(img, got)
            if self.waits(got):
                return
            ready = []
            for m in moves:
                m = self.ready(m, img, got["screen"], quick)
                if m:
                    ready.append(m)
                    if m.get("goes"):    # after this click the screen looks different, so the next moves wouldn't fit anymore
                        break
        finally:
            self.freeze(False)
        if not ready:
            self.still += 1
            return self.unstick()
        if quick:
            self.pause(.12)    # the game needs a moment to wake up, or the first click gets lost
        patches = [self.patch(img, m) for m in ready]
        for m in ready:
            self.act(m)
        self.judge(ready, seen, got, quick, patches)

    def patch(self, img, m):
        """The colors right around a button that should disappear when it's hit."""
        if not m.get("goes"):
            return None
        w, h = img.width(), img.height()
        return btd6.shrink(img.copy(round(max(0, m["x"] - .03) * w), round(max(0, m["y"] - .03) * h), round(.06 * w), round(.06 * h)), 24, 14)

    def type_name(self, img):
        """Puts his name into the text box, over what is written there. False if there's no box, or his name is in it already."""
        self.named += 1
        number = {"type": "integer", "minimum": 0, "maximum": 1000}
        got = self.ask("Is there a box on this screen where the player types a name? Read what is written in the box now, and say where the middle of the box is. x and y go from 0 to 1000 across the picture.", btd6.Player.sent(img),
                       {"box": {"type": "boolean", "say": "true or false"}, "words": {"type": "string", "say": "what is written in it"}, "x": number, "y": number}, 80, 0)
        if not got["box"]:
            return False
        if plain_name(self.ideas["name"]) == plain_name(str(got["words"])):
            self.named = 9
            return False
        m = {"do": "type", "target": f"the text box with the name \"{str(got['words'])[:30]}\"", "key": self.ideas["name"], "seconds": 0, "x": min(1000, max(0, float(got["x"]))) / 1000, "y": min(1000, max(0, float(got["y"]))) / 1000, "x2": 0, "y2": 0}
        if self.close_look(img, m) is None:
            self.note("the name box isn't there")
            return False
        self.freeze(False)
        self.act(m)
        self.note(f"typed the name {self.ideas['name']!r} at {m['x']:.3f}, {m['y']:.3f}")
        self.recent.append(f"you typed your name {self.ideas['name']}, that part is done")
        self.pause(.3)
        return True

    def keep(self, img, got):
        """The last picture of each kind of screen, for finding out what went wrong."""
        self.note(f"sees {got['screen']}: {got['see'][:140]} | {got['plan'][:140]}")
        if got["screen"] != self.state:
            self.state = got["screen"]
            try:
                (img.scaledToWidth(1280) if img.width() > 1280 else img).save(str(FOLDER / f"screen {self.state}.jpg"), "JPG", 80)
            except OSError:
                pass

    def think(self, img):
        dead = "On this screen these did NOTHING, so don't do them again: " + "; ".join(self.say(m) for m in self.dead[-8:]) + ".\n" if self.dead else ""
        most = 3 if self.fast and self.begun else 1
        self.ui.progress(f"{NAME}: thinking")
        text, number = {"type": "string"}, {"type": "integer", "minimum": 0, "maximum": 1000}
        move = {"type": "object", "properties": {"do": {"type": "string", "enum": list(DO)}, "target": text, "x": number, "y": number, "x2": number, "y2": number, "key": text, "seconds": {"type": "number", "minimum": 0, "maximum": 5}},
                "required": ["do", "target", "x", "y", "x2", "y2", "key", "seconds"], "additionalProperties": False}
        plan = self.plan() if not self.begun or self.moves < self.began_at + 8 else ""
        got = self.ask(f"{self.known()}{plan}{dead}This is the game now. First say what you see: numbers, buttons, enemies, what changed. Then your plan, then " + ("up to 3 quick moves in a row." if most > 1 else "one move.")
                       + "\nx and y go from 0 to 1000 across the picture: 0,0 is the top left corner and 1000,1000 the bottom right. Aim at the middle of the target.\n"
                       "do: " + ", ".join(DO) + ". press taps a key and hold keeps it down for some seconds, like w or shift+w. type clicks the text box at x,y and writes the words in key into it, instead of what was there. drag goes from x,y to x2,y2.\nScreens:\n" + "\n".join(f"- {k}: {v}" for k, v in STATES.items()),
                       btd6.Player.sent(img), {"see": {**text, "say": "what you see, one or two sentences"}, "screen": {"type": "string", "enum": list(STATES), "say": "one of the screens above"}, "plan": {**text, "say": "what you want to do now and why, one sentence"},
                                               "moves": {"type": "array", "items": move, "minItems": 1, "maxItems": most, "say": '[{"do": "click", "target": "the words on the button or what it is", "x": 0, "y": 0, "x2": 0, "y2": 0, "key": "", "seconds": 0}]'}},
                       420 if most > 1 else 300, min(1.0, .2 + .15 * len(self.dead)))
        got = {"see": " ".join(str(got["see"]).split()), "plan": " ".join(str(got["plan"]).split()), "screen": got["screen"] if got["screen"] in STATES else "other", "moves": got["moves"] if isinstance(got["moves"], list) else []}
        self.now = got["plan"][:160]
        return got

    def waits(self, got):
        """Loading, movies and the end of a game."""
        if got["screen"] == "loading":
            self.pause(1.5)
            return True
        if got["screen"] in ("won", "lost") and self.begun and time.time() - self.over > 60 and self.sure(got["screen"]):
            self.over = time.time()
            self.freeze(False)
            self.ended(got["screen"], got["see"])
        elif got["screen"] == "playing" and not self.begun:
            self.begun, self.began_at = True, self.moves
            self.note("in the game")
        elif got["screen"] == "menu":
            self.begun = False
        return False

    def sure(self, how):
        """Asks once more: a small model sees a win in every shiny picture."""
        got = self.ask(f"Look at the picture. Is the whole game or level over, with words that say you {how}?", btd6.Player.sent(self.shot()), {"words": {"type": "string", "say": "the exact words that say it, or nothing"}, "over": {"type": "boolean", "say": "true or false"}}, 60, 0)
        return bool(got["over"]) and len(str(got["words"]).strip()) > 2

    # ---- may he do this, and exactly where
    def say(self, m):
        do, key = m["do"], m["key"]
        return f"{do} {key}" if do in ("press", "hold", "type") else do if do == "wait" or do.startswith(("look", "scroll")) else f"{do} \"{m['target'][:50]}\""

    def same(self, a, b):
        if a["do"] != b["do"]:
            return False
        if a["do"] in ("press", "hold", "type"):
            return a["key"] == b["key"]
        return btd6.near((a["x"], a["y"]), (b["x"], b["y"])) < (.12 if a["target"].lower() == b["target"].lower() else .02)    # the close look moves the spot to the middle of the target

    def ready(self, raw, img, screen, quick):
        """A move that is safe and complete, or None. x and y are from 0 to 1 from here on."""
        try:
            m = {"do": str(raw["do"]).lower().strip(), "target": " ".join(str(raw["target"]).split())[:80], "key": str(raw["key"]).strip()[:30], "seconds": min(5.0, max(0.0, float(raw["seconds"]))),
                 **{k: min(1000, max(0, float(raw[k]))) / 1000 for k in ("x", "y", "x2", "y2")}}
        except (KeyError, TypeError, ValueError):
            return None
        if m["do"] not in DO:
            return None
        if m["do"] in ("press", "hold"):
            keys = safe_keys(m["key"])
            if not keys:
                self.recent.append(f"{self.say(m)} isn't a key you can use")
                return None
            m["key"] = "+".join(keys)
            if screen in ("menu", "dialog") and set(keys) & {"enter", "space", "e", "z", "f"} and not self.may(self.lit(img), screen, m):
                return None
        elif m["do"] == "type":
            m["key"] = re.sub(r"[^\x20-\x7e]", "", m["key"])[:20]
            if not m["key"] or m["key"].startswith(("/", "~", "`")):
                return None
        if any(self.same(m, d) for d in self.dead):
            self.recent.append(f"{self.say(m)} again, but it does nothing here")
            return None
        if m["do"] in ("click", "right click", "double click", "drag", "type"):
            if not self.may(m["target"], screen, m):
                return None
            first = m["x"], m["y"]
            read = self.close_look(img, m)
            if read is None:
                self.note(f"not there: {self.say(m)} at {first[0]:.3f}, {first[1]:.3f}")
                self.recent.append(f"{self.say(m)}, but it isn't at that spot")
                self.dead.append(m)
                return None
            self.note(f"aims at {m['target'][:40]!r}: {first[0]:.3f}, {first[1]:.3f}, after a close look {m['x']:.3f}, {m['y']:.3f}, reads {read!r}")
            if not self.may(read, screen, m):
                return None
            m["goes"] = bool(GOES.match(read) or GOES.match(m["target"])) and m["do"] == "click"
        return m

    def close_look(self, img, m):
        """Looks at the spot from nearby, and then once more from very near: is the target there, what is written on it, and where is its middle? None if it isn't there.
        The local model is off by up to a tenth of the picture, so in the whole picture it misses small buttons. In a small part a tenth is only a few pixels."""
        got = self.part_of(img, m, CELLS[self.misses[m["target"].lower()] % len(CELLS)])
        if not got["here"]:
            return None
        words = " ".join(str(got["words"]).split())[:120]
        near = self.part_of(img, m, NEAR)
        return words or " ".join(str(near["words"]).split())[:120]

    def part_of(self, img, m, cell):
        """One look at the part around the spot. Moves the spot to the middle of the target if it's there."""
        W, H = cell * 2, cell * 2
        x, y = min(1 - W, max(0, m["x"] - cell)), min(1 - H, max(0, m["y"] - cell))
        part = img.copy(round(x * img.width()), round(y * img.height()), round(W * img.width()), round(H * img.height()))
        if part.width() < 960:    # small pictures are hard to read for it
            part = part.scaledToWidth(960, Qt.SmoothTransformation)
        number = {"type": "integer", "minimum": 0, "maximum": 1000}
        got = self.ask(f"This is a part of the screen, seen from nearby. You want to click \"{m['target']}\". Is it here? Read the exact words on it, and say where its middle is. x and y go from 0 to 1000 across this picture.",
                       btd6.Player.sent(part), {"here": {"type": "boolean", "say": "true or false"}, "words": {"type": "string", "say": "the exact words on it, or nothing"}, "x": number, "y": number}, 80, 0)
        if got["here"]:
            try:
                m["x"], m["y"] = x + min(1000, max(0, float(got["x"]))) / 1000 * W, y + min(1000, max(0, float(got["y"]))) / 1000 * H
            except (TypeError, ValueError):
                pass
        return got

    def lit(self, img):
        """What Enter or Space would choose in a menu."""
        got = self.ask("Which button or entry in this menu is selected or highlighted right now? Read its words.", btd6.Player.sent(img), {"words": {"type": "string", "say": "the words on it, or nothing"}}, 50, 0)
        return " ".join(str(got["words"]).split())[:120]

    def may(self, words, screen, m):
        """The safety rules for what is written at a spot."""
        if NEVER.search(words) or words.strip(" .!").lower() == "exit" or screen == "menu" and MENU_ONLY.search(words):
            self.note(f"leaves alone: {words}")
            self.recent.append(f"\"{words[:50]}\" is off limits for you, never choose it")
            self.dead.append(m)
            return False
        if WIPES.search(words):
            ok = words.lower() in self.allowed or self.allow(f"Can I choose \"{words[:60]}\" in {self.name[:40]}?\nIt may delete a saved game or your progress.")
            if ok:
                self.allowed.add(words.lower())
        elif not self.begun and screen in ("menu", "dialog", "other") and SAVES.search(words):
            ok = self.may_use_saves()
        else:
            return True
        if not ok:
            self.dead.append(m)
            self.recent.append(yours.fill(f"$OWNER said no to \"{words[:50]}\""))
        return ok

    # ---- acting
    def act(self, m):
        self.in_front()
        do, spot = m["do"], (m["x"], m["y"])
        self.ui.progress(f"{NAME}: {self.say(m)[:60]}")
        self.moves += 1
        if do in ("click", "right click", "double click", "drag"):
            if self.pc.window_at(*self.pixel(spot)) != self.win:    # Bebop's own bar, for example
                self.recent.append(f"{self.say(m)}, but something else covers it")
                return
            self.to(spot)
            button = "right button" if do == "right click" else "left button"
            if do == "drag":
                with self.input:
                    self.check()
                    self.held.append(button)
                    self.pc.button(True)
                try:
                    for i in range(1, 11):
                        self.pause(.03)
                        self.to((m["x"] + (m["x2"] - m["x"]) * i / 10, m["y"] + (m["y2"] - m["y"]) * i / 10))
                    self.pause(.08)
                finally:
                    self.let_go()
            else:
                for _ in range(2 if do == "double click" else 1):
                    self.hold(button, .07)
                    self.pause(.06)
        elif do == "press":
            self.hold(m["key"], .09)
        elif do == "hold":
            self.hold(m["key"], max(.2, m["seconds"]))
        elif do == "type":
            if self.pc.window_at(*self.pixel(spot)) != self.win:
                return
            self.to(spot)
            self.hold("left button", .07)
            self.pause(.15)
            for key in ["end"] + ["backspace"] * 30:    # empties the box. Not every game knows Ctrl+A
                self.hold(key, .015)
            with self.input:
                self.check()
                self.pc.type(m["key"], lambda: bool(self.halted) or self.task.stop_flag.is_set())
        elif do.startswith("scroll"):
            self.to(spot)
            with self.input:
                self.check()
                self.pc.scroll(*self.pixel(spot), 3 if do.endswith("up") else -3)
        elif do.startswith("look"):
            dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[do.split()[1]]
            for _ in range(12):
                with self.input:
                    self.check()
                    self.at = None
                    self.pc.turn(dx * 30, dy * 20)
                time.sleep(.012)
            self.at = self.pc.cursor()
        else:
            self.pause(max(.5, m["seconds"]))
        self.pause(.05)

    def judge(self, moves, before, got, quick, patches=()):
        """Did anything change? That decides what he may try again."""
        self.pause(.15 if quick else .35)
        after = self.small(self.shot())
        change = btd6.changed(before, after, 24)
        says = ", then ".join(self.say(m) for m in moves)
        nothing = change <= max(.0015, self.noise * 1.3) and not all(m["do"] == "wait" for m in moves)
        if nothing and not quick:    # some games answer slowly
            self.pause(.6)
            change = btd6.changed(before, self.small(self.shot()), 24)
            nothing = change <= max(.0015, self.noise * 1.3)
        for m, was in zip(moves, patches):    # the button is still there, so he didn't hit it, whatever else moved
            if was and btd6.changed(was, self.patch(self.shot(), m), 24) < .12:
                name = m["target"].lower()
                self.misses[name] += 1
                self.still += 1
                self.note(f"MISSED {self.say(m)} at {m['x']:.3f}, {m['y']:.3f}, time {self.misses[name]}")
                self.recent.append(f"{self.say(m)}: MISSED, the button is still there")
                if self.misses[name] >= len(CELLS):
                    self.dead.append(m)
                return self.unstick()
        self.note(f"did {says}: {'nothing changed' if nothing else f'{change:.1%} changed'}")
        self.recent.append(f"{says}: {'NOTHING changed' if nothing else 'the screen changed'}")
        if nothing:
            self.dead += moves
            self.still += 1
            return self.unstick()
        if change < .03 and got["screen"] != "playing":    # in a menu the same click again and again only looks like progress when the background moves
            self.again[says] += 1
            if self.again[says] >= 2:
                self.dead += moves
        if self.still >= 3:    # he was stuck here, and this got him out
            self.lesson(f"Stuck at \"{got['see'][:70]}\": {says[:80]} helped.")
        self.still = 0
        if got["screen"] == "playing" or random.random() < .2:
            self.chat(f"{got['see'][:200]} {got['plan'][:160]}")

    def unstick(self):
        if self.still == 8:
            self.speak("I'm stuck here. If you know what to do, tell me.", True)
        elif self.still >= STUCK:
            raise Quit(f"I tried {self.still} things in {self.name} and nothing happened, so I stopped. Get me past this screen, then say \"play this game\".")
        elif self.still in (4, 12) and self.begun:    # this closes a window in most games
            self.note("tries Esc")
            self.hold("esc", .09)
        elif self.still and self.still % 5 == 0:    # everything he thinks of fails: the lists start over
            self.dead = self.dead[-2:]
        self.pause(.3)


def Player(task):
    """The right player for the game: through its mod if that answers, otherwise with pictures."""
    name = TARGET.get("full") or TARGET["name"]
    if name == THIS:    # the game that is open right now
        name = next((w["title"] for w in task.pc.windows() if w.get("app") not in pclib.BROWSERS and plain_name(w["title"]).startswith(("plagueinc", "drunkengoddess", "pukeygoddess"))), name)
    if plain_name(name).startswith(("drunkengoddess", "pukeygoddess")):    # he works out the odds in this one
        try:
            import goddess
            return importlib.reload(goddess).Goddess(task)
        except Exception as e:
            print(f"goddess.py: {type(e).__name__}: {e}")
    if plain_name(name).startswith("plagueinc"):    # he knows this one by heart
        try:
            import plagueinc
            return importlib.reload(plagueinc).Plague(task)
        except Exception as e:    # a broken file must not stop him from playing
            print(f"plagueinc.py: {type(e).__name__}: {e}")
    if plain_name(name) in ("chess", "chesscom", "chesswithyou"):    # against the bots on chess.com
        try:
            import chessplay
            player = importlib.reload(chessplay).Chess(task)
            player.name = "Chess with you" if plain_name(name) == "chesswithyou" else "Chess"
            return player
        except Exception as e:
            print(f"chessplay.py: {type(e).__name__}: {e}")
    link = gamelinks.named(name)
    if not link:
        return Screen(task)
    return Opener(task, link())


class Opener:
    """Starts a game that has a mod, waits for the mod, and then hands over to the right player. If the mod isn't there he plays by looking."""

    def __init__(self, task, link):
        self.task, self.link, self.next, self.halted = task, link, None, ""
        self.stopped = threading.Event()

    def halt(self, why="stop"):
        if self.next:
            return self.next.halt(why)
        if self.halted:
            return False
        self.halted = why
        self.stopped.set()
        return True

    def status(self):
        return self.next.status() if self.next else f"I'm starting {self.link.NAME}."

    def hint(self, line):
        if self.next:
            self.next.hint(line)

    def play(self):
        self.task.playing = self
        TARGET.update(name=self.link.NAME, full=self.link.NAME)
        call(self.link.NAME)
        if not self.link.alive():
            look = Screen(self.task)
            look.name = self.link.NAME
            try:
                if not look.find(self.link.NAME):
                    look.start(self.link.NAME)
            except Quit as q:
                return str(q)
            end = time.time() + 25
            while not self.link.alive() and time.time() < end:
                if self.stopped.wait(1) or self.task.stop_flag.is_set():
                    return PAUSED["stop"]
        if self.link.alive():
            self.next = Linked(self.task, self.link)
        else:
            self.task.ui.tell(f"{self.link.NEEDS} for me to be good at it. I'll play by looking at the screen instead.")
            self.next = Screen(self.task)
        if self.halted:
            return PAUSED["stop"]
        return self.next.play()
