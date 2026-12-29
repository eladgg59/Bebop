"""Bebop plays Game Dev Tycoon by himself, with only the model on this PC. Nothing here goes online.

A small mod inside the game ("mod/bebop.js") writes what the game shows to devtycoon/state.json, and presses the button that
is asked for in devtycoon/orders.json. So he needs no mouse, no keys and no pictures, and the user can use the PC while he plays.

What is Bebop's own choice, through the local model: which of the well fitting topics and genres he makes a game of (or a sequel), its name,
the name of his company, and what to answer when something happens in the story. What plain code does, so that he's good at it: the sliders
(devtycoon_facts.py), size, platforms, publishers, features, research, engines, training, hiring, new offices and the money rules.
Not built: the two labs of the biggest office, and what needs them (AAA games, online games, his own console).

Money rule: he keeps enough for the next months (KEEP), so one bad game doesn't end the company. An answer with a price
that breaks this isn't even offered to the model. It's all money inside the game; the shop and the links to websites are never touched.
"""
import yours
import difflib
import json
import random
import re
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import actions
import btd6
import devtycoon_facts as facts
import games
import hands

FOLDER = Path(__file__).parent / "devtycoon"
KEEP = 5    # months of costs that stay in the bank
QUIET, CHATTY = 12, 28    # seconds between two lines at least, and after this much silence he says something by himself while a game is being made
FRESH = 4    # seconds. Older than this, the game or the mod isn't running
FINE = {"ok", "okay", "close", "continue", "next", "done", "great", "thanks"}
# His character is the one of the Discord Bebop, without the group chat. The user asked for it on 2026-12-26: chaotic, but good at the game.
# So code keeps only good moves, and the model picks the most chaotic one of those.
# Who he is while he plays stands in "game persona.txt", which the user can change. It's read again at every "play".
ABOUT = facts.PERSONA + " Write swear words out in full, never with stars. Keep the facts and numbers you're given right. " + facts.TIPS + " "
NAME = "Game Dev Tycoon"
AWAY = "I can't reach Game Dev Tycoon. Is it open, and is \"Bebop plays\" turned on in its Mods menu? After turning it on the game has to be started again."
OLD = "I learned new tricks for Game Dev Tycoon, but the game still runs the old part. Please close the game and start it again, then tell me to play."
PAUSED = {"stop": "I paused Game Dev Tycoon. Say \"go on\" or press Alt+B when I can play again."}
ADVICE = re.compile(r"\b(?:topics?|genres?|platforms?|sequels?|consoles?|engines?|research|hire|reviews?|(?:next|new) game)\b|^(?:make|name|call) (?:it|a|an|the|your)\b", re.I)
ASKS = re.compile(r"\bhow(?:'s| is| are| many| much)\b.*\b(?:going|game|doing|money|cash|fans?|company|it)\b|\bwhat (?:year|score)\b|\bwhat are you (?:doing|making|working on)\b", re.I)
NO = re.compile(r"(?:no\b|not |don't|later|decline|ignore|refuse|cancel|stay)", re.I)
MONEY = re.compile(r"(-?)\$?\s?(\d+(?:[.,]\d+)*)\s?([km])?\b(?:\s?(?:cr\b|credits))?", re.I)


PLAIN = set("that this with from have will your they them their then than what when while just because into over about been were make made like more most only even ever never before after every again until would could should them it's i'll we're you're going".split())    # words that may come back


SWEARS = ("fuck", "fucking", "fucker", "fuckers", "fucked", "fucks", "fuckin", "motherfucker", "motherfuckers", "motherfucking", "shit", "shitty", "shits", "shitting", "shithead", "bullshit", "horseshit", "dipshit", "ass", "asses", "asshole", "assholes", "dumbass", "dumbasses", "jackass",
          "bitch", "bitches", "bastard", "bastards", "damn", "damned", "goddamn", "goddamned", "dick", "dicks", "dickhead", "dickheads", "piss", "pissed", "crap", "crappy", "hell", "balls", "prick", "pricks")


class Quit(Exception):
    """He stops playing. The text is what he tells the user."""


def unstar(text):
    """The user wants no stars in his swearing: "F***ing" becomes "Fucking". Only the words in SWEARS, everything else stays as it is."""
    def whole(m):
        word = m[0]
        shape = re.compile(re.sub(r"[*#@]+", r"[a-z]+", word.lower()))
        fits = [x for x in SWEARS if shape.fullmatch(x)]
        if not fits:
            return word
        full = next((x for x in fits if len(x) == len(word)), fits[0])
        return full.upper() if word[0].isupper() and re.search(r"[A-Z]", word[1:]) else full.capitalize() if word[0].isupper() else full
    return re.sub(r"\b[A-Za-z]+(?:[*#@]+[A-Za-z]+)+|\b[A-Za-z]+(?:[*#@]+[A-Za-z]+)*[*#@]{2,}", whole, text)


class Local(btd6.Local):
    """The local model, told about this game and not about BTD6."""

    def send(self, body, shape):
        body["messages"][0]["content"] = ABOUT
        got = super().send(body, shape)
        return got and {k: unstar(v) if isinstance(v, str) else v for k, v in got.items()}


def price(text):
    """The biggest amount of money in a text, or 0. Only numbers that are clearly money count: with $, K, M or cr."""
    most = 0
    for m in MONEY.finditer(text or ""):
        if not (m[3] or "$" in m[0] or re.search(r"cr", m[0], re.I)):
            continue
        n = float(re.sub(r"[.,](?=\d{3}\b)", "", m[2]).replace(",", "."))
        most = max(most, int(n * {"k": 1e3, "m": 1e6}.get((m[3] or "").lower(), 1)))
    return most


def tidy(name, most):
    """A name the way it can be typed into the game."""
    name = " ".join(re.sub(r"[^\w '&!?:.-]", "", str(name)).split())
    if len(name) > most and " " in name[:most]:    # no half words
        name = name[:most + 1].rsplit(" ", 1)[0]
        whole = re.split(r"\s(?:because|until|while|that|with|and|when|if|before|after)\s|: ", name, flags=re.I)[0]    # and no half sentences
        name = whole if len(whole.split()) > 1 else name
        name = re.sub(r"(?:[\s:]+(?:the|a|an|of|to|for|my|your|is|it|in|on|and|because|until|with))+$", "", name, flags=re.I) or name
    return name[:most].strip(" -:&.")


def comment(line):
    """What the model wrote about something, without pieces of its own notation."""
    line = re.split(r'[{}\[\]]|"\s*[,:]|\b(?:number|why|name)"', str(line or ""))[0]
    return " ".join(line.replace('"', "").split())[:160].strip(" ,:'")


def short(n):
    return f"${n / 1e6:.1f}M" if abs(n) >= 1e6 else f"${n / 1e3:.0f}K" if abs(n) >= 1e3 else f"${n}"


def wants(line):
    """"on" if the user asks him to play Game Dev Tycoon, "off" if he asks him to stop, or "". Opening the game is something else."""
    t = " ".join(re.sub(r"[^a-z0-9 ]", " ", actions.plain(line).lower()).split())
    game = r"(?:the )?(?:game )?(?:game ?(?:dev(?:eloper|s)?|def|devil)|dev) (?:tycoon|taikun|typhoon)(?: game)?"
    if re.fullmatch(rf"(?:stop|quit|end|pause)(?: playing)? {game}|turn off {game}", t):
        return "off"
    how = r"(?: (?:by yourself|on your own|yourself|alone|for me|now|again|please))*"
    ask = r"(?:(?:can|could) you |please |now |okay |go )*"
    return "on" if re.fullmatch(rf"{ask}(?:play|start playing|keep playing|continue playing|you play|(?:let|have|make) (?:bebop|him|yourself) play) {game}{how}", t) else ""


class Link:
    """The two files between Bebop and the mod."""

    def __init__(self, folder=None):
        self.folder = folder or FOLDER
        self.folder.mkdir(exist_ok=True)
        self.n = int(time.time() * 100)    # always higher than the last time he played
        self.lock = threading.Lock()

    def state(self):
        for _ in range(5):
            try:
                got = json.loads((self.folder / "state.json").read_text(encoding="utf-8"))
                return got if time.time() - got["at"] / 1000 < FRESH else None
            except (OSError, ValueError, KeyError):    # it's being written right now
                time.sleep(.03)
        return None

    def send(self, do, **more):
        with self.lock:    # the pause comes from another thread
            self.n += 1
            tmp = self.folder / "orders.tmp"
            tmp.write_text(json.dumps({"id": self.n, "at_ms": int(time.time() * 1000), "do": do, **more}), encoding="utf-8")
            for wait in (0, .05, .1, .2, .4):    # Windows refuses while the mod is reading it
                time.sleep(wait)
                try:
                    tmp.replace(self.folder / "orders.json")
                    return self.n
                except PermissionError:
                    continue
        raise OSError("orders.json is locked")


class Player:
    WAIT = 1.5    # seconds until he looks again when everybody is busy

    def __init__(self, task, link=None):
        self.task, self.ui, self.link, self.ask = task, task.ui, link or Link(), Local(task)
        self.s, self.halted, self.done, self.said, self.wish = {}, "", threading.Event(), 0.0, ""
        self.waiting = None    # since when the game should show a window
        self.idle_since = None    # the week in which the last game was done
        self.lines, self.talking, self.next = [], threading.Lock(), None    # his last lines, held while he thinks of one, and what he wants to talk about after it
        self.used = {}    # which ways to say something he used lately
        self.bit, self.bit_for = "", None    # what he's obsessed with, and for which game
        self.told = []    # what he talked about by himself lately
        self.jammed, self.looked = 0.0, time.time()    # for how many seconds a part of the work has been over and nothing follows, and his last look
        self.missed = []    # the menu that didn't have what he looked for
        self.welcomed = set()    # who was sent to the welcome course, which is only open for a few weeks
        self.rested = set()    # (number of games, who): who had something to do between two games
        self.plan, self.rows, self.stuck, self.reviewed = {}, [], Counter(), None
        self.split, self.tried, self.ready_since, self.advert, self.nothing = [], {}, None, None, 0
        self.clean = None    # the week in which the last bug was gone
        self.deal = None    # what the publisher wants, from the contract until the game is begun
        self.file = self.link.folder / "memory.json"
        self.memory = {"lessons": [], "names": [], "companies": []}
        try:
            self.memory.update(json.loads(self.file.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    company = property(lambda self: (self.s or {}).get("company") or {})
    window = property(lambda self: (self.s or {}).get("window") or {})

    # ---- small things
    def note(self, line):
        self.rows.append(line)
        try:
            with (self.link.folder / "log.txt").open("a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%m-%d %H:%M:%S} {line}\n")
        except OSError:
            pass

    def save(self):
        try:
            self.file.write_text(json.dumps(self.memory), encoding="utf-8")
        except OSError:
            pass

    def speak(self, line, always=False):
        line = " ".join(str(line or "").split())[:200]
        if line and not actions.not_english(line) and (always or time.time() - self.said > QUIET):
            line = re.sub(r"\b([Aa]) (?=[AEIOaeio]|8|11\b|18\b)", r"\1n ", line).replace(" a RPG", " an RPG")
            self.said = time.time()
            self.lines = (self.lines + [line])[-10:]
            self.note(f"says: {line}")
            self.ui.tell(line)

    def other(self, *ways):
        """One of the ways to say something, but never the one he used the last times."""
        last = self.used.setdefault(ways, [])
        way = random.choice([x for x in ways if x not in last] or ways)    # The user's file may hold only one
        self.used[ways] = (last + [way])[-max(1, len(ways) // 2):]
        return way

    def mood(self):
        """How he feels after the last reviews, and often his obsession. It stays for one game, so it becomes a running joke, and then there's a new one."""
        games = [g for g in self.company.get("games") or [] if g["score"]]
        if not self.bit or self.bit_for != len(games):
            team, critics = [s["name"].split()[0] for s in (self.company.get("staff") or [])[1:] if s.get("name")], [x["by"] for x in (games[-1].get("reviews") or []) if x.get("by")] if games else []
            fits = [x for x in facts.BITS if (team or "{who}" not in x) and (critics or "{critic}" not in x)]
            self.bit, self.bit_for = self.other(*(fits or ["nobody respects you enough"])).format(who=random.choice(team or [""]), critic=random.choice(critics or [""])), len(games)
        feels = next(says for least, says in facts.MOODS if games[-1]["score"] >= least) if games else "Nobody knows your company yet, and you find that scandalous."
        return feels + (f" Also, {self.bit}." if random.random() < .5 else "")

    def worn(self, moment):
        """Words he keeps coming back to, like the printer once. Names of people and what it's about right now don't count."""
        fine = set(re.findall(r"[a-z]+", yours.fill(f"{moment} {self.bit} {' '.join(g['title'] for g in self.company.get('games') or [])} {' '.join(s.get('name', '') for s in self.company.get('staff') or [])} $owner game games company").lower()))
        said = Counter(w for line in self.lines[-8:] for w in set(re.findall(r"[a-z]{4,}|[a-z]+\d+", line.lower())) - fine - PLAIN)
        return [w for w, n in said.most_common(8) if n > 1]

    def heard(self, line):
        """Did he say nearly the same a moment ago?"""
        plain = lambda x: re.sub(r"[^a-z ]", "", x.lower())
        return any(plain(line) in plain(old) or difflib.SequenceMatcher(None, plain(line), plain(old)).ratio() > .7 for old in self.lines)

    def chat(self, moment, first="", always=False):
        """Says something about a moment. The model thinks of it on the side, so the game doesn't wait. first is the part that has to be right, so it isn't left to the model."""
        if not always and (time.time() - self.said < QUIET or self.talking.locked()):
            return
        self.next = (moment, first, always)
        if self.talking.acquire(blocking=False):
            self.said = time.time()
            threading.Thread(target=self.think_aloud, daemon=True).start()

    def think_aloud(self):
        try:
            while (now := self.next) and not self.halted and not self.done.is_set():
                self.next, (moment, first, always) = None, now
                began, line = time.time(), ""
                try:
                    got = self.ask(yours.fill(f"Right now in your company: {moment}\n{self.mood()}\nTell $OWNER about it. {self.other(*facts.WAYS)} Start differently from these lines you said before, and use other jokes") + (f", without the words {', '.join(worn)}" if (worn := self.worn(moment)) else "") + ":\n" + ("\n".join(f"- {x}" for x in self.lines[-8:]) or "- none"),
                                   None, {"line": {"type": "string", "say": "one short spoken sentence, at most 18 words"}}, 90, 1.0)
                    line = comment(got.get("line"))
                except (OSError, hands.Stopped, Quit):    # then he only says what has to be said
                    pass
                if line and (self.heard(line) or actions.not_english(line)):
                    line = ""
                if self.halted or self.done.is_set() or not always and time.time() - began > 15:    # too late, something else is going on
                    continue
                if first or line:
                    self.speak(f"{first} {line}", True)
        finally:
            self.talking.release()

    def chatter(self, c, g):
        """While a game is being made there's nothing to decide, so he talks about something that's really going on."""
        if time.time() - self.said < CHATTY:
            return
        scored = [x for x in c["games"] if x["score"]]
        about = [f"your team is making {g['title']}, a {g['genre']} game about {g['topic']}, and it's {round(g['progress'] * 100)}% done", f"your company has {short(c['cash'])} in the bank and pays {short(c['monthly'])} every month", f"your company has {c['fans']:,} fans",
                 f"it's year {c['year']}, month {c['month']}, and you've made {len(c['games'])} games so far"]
        if g["bugs"]:
            about.append(f"your new game {g['title']} has {g['bugs']} bugs right now")
        if scored:
            last, best = scored[-1], max(scored, key=lambda x: x["score"])
            about += [f"your last game {last['title']} got {last['score']} out of 10 and has earned {short(last['earned'])}", f"your best game ever is {best['title']} with {best['score']} out of 10"]
        for s in c["staff"][1:]:
            about.append(f"{s['name']} works for you and is better at {'design' if s['design'] > s['tech'] else 'technology'}" + (", and is tired" if s["tired"] else ""))
        fresh = [x for x in about if re.sub(r"\d+", "", x) not in self.told] or about
        what = random.choice(fresh)
        self.told = (self.told + [re.sub(r"\d+", "", what)])[-4:]
        self.chat(what)

    def status(self):
        c = self.company
        if not c:
            return "I'm still getting into the game."
        scored = [g for g in c["games"] if g["score"]]
        last = f" My last game, {scored[-1]['title']}, got {scored[-1]['score']}." if scored else ""
        now = f" I'm working on {c['game']['title']}." if c.get("game") else ""
        return f"Year {c['year']}, month {c['month']}. We have {short(c['cash'])} and {c['fans']:,} fans.{last}{now}"

    def hint(self, line):
        self.wish = " ".join(line.split())[:200]
        self.note(yours.fill(f"$OWNER said: {self.wish}"))

    def halt(self, why="stop"):
        """Pauses at once. False if that was done already. Any thread may call this."""
        if self.halted or self.done.is_set():
            return False
        self.halted = why
        try:
            self.link.send("pause")
        except OSError:
            pass
        return True

    def check(self):
        self.task.check()
        if self.halted:
            raise Quit(PAUSED["stop"])

    def pause(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.check()
            time.sleep(.05)
        self.check()

    def look(self):
        self.check()
        s, end = self.link.state(), time.time() + 15
        while s is None and time.time() < end:
            self.pause(.3)
            s = self.link.state()
        if s is None:
            raise Quit(AWAY)
        if s.get("problem"):
            if self.stuck["problem"] == 0:
                self.note(f"the mod says: {s['problem']}")
            self.stuck["problem"] += 1
            if self.stuck["problem"] > 40:
                raise Quit("Something in the game confuses me. It's in my log, show it to Claude.")
            self.pause(.3)
            return self.look()
        self.s = s
        return s

    def do(self, order, **more):
        """One order, and what came of it: True if the mod did it."""
        self.check()
        n, end = self.link.send(order, **more), time.time() + 5
        while time.time() < end:
            s = self.look()
            if s.get("last", 0) >= n:
                if s["result"] != "ok":
                    self.note(f"{order} {more}: {s['result']}")
                return s["result"] == "ok"
            self.pause(.05)
        self.note(f"{order} {more}: no answer")
        return False

    def until(self, true, seconds=6):
        """Looks until something is so. True if it came."""
        end = time.time() + seconds
        while time.time() < end:
            self.look()
            if true():
                return True
            self.pause(.1)
        return False

    def gone(self, kind):
        return self.until(lambda: self.window.get("kind") != kind)

    def button(self, *names):
        """The number of the first button with one of these names that can be pressed."""
        for want in names:
            for i, b in enumerate(self.window.get("buttons", [])):
                if b["on"] and b["label"].lower().startswith(want):
                    return i
        return None

    def press(self, *names):
        if self.button(*names) is None:    # windows fade in
            self.until(lambda: self.button(*names) is not None or not self.window, 1.5)
        i = self.button(*names)
        return i is not None and self.do("click", at=i)

    def close(self):
        kind = self.window.get("kind")
        return self.do("close") and self.gone(kind) if self.window.get("close") else False

    def hurry(self):
        """Text that is being typed, points and reviews that come one by one: a few clicks make them faster, like a player does."""
        self.do("hurry")
        return False

    # ---- money
    def spare(self):
        """What he may spend now."""
        c = self.company
        return max(0, c.get("cash", 0) - KEEP * (c.get("monthly") or 8000))

    # ---- choices
    def pick(self, question, options, why="one short sentence"):
        """The model picks one of the options by number. A wrong answer falls back to the first one."""
        if len(options) == 1:
            return 0, ""
        wish = yours.fill(f"\n$OWNER asked for this: {self.wish}") if self.wish else ""
        got = self.ask(question + wish + "\n" + "\n".join(f"{i + 1}. {o}" for i, o in enumerate(options)), None,
                       {"number": {"type": "integer"}, "why": {"type": "string", "say": why + ", about the one with that number"}}, 160, .9)
        try:
            i = int(got["number"]) - 1
        except (TypeError, ValueError):
            i = 0
        return (i if 0 <= i < len(options) else 0), comment(got.get("why"))

    def history(self):
        rows = [f"{g['title']}: {g['topic']} {g['genre']} on {', '.join(g['platforms'])}, score {g['score']}, earned {short(g['earned'])}" for g in self.company["games"][-6:]]
        return "Your games so far:\n" + ("\n".join(rows) or "none yet") + "\n"

    def learned(self):
        """How his own games of a kind did, as a small push up or down for the next choice: (genre, is it a mix) -> -.06 to .06.
        He kept his scores for a long time without ever looking at them. A kind with few games hardly counts, and what fits a topic always counts more."""
        own = [[g["genre"], bool(g.get("second")), g["score"]] for g in self.company["games"] if g.get("score")]
        old = [r for r in self.memory.get("scores") or [] if isinstance(r, list) and len(r) == 3]
        if not old:    # from before he kept them this way: "Space Action: 7.1", which doesn't say if it was a mix
            for line in self.memory["lessons"]:
                m = re.fullmatch(rf".+ ({'|'.join(facts.GENRES)}): (\d+(?:\.\d+)?)", str(line))
                old += [[m[1], None, float(m[2])]] if m else []
        rows = (own if len(own) >= len(old) else old)[-45:]
        if len(rows) < 10:
            return lambda genre, mix: 0
        usual = sum(r[2] for r in rows) / len(rows)

        def push(fits):
            some = [r[2] - usual for r in rows if fits(r)]
            return sum(some) / (len(some) + 4) * .025
        return lambda genre, mix: round(max(-.06, min(.06, push(lambda r: r[0] == genre) + push(lambda r: r[1] == mix))), 2)

    def ideas(self):
        """What's worth making a game of, best kind only: [(topic, genre, second genre, the game it follows)]."""
        c, worth, want, trend = self.company, {}, self.deal or {}, self.company.get("trend") or {}
        genres = [g for g in c["genres"] if g in facts.GENRES]
        last = c["games"][-1] if c["games"] else {}
        used = Counter((g["topic"], g["genre"]) for g in c["games"][-6:])
        made, lately = {g["topic"] for g in c["games"]}, [g["genre"] for g in c["games"][-3:]]

        learned = self.learned()

        def add(topic, genre, second, before, bonus):
            fit = topic["genre"][facts.GENRES.index(genre)]
            if second:
                fit = (fit * 2 + topic["genre"][facts.GENRES.index(second)]) / 3
            if trend.get("type") == "strangeCombos":    # odd games sell for a while
                fit *= .85 if fit > .95 else 1.1 if fit > .85 else 1.2 if fit > .75 else 1.4
            elif trend.get("type") == "genre" and trend["what"] == genre or trend.get("type") == "newTopics" and topic["topic"] not in made:
                fit *= 1.2
            fit += bonus - .05 * (used[topic["topic"], genre] > 0 and not before)    # something new brings more research points
            fit -= .05 * (genre == "Action" and c["office"] < 3) + .03 * lately.count(genre)    # Action needs more technology than a small team has. And not always the same genres
            fit += learned(genre, bool(second))
            worth.setdefault(round(fit, 2), []).append((topic["topic"], genre, second, before))
        for t in c["topics"]:
            for genre in genres:
                if want.get("topic", t["topic"]) != t["topic"] or want.get("genre", genre) != genre or (t["topic"], genre) == (last.get("topic"), last.get("genre")):
                    continue
                add(t, genre, "", None, 0)
                if c["can"].get("multi"):
                    best = max((g for g in genres if g != genre), key=lambda g: (t["genre"][facts.GENRES.index(g)], random.random()), default="")
                    if best:
                        add(t, genre, best, None, .01)
        newest = c["engines"][-1]["level"] if c["engines"] else 0
        for g in c["games"][:-1]:    # a sequel is worth it with a better engine, and not too soon
            topic = next((t for t in c["topics"] if t["topic"] == g["topic"]), None)
            if topic and not want and not c["games"][-1].get("sequel") and g["id"] in c.get("sequels", ()) and g["genre"] in genres and (g["score"] or 0) >= 7.5 and c["week"] - g["week"] > 45 and newest > g.get("level", 0) and (g["topic"], g["genre"]) != (last["topic"], last["genre"]):
                add(topic, g["genre"], g["second"], {"id": g["id"], "title": g["title"]}, .1)
        if not worth:
            return []
        top = max(worth)
        return [x for v, some in worth.items() if v >= top - .011 for x in some]

    def platforms(self, genre, second, ages, size, broke=False):
        """The best platforms and age for a game: how many people have them, how well they fit, and what they cost. ([names], age) or None.
        broke: only a cheap one he has already. The bank lets a company go 50K into the red, and only a new game brings money."""
        c, spare, best, want = self.company, self.spare(), None, self.deal or {}
        trend = c.get("trend") or {}

        def fit(p, i):
            g = p["genre"][facts.GENRES.index(genre)]
            if second:
                g = (g * 2 + p["genre"][facts.GENRES.index(second)]) / 3
            return g ** 3 * p["age"][i] * ages[i] ** 3
        for p in c["platforms"]:
            licence = 0 if p["mine"] else p["licence"]
            cost = licence + p["dev"] + facts.COST.get(size, 0)
            fine = cost <= spare or p["mine"] and cost < c["cash"] * .6 or broke and p["mine"] and c["cash"] - cost > -25_000
            if want.get("platform", p["name"]) != p["name"] or not want.get("platform") and (not fine or licence > spare * .5) or size == "large" and not p["big"]:
                continue
            for i, age in enumerate(facts.AGES):
                if age != (want.get("age") or age) or age != "everyone" and not c["can"]["age"]:
                    continue
                worth = p["share"] * fit(p, i) * (1.7 if trend.get("type") == "audience" and trend["what"] == age else 1) - (licence * 3 + p["dev"]) / max(spare, 30_000) * 5
                if best is None or worth > best[0]:
                    best = (worth, p, age)
        if not best:
            return None
        worth, first, age = best
        if c["can"].get("platforms") and len(c["staff"]) >= 5 and spare > 3_000_000:    # a second one takes half as much time again
            i = facts.AGES.index(age)
            more = [p for p in c["platforms"] if p["name"] != first["name"] and (p["big"] or size != "large") and (p["mine"] or p["licence"] < spare * .1) and p["share"] > first["share"] * .5
                    and fit(p, i) >= fit(first, i) * .9 and ("PC" in (p["name"], first["name"]) or abs(p.get("level", 0) - first.get("level", 0)) <= 1)]
            if more:
                return [first["name"], max(more, key=lambda p: p["share"] * fit(p, i))["name"]], age
        return [first["name"]], age

    def size(self):
        """Bigger games sell for more, and get more work into every part. Below facts.FANS he needs a publisher for the big ones to pay off."""
        c, want = self.company, self.deal or {}
        if want.get("size"):
            return want["size"]
        if c["fans"] > 150_000 and self.large(c):
            return "large"
        if c["can"]["medium"] and len(c["staff"]) > 1 and self.spare() > facts.COST["medium"] * 2:
            return "medium"
        return "small"

    def large(self, c):
        """Large games need a good team and engine, and he only keeps making them while they earn more than medium ones do in the same time."""
        if not c["can"]["large"] or len(c["staff"]) < facts.TEAM["large"] or self.spare() < facts.COST["large"] * 3 or c["engines"] and c["engines"][-1]["tech"] < 3:
            return False
        won = {size: [g["earned"] - g["cost"] for g in c["games"][-9:-1] if g["size"] == size] for size in ("medium", "large")}
        if not won["large"]:
            return not c["games"] or c["games"][-1]["size"] != "large"    # one to try, and a new try after a while
        return bool(won["medium"]) and won["large"][-1] / 1.5 > sum(won["medium"]) / len(won["medium"])

    def think_of_game(self):
        """Topic and genre together, because they have to fit. Then a name and what he says about it, in a second question so that it belongs to the same game."""
        ideas = self.ideas()
        if not ideas:
            raise Quit("I have no idea left for a new game.")
        sequels = [x for x in ideas if x[3]]
        some = random.sample(sequels, min(2, len(sequels)))
        rest = [x for x in ideas if not x[3]]
        some += random.sample(rest, min(6 - len(some), len(rest)))
        kind = lambda x: "-".join(filter(None, x[1:3]))
        i, _ = self.pick(self.history() + "All of these would work. Which one makes the most chaotic, funniest next game?", [f"{kind(x)} game about {x[0]}" + (f", the sequel to {x[3]['title']}" if x[3] else "") for x in some], "a few words")
        topic, genre, second, before = some[i]
        what = f"It's a {kind(some[i])} game about {topic}" + (f", the sequel to your game {before['title']}" if before else "")
        old, said = self.memory["names"], lambda x: re.sub(r"[^a-z0-9 ]", "", x.lower()).split()
        starts = sorted({said(x)[0] for x in old[-6:] if said(x)})
        for _ in range(3):
            got = self.ask(yours.fill(f"Think of the wildest, most unhinged name for your new video game, one that no sane company would ever print on a box. {what}. This time the name is {self.other(*facts.NAMED)}, and the word \"{self.other(*facts.THINGS)}\" is in it. "
                           f"2 to 5 words, at most 32 letters, no colon, rude is fine but nothing sexual. Don't start with \"The\"{''.join(f', {chr(34)}{x}{chr(34)}' for x in starts)}. Not one of these: {', '.join(old[-15:]) or 'none'}. Then tell $OWNER what happens in it, as if it was perfectly normal. {self.mood()}"),
                           None, {"name": {"type": "string", "say": "the name"}, "pitch": {"type": "string", "say": f"one short, unhinged sentence about this {kind(some[i])} game about {topic}"}}, 120, 1.0)
            name = tidy(got["name"], 34)
            if name and said(name) not in map(said, old) and (said(name) or [""])[0] not in starts:
                break    # otherwise he had it before, or it begins like the last ones
        name = name or f"{topic} {len(old) + 1}"
        size = self.size()
        ages = next(t["age"] for t in self.company["topics"] if t["topic"] == topic)
        where = None
        for size, broke in ((size, False), *(() if self.deal else (("small", False), ("small", True)))):
            where = self.platforms(genre, second, ages, size, broke)
            if where:
                break
        if not where:
            raise Quit("We're so broke that I can't even start a new game. Press New in the game's menu when I should try again.")
        self.plan = {"topic": topic, "genre": genre, "second": second, "before": before, "name": name, "size": size, "platforms": where[0], "age": where[1], "why": comment(got.get("pitch"))}
        self.memory["names"] = (self.memory["names"] + [name])[-60:]
        self.save()
        self.note(f"plans {self.plan}")
        return self.plan

    # ---- the windows of the game
    def answer(self, w):
        """Does something about the window in front. True if something was done."""
        known = {"newGameView": self.found, "gameDefinition": self.concept, "selectFeatureMenu": self.stage, "releaseGameDialog": self.release, "reviewWindow": self.reviews, "researchMenu": self.research,
                 "createEngineMenu": self.engine, "findStaffDialog": self.search, "hireStaffDialog": self.hire, "marketingPicker": self.market, "conferenceBoothPicker": self.booth, "gameHistoryDialog": self.history_window, "findContractWorkWindow": self.contracts,
                 "useKnowledgeFromPreviousGameDialog": lambda w: self.press("yes"), "modMismatchDialog": lambda w: self.press("load anyway"), "purchasePlatformDialog": lambda w: self.press("no")}
        if w["kind"] == "saveView":
            raise Quit("All five save slots are full. Pick the one I may write over, and tell me to go on.")
        if w["kind"] in known:
            return known[w["kind"]](w)
        if w["kind"] == "notificationContent":
            return self.decide(w)
        return self.close() or self.press("ok", "close", "continue", "next", "no") or self.hurry()

    def decide(self, w):
        """A message, a tutorial or a question in the story. Answers he can't pay for aren't offered."""
        labels = [b["label"] for b in w["buttons"]]
        if not labels:
            return self.hurry()    # the text is still being typed out
        if len(labels) == 1:
            self.note(f"{w['title']}: {w['text'][:160]}")
            if re.search(r"news|report|convention|g3", w["title"], re.I):
                self.chat(f"you read this message: {w['title']}. {w['text'][:400]}")
            return self.do("click", at=0) and self.changed(w)
        best = self.known_answer(w, labels)
        if best is not None:
            self.note(f"{w['title']}: {labels[best[0]]} ({best[1]})")
            self.chat(f"{w['title']}. {w['text'][:500]} Your answer is \"{labels[best[0]]}\", because of this: {best[1]}.")
            return self.do("click", at=best[0]) and self.changed(w)
        spare = self.spare()
        no = [i for i, x in enumerate(labels) if NO.match(x)]
        if re.match(r"(?:invest|move) \(pay", labels[0], re.I) or re.search(r"(?:hardware|development) lab", w["text"], re.I):    # a bigger office is always worth it. He can't use the labs yet
            better = "lab" not in w["text"].lower() and (self.company.get("office", 1) > 1 or self.company.get("cash", 0) >= facts.MOVE or self.company.get("year", 1) > 5) and price(labels[0]) + 6 * self.company.get("monthly", 0) < self.company.get("cash", 0)
            self.note(f"{w['title']}: {w['text'][:120]} -> {better}")
            done = self.do("click", at=0 if better else len(labels) - 1) and self.changed(w)
            if done and better:
                self.chat("you leave the old office and move your company into a bigger one that costs a lot more every month", self.other("We're moving into a better office.", "New office!", "Pack your things, we're moving."), True)
            return done
        if "bank offer" in w["title"].lower():
            can = [i for i in range(len(labels)) if i not in no]    # without it the company is over
        elif "new office" in w["title"].lower():
            can = [i for i in range(len(labels)) if i not in no] if price(labels[0]) <= spare else no
        else:
            can = [i for i, x in enumerate(labels) if price(x) <= spare or "receive" in x.lower()]
            if price(w["text"]) > spare and no and not re.search(r"we will give you|offer(?:ing)? you|bank", w["text"], re.I):
                can = no
        can = can or no or [len(labels) - 1]
        i, why = self.pick(f"In the game this happens: {w['title']}. {w['text'][:900]}\nYou have {short(self.company.get('cash', 0))}. Which answer is the boldest or funniest one that still doesn't hurt the company?", [labels[i] for i in can])
        self.note(f"{w['title']}: {labels[can[i]]} ({why})")
        self.speak(why)
        return self.do("click", at=can[i]) and self.changed(w)

    def known_answer(self, w, labels):
        """(number, why) of the best answer to a question whose results are known, or None."""
        text, c = f"{w['title']} {w['text']}", self.company
        starts = lambda word: next((i for i, x in enumerate(labels) if x.lower().startswith(word)), None)
        for says, answer, why in facts.ANSWERS:
            if re.search(says, text, re.I):
                i = starts(answer)
                return None if i is None or price(labels[i]) > max(self.spare(), c.get("cash", 0) * .15) else (i, why)
        if starts("hype game") is not None:    # after big words anything below 8 makes people angry
            scores = [g["score"] for g in c["games"][-5:] if g["score"]]
            proud = bool(scores) and sum(scores) / len(scores) >= 8.3
            return (starts("hype game"), "his games are good enough") if proud else (starts("be modest"), "safe attention")
        if starts("i don't know") is not None:    # which part of the work matters more
            matters = {p["name"].lower(): p["matters"] for p in (c.get("game") or {}).get("parts") or []}
            known = [(matters.get(x.lower().replace("more on ", ""), 0), i) for i, x in enumerate(labels[:2])]
            return (max(known)[1], "that's what this genre needs") if max(known)[0] else None
        if starts("rally fans") is not None:
            i = starts("rally fans")
            chance = int(m[1]) if (m := re.search(r"(\d+)%", labels[i])) else 0
            return (i, "the fans will most likely win it") if chance >= 70 else (0, "half the price is the safest")
        if starts("see options") is not None:
            return starts("no"), "the game's own shop is none of his business"
        if starts("restart level") is not None:
            return starts("restart level"), "back to the last office"
        return None

    def changed(self, w):
        return self.until(lambda: self.window.get("text", "")[:60] != w["text"][:60], 3)

    def reviews(self, w):
        if self.button("ok", "close", "continue") is None:
            return self.hurry()    # they come in one by one
        games = self.company.get("games") or []
        if games and games[-1]["reviews"] and games[-1]["id"] != self.reviewed:
            g = games[-1]
            self.reviewed = g["id"]
            says = " / ".join(f"{r['score']}: {r['says']}" for r in g["reviews"])
            got = self.ask(yours.fill(f"Your game {g['title']}, a {g['genre']} game about {g['topic']}, got {g['score']} out of 10. The reviews: {says}\nTell $OWNER how you take it. {self.other(*facts.WAYS)}"),
                           None, {"feeling": {"type": "string", "say": "one short sentence, if it's good you rub it in everybody's face, and if it's bad you tear the critics apart, not like: " + " / ".join(self.lines[-4:]).replace('"', "")}}, 90, 1.0)
            self.memory["lessons"] = (self.memory["lessons"] + [f"{g['topic']} {g['genre']}: {g['score']}"])[-40:]
            if g["score"]:
                self.memory["scores"] = ((self.memory.get("scores") or []) + [[g["genre"], bool(g.get("second")), g["score"]]])[-60:]
            self.save()
            self.note(f"reviews of {g['title']}: {g['score']} ({says})")
            self.speak(self.other("{} got {} out of 10.", "The reviews for {} are in: {} out of 10.", "{} is out, and it's a {}.", "Critics give {} a {}.").format(g["title"], g["score"]) + " " + comment(got["feeling"]), True)
        return self.press("ok", "close", "continue") and self.gone("reviewWindow")

    # a new game
    def choose(self, key, want):
        """Opens one of the lists in the window for a new game and picks something. True if the list closed again."""
        if not self.do("key", what=key) or not self.until(lambda: self.window.get("list")):
            self.note(f"the list for {key} doesn't open")
            return False
        if not self.do("choose", what=want):
            return False
        self.until(lambda: self.window.get("kind") == "purchasePlatformDialog" or self.window.get("list") is None, 3)
        if self.window.get("kind") == "purchasePlatformDialog":
            self.note(f"buys the licence for {want}")
            self.press("yes")
        done = self.until(lambda: self.window.get("kind") == "gameDefinition" and self.window.get("list") is None)
        if not done:
            self.note(f"the list stays open after {want}")
        return done

    def concept(self, w):
        self.stuck["concept"] += 1
        if self.stuck["concept"] > 4:
            raise Quit("I can't get my new game started. Can you finish this window for me?")
        now = self.company.get("game") or {}
        signed, self.deal = self.deal, None
        if now.get("locked"):    # a publisher's game: what counts is what the game says, not what he read on the card
            self.deal = {k: v for k, v, lock in (("topic", now["topic"], "topic"), ("genre", now["genre"], "genre"), ("platform", (now["platforms"] or [""])[0], "platform"), ("size", now["size"], "gameSize"), ("age", now["age"], "targetAudience")) if lock in now["locked"] and v}
            if signed and any(self.deal.get(k, v) != v for k, v in signed.items()):
                self.note(f"signed for {signed}, but got {self.deal}")
        p = self.plan
        if not p or self.deal and any(p[k] != self.deal[k] for k in ("topic", "genre", "size", "age") if k in self.deal) or self.stuck["concept"] > 1 or bool(p["before"]) != bool(now.get("sequel")):
            p = self.think_of_game()
        if now.get("sequel") and not p["before"] or p["before"] and not now.get("sequel"):    # another window than he planned for
            return self.close()
        if w["list"] is not None:
            self.close()
        self.do("type", at=0, text=p["name"])
        locked = now.get("locked", ())
        if self.company["can"]["medium"] and "gameSize" not in locked:
            self.do("key", what=p["size"])
        if self.company["can"]["age"] and "targetAudience" not in locked:
            self.do("key", what=p["age"])
        done = (now.get("topic") == p["topic"] or self.choose("topic", p["topic"])) and (now.get("genre") == p["genre"] or self.choose("genre", p["genre"]))
        if done and p["second"] and now.get("second") != p["second"]:
            self.choose("second", p["second"])    # nice to have
        done = done and ("platform" in locked or self.choose("platform", p["platforms"][0]))
        for i, name in enumerate(p["platforms"][1:], 2):
            done and self.choose(f"platform{i}", name)
        if done and self.company["engines"]:
            done = self.choose("engine", self.company["engines"][-1]["name"])
        if not done or not self.until(lambda: self.button("next") is not None, 3) or not self.press("next"):
            return False
        self.pause(1)
        self.look()
        self.features(.25, graphics=True)
        if not self.do("key", what="begin") or not self.gone("gameDefinition"):
            return False
        self.stuck["concept"], self.split, self.ready_since, self.advert, self.wish, self.deal = 0, [], None, None, "", None
        kind = "-".join(filter(None, (p["genre"], p["second"])))
        self.speak(f"{self.other('My next game is', 'Next up:', 'We are making', 'I started', 'The new one is called')} {p['name']}, a {'' if p['size'] == 'small' else p['size'] + ' '}{kind} game about {p['topic']}{', the sequel to ' + p['before']['title'] if p['before'] else ''}. {p['why']}", True)
        self.plan = {}
        return True

    def contracts(self, w):
        """The cards of the publishers, or small jobs when there's no money for a game."""
        jobs = "publisher:" not in w["text"].lower()
        if not self.until(lambda: (self.window.get("slides") or {}).get("text"), 3):
            return self.close()
        jobs, cards = "publisher:" not in self.window["slides"]["text"].lower(), self.slides()
        best = None
        for i, (name, text) in enumerate(cards):
            pay = price("$" + m[1]) if (m := re.search(r"Pay: ?([\d.,]+\s*[KM]?)", text, re.I)) else 0
            if jobs:    # the numbers are the design and technology points they want
                points = [int(n) for n in re.findall(r"(?<![\d.,KM])\b(\d{1,3})\b(?!\s*(?:weeks|[KM]\b))", text.split("Pay")[0])]
                worth = (-sum(points), {"pay": pay})
            else:
                worth = self.offer(name, text, pay)
            if worth and (best is None or worth[0] > best[0]):
                best = (worth[0], i, worth[1], name)
        if not best or not self.turn(best[1]):
            return self.close()
        self.deal = None if jobs else best[2]
        if not self.press("accept"):
            self.deal = None
            return self.close()
        self.until(lambda: self.window.get("kind") != "findContractWorkWindow", 3)
        if self.window.get("kind") == "purchasePlatformDialog":
            self.press("yes")
        if not self.gone("findContractWorkWindow"):
            self.deal = None
            return self.close()
        self.plan = {}
        self.note(f"signs {'a job' if jobs else 'with a publisher'}: {best[3]} {best[2]}")
        name, pay = best[3], short(best[2]["pay"])
        if jobs:
            self.chat(f"you're low on money, so you take a small boring job for {pay}: {name}", self.other("I took a small job, {}.", "We're doing {} for some quick money.", "Side job: {}.", "Somebody pays me for {}.").format(name), True)
        else:
            wish = ", ".join(str(best[2][k]) for k in ("topic", "genre", "platform", "size") if k in best[2])
            self.chat(f"you signed with a publisher: {pay} up front for a game they want like this: {wish}. They take most of what it sells for", self.other("We got a publishing deal for {}.", "A publisher gave me {}.", "I signed a deal, {} up front.", "{} from a publisher, just like that.", "New deal, {} before I've even started.", "Somebody trusted me with {}.", "The next game is paid for with {}.").format(pay), True)
        return True

    def offer(self, name, text, pay):
        """What a publisher's card is worth: (points, what it asks for), or None if he can't or shouldn't take it."""
        c = self.company
        topic, _, genre = (x.strip() for x in name.partition("/"))
        want = {"pay": pay, "size": "large" if re.search(r"Game Size: ?Large", text, re.I) else "medium"}
        least = int(m[1]) if (m := re.search(r"Min Score: ?(\d+)", text, re.I)) else 9
        share = int(m[1]) if (m := re.search(r"Royalties: ?(\d+)", text, re.I)) else 5
        if "any topic" not in topic.lower():
            want["topic"] = topic
        if "any genre" not in genre.lower():
            want["genre"] = genre
        if m := re.search(r"Audience: ?(Young|Everyone|Mature)", text, re.I):
            want["age"] = m[1].lower()
        place = next((p for p in sorted(c["platforms"], key=lambda p: -len(p["name"])) if re.search(rf"(?<![\w]){re.escape(p['name'])}(?!\w)", text.replace(name, ""))), None)
        if place:
            want["platform"] = place["name"]
        scores = [g["score"] for g in c["games"][-4:] if g["score"]]
        usual = sum(scores) / len(scores) if scores else 5
        if "not researched" in text.lower() or c["fans"] > facts.FANS[want["size"]] or least > usual - .7 or want["size"] == "large" and not self.large(c):
            return None
        if place and not place["mine"] and place["licence"] > self.spare() * .3 or not place and "no license" in text.lower():
            return None
        try:
            self.deal = want
            fits = [next(t["genre"] for t in c["topics"] if t["topic"] == x[0])[facts.GENRES.index(x[1])] for x in self.ideas() if not x[3]]
            on = place["genre"][facts.GENRES.index(want["genre"])] if place and "genre" in want else 1
            where = [max(p["share"] for p in c["platforms"] if p["mine"])] if not place else [place["share"]]
            if not fits or max(fits) < .9 or on < .8:
                return None
            i = facts.AGES.index(want.get("age", "everyone"))
            if "age" in want and "topic" in want and next(t["age"] for t in c["topics"] if t["topic"] == topic)[i] < .8:
                return None
            return share * (1 + where[0] / 50) * max(fits) * on * (1.5 if want["size"] == "large" else 1), want
        finally:
            self.deal = None

    def features(self, part, graphics=False, room=None):
        """Ticks what the game gets: the best he can pay, and in each part only as much as there is time for."""
        items = self.window.get("items", [])
        budget = self.spare() * part
        if graphics:
            kinds = sorted((i for i, x in enumerate(items) if x["group"] == "graphic-type"), key=lambda i: (-items[i]["tech"], -items[i]["size"]))
            for i in kinds:
                if items[i]["price"] <= budget:
                    if not items[i]["picked"]:
                        self.do("item", at=i)
                    budget -= items[i]["price"]
                    break
            return
        left = dict(room or {})
        for i in sorted(range(len(items)), key=lambda i: -items[i]["size"]):
            x = items[i]
            if x["group"] == "graphic-type" or not x["on"]:
                if x["picked"]:
                    left[x["part"]] = left.get(x["part"], 0) - x["size"]
                continue
            taken = x["group"] and any(o["picked"] and o["group"] == x["group"] and o is not x for o in items)
            want = x["price"] <= budget and x["size"] <= left.get(x["part"], 0) and not taken
            if want != x["picked"]:
                self.do("item", at=i)
                x["picked"] = want
            if want:
                budget -= x["price"]
                left[x["part"]] = left.get(x["part"], 0) - x["size"]

    def stage(self, w):
        """The three sliders of a part of the work."""
        g = self.company.get("game") or {}
        if len(w["sliders"]) != 3 or not g.get("parts"):
            return False
        names = [p["name"].lower() for p in g["parts"]]
        first = next((i for i, n in enumerate(names) if w["sliders"][0]["name"].lower().startswith(n)), None)
        if first is None or first % 3:
            return False
        team = self.company["staff"]
        done = self.split[:first] if len(self.split) >= first else [100 / 3] * first
        self.split = facts.shares(g["parts"], g["balance"], sum(s["tech"] for s in team) or 1, sum(s["design"] for s in team) or 1, done)
        now = self.split[first:first + 3]
        if g["needs_staff"]:
            self.staff_up(g, first, now, team)
        moved = 0
        for i, v in enumerate(facts.sliders(now)):
            if len(w["sliders"]) == 3 and abs(w["sliders"][i]["value"] - v) <= 2:
                continue    # the game remembers the sliders of the last game, so there may be nothing to move
            moved += 1
            for _ in range(3):
                there = self.until(lambda: len(self.window.get("sliders", [])) == 3, 2)    # the window may still be fading in
                if there and self.do("slide", at=i, value=v) and self.until(lambda: len(self.window.get("sliders", [])) == 3 and abs(self.window["sliders"][i]["value"] - v) <= 2, 1):
                    break
            else:
                self.note(f"slider {i} doesn't go to {v}")
        size = {"large": .7}.get(g["size"], 1)
        self.features(.12, room={g["parts"][first + i]["id"]: now[i] / 5 / size for i in range(3)})
        self.note(f"stage {first // 3 + 1} of a {g['topic']} {g['genre']} game: {now}, moved {moved} of 3 sliders")
        return self.press("ok") and self.gone("selectFeatureMenu")

    def staff_up(self, g, first, now, team):
        """Who leads which part. Nobody should get much more than one full load."""
        load = {s["name"]: s["load"] for s in team}
        for i in sorted(range(3), key=lambda i: -now[i]):
            p, add = g["parts"][first + i], now[i] * facts.TEAM.get(g["size"], 3) / 3
            fits = lambda s: (s["design"] * p["design"] + s["tech"] * p["tech"] + 200 * (s["expert"] == p["id"])) * (1 if load[s["name"]] + add <= 100 else .3 * 100 / (load[s["name"]] + add))
            who = max(team, key=fits)
            load[who["name"]] += add
            self.do("assign", at=i, what=who["name"])

    def history_window(self, w):
        """The list of his games: for a sequel, or to look back at the newest one, which brings research points."""
        before = self.plan.get("before") if self.plan else None
        if before:
            if not self.until(lambda: (self.window.get("slides") or {}).get("text"), 3):
                return self.close()
            at = next((i for i, (name, _) in enumerate(self.slides()) if name == before["title"]), None)
            if at is None or not self.turn(at) or not self.press("select") or not self.gone("gameHistoryDialog"):
                self.plan = {}
                return self.close()
            return True
        return self.press("select") and self.gone("gameHistoryDialog") or self.close()

    def release(self, w):
        if self.button("release game") is None:
            return self.hurry()    # the points are still being counted
        return self.press("release game") and self.gone("releaseGameDialog")

    # research, training, engines and people
    def research(self, w):
        """The same window is used for research and training. A tutorial can come before it, so everything is decided here."""
        train = "training options" in w["text"].lower()
        want = self.course(w["items"]) if train else self.topic_or_more(w["items"])
        at = next((i for i, x in enumerate(w["items"]) if x["on"] and x["id"] == want), None)
        if at is None or not self.do("item", at=at):
            return self.close()
        if want == "New Topic" and self.until(lambda: self.window.get("list"), 2):
            open_ = [x for x in self.window["list"] if x["on"] and x["genre"]]
            if not open_:
                self.close()
                return self.close()
            top = sorted(open_, key=lambda x: sum(v >= .99 for v in x["genre"]) + sum(v >= .89 for v in x["genre"]) / 4, reverse=True)[:4]
            i, why = self.pick("You can research one new topic for your games. Which one is the most fun?", [x["label"] for x in top])
            self.do("choose", what=top[i]["label"])
            self.until(lambda: self.window.get("list") is None, 3)
            want = top[i]["label"]
        if not self.press("start") or not self.gone("researchMenu"):
            return self.close()
        self.note(f"{'training' if train else 'research'}: {want}")
        self.chat(f"somebody in your company goes on a course: {want}" if train else f"your company starts to research this for its games: {want}")
        return True

    def topic_or_more(self, items):
        """What to research. Points come from making games, so what makes the games better goes first, and he saves up for it."""
        c, there = self.company, {re.sub(r"\s*\(.*", "", x["label"]): x for x in items}
        can = lambda x: x["on"] and x["points"] <= c["points"] and x["price"] <= self.spare() * .5
        great = sum(v >= .99 for t in c["topics"] for v in t["genre"][:len(c["genres"])])
        new = there.get("New Topic")
        if new and can(new) and great < 5:
            return new["id"]
        known = max([int(n[-1]) * 2 for n in c["engine_parts"] if re.search(r"D Graphics V\d$", n)] or [2])
        pictures = sorted((n for n, x in there.items() if re.match(r"[23]D Graphics V", n) and x["size"] > known), key=lambda n: (there[n]["size"], n[0] == "2"))    # better graphics need a new engine and are worth it
        for name in [*facts.FIRST[:4], *pictures[:1], *facts.FIRST[4:]]:
            x = there.get(name)
            if x and (name != "Medium Games" or c["office"] > 1) and (name != "Multi-Platform" or len(c["staff"]) > 4):
                if can(x):
                    return x["id"]
                if 0 < x["points"] - c["points"] <= facts.SAVE:
                    return None    # nearly there, so he saves his points for this. For anything further away he doesn't sit on them
        if new and can(new) and great < 4 * c["office"] + c["year"] // 2:
            return new["id"]
        rest = [x for n, x in there.items() if can(x) and x is not new and n not in facts.LATER]
        if rest:    # the most advanced part he can get: good players put their points into the engine, not into every topic there is
            return max(rest, key=lambda x: (x["points"], -x["price"]))["id"]
        return new["id"] if new and can(new) else None

    def course(self, items):
        c = self.company
        items = [x for x in items if x["on"] and x["points"] <= c["points"] and x["price"] <= self.spare() * .15]
        first = [x["id"] for x in items if x["id"] in ("WelcomeTraining", "Management1")]
        if first or c["points"] < 40:
            return first[0] if first else None
        courses = sorted((x for x in items if "secret" not in x["label"].lower()), key=lambda x: (-x["points"], random.random()))
        return courses[0]["id"] if courses else None

    def engine(self, w):
        """The best part of every kind, as long as it's affordable. Of the graphics only the two best: old ones make the whole engine count as old."""
        good = sorted((x["tech"] for x in w["items"] if x["group"] == "graphic-type" and x["on"]), reverse=True)[:2]
        budget, taken = self.spare() * .5, set()
        for i in sorted(range(len(w["items"])), key=lambda i: (-w["items"][i]["tech"], -w["items"][i]["size"])):
            x = w["items"][i]
            old = x["group"] == "graphic-type" and good and x["tech"] < good[-1]
            want = x["on"] and x["price"] <= budget and not old and not (x["group"] and x["group"] != "graphic-type" and x["group"] in taken)
            if want != x["picked"]:
                self.do("item", at=i)
            if want:
                budget -= x["price"]
                taken.add(x["group"])
        got = self.ask(f"You built a new game engine. Think of a name for it that no sane company would use. This time it's {self.other(*facts.NAMED)}. At most 2 words.", None, {"name": {"type": "string", "say": "the name"}}, 30, 1.0)
        name = tidy(got["name"], 17) or "Goat Engine"
        old = {e["name"] for e in self.company["engines"]}
        name = next(n for n in [name] + [f"{name} {i}" for i in range(2, 99)] if n not in old)
        self.do("type", at=0, text=name)
        if not self.press("create") or not self.gone("createEngineMenu"):
            return self.close()
        self.tried["built"] = len(self.company["engine_parts"])
        self.note(f"builds the engine {name}")
        self.chat(f"you begin to build your own game engine called {name}", self.other("I'm building an engine called {}.", "My new engine is called {}.", "Say hello to {}, my new engine.", "New engine, and it's called {}.").format(name), True)
        return True

    def search(self, w):
        """Looking for somebody new. The slider is the budget."""
        for value in (45, 35, 25, 15, 5):
            self.do("slide", at=0, value=value)
            self.look()
            if price(re.search(r"cost:?\s*[\d.,]+\s*[km]?", self.window.get("text", ""), re.I)[0].replace(":", " $") if re.search(r"cost:?\s*[\d.,]+", self.window.get("text", ""), re.I) else "") <= self.spare() * .12:
                break
        i = next((i for i, b in enumerate(self.window.get("buttons", [])) if b["on"]), None)
        return i is not None and self.do("click", at=i) and self.gone("findStaffDialog") or self.close()

    def slides(self):
        """Turns through all the pages of a window: [(name, text)]."""
        out, first = [], self.window.get("slides")
        for i in range(first["count"] if first else 0):
            self.turn(i)
            now = self.window.get("slides") or {}
            out.append((now.get("name", ""), now.get("text", "")))
        return out

    def turn(self, i):
        """Turns to a page and waits until it's really there. True if it came."""
        def there():
            now = self.window.get("slides") or {}
            return now.get("at") == i and now.get("still", True) and now.get("text")
        return self.do("turn", at=i) and self.until(there, 3)

    def hire(self, w):
        people = self.slides()
        if not people:
            return self.close()

        team = self.company["staff"]
        short_of = "design" if sum(s["design"] for s in team) <= sum(s["tech"] for s in team) else "technology"

        def worth(text):    # what the team has less of counts more
            points = {k.lower(): int(n) for k, n in re.findall(r"(Design|Technology|Speed|Research) (\d+)", text)}
            return sum(n * (1.6 if k == short_of else .5 if k == "research" else 1) for k, n in points.items())
        best = max(range(len(people)), key=lambda i: worth(people[i][1]))
        pay = price(re.sub(r"([\d.,]+\s*[KM]?) per month", r"$\1", people[best][1]))
        if pay * 14 > self.spare() or not self.turn(best) or not self.press("hire"):
            return self.close()
        self.note(f"hires {people[best][0]}: {people[best][1][:120]}")
        who = people[best][0]
        self.chat(f"you just hired {who}, employee number {len(team)} of your company, for {short(pay)} a month. What {who} can do: {people[best][1][:120]}", self.other("I hired {}.", "{} works for me now.", "Everybody, meet {}.", "New victim: {}.", "I picked {} for the team.", "{} signed the contract.", "Welcome to the circus, {}.").format(who), True)
        return self.gone("hireStaffDialog")

    def buy_page(self, most):
        """The most expensive page he can afford, for adverts and the big convention."""
        pages = [(price("$" + m[1]), i) for i, (_, text) in enumerate(self.slides()) if (m := re.search(r"Costs?: ([\d.,]+\s*[KM]?)", text, re.I))]
        pages = [p for p in pages if p[0] <= most]
        kind = self.window.get("kind")
        if not pages or not self.turn(max(pages)[1]) or not self.press("choose"):
            return self.close()
        self.note(f"{kind}: pays {short(max(pages)[0])}")
        self.chat(f"you pay {short(max(pages)[0])} for {'a booth at the big game convention' if 'booth' in kind.lower() else 'adverts for your new game'}")
        return self.gone(kind)

    def market(self, w):
        return self.buy_page(self.spare() * (.05 if (self.company.get("game") or {}).get("size") == "small" else .1))

    def booth(self, w):
        return self.buy_page(self.spare() * .05)

    # ---- from the first screen to the office
    def open(self):
        """Starts the game if it isn't running."""
        if self.link.state():
            return
        self.ui.step("Looking for Game Dev Tycoon")
        game = games.exact(NAME)
        if not game:
            raise Quit("I couldn't find Game Dev Tycoon in Steam or Epic Games on this PC.")
        said = self.task.launch(game)
        if said.startswith("That didn't"):
            raise Quit(said)
        end = time.time() + 90
        while not self.link.state():
            if time.time() > end:
                raise Quit(AWAY)
            self.pause(.5)

    def start(self, first):
        """The first picture. The game goes on with the last company there, or begins a new one."""
        if not first["ready"]:
            return False
        self.mine(first["company"])
        return self.do("start") and self.until(lambda: not self.s.get("start"), 15)

    def found(self, w):
        """A company of his own: its name, his name and how he looks."""
        self.stuck["found"] += 1
        if self.stuck["found"] > 3:
            raise Quit("The game doesn't let me start my company. Can you press the button for me?")
        got = self.ask(yours.fill("You're starting your own game company. Think of a ridiculous name for it that makes $OWNER laugh. At most 3 words."), None, {"name": {"type": "string", "say": "the name"}}, 40, .9)
        name = tidy(got["name"], 20) or "Chaos Goat Games"
        for i, field in enumerate(w["inputs"]):
            what = {"companyName": name, "playerName": "Bebop"}.get(field["id"])
            if what:
                self.do("type", at=i, text=what)
        self.do("key", what=random.choice(("man", "woman")))
        for part in ("head", "body"):    # he can't see himself, so his look is as random as he is
            for _ in range(random.randint(0, 7)):
                self.do("key", what=part)
        self.memory["companies"].append(name)    # before the click: the game saves right after it
        self.save()
        if not self.press("continue") or not self.gone("newGameView"):
            return False
        self.note(f"starts the company {name}")
        self.speak(f"My company is called {name}. " + random.choice(("Derek can start crying now.", "It's already better than anything you ever made.", "The competition is a joke anyway.", "Every critic gets one chance to behave.")), True)
        return True

    def mine(self, name):
        """The game saves by itself, so he doesn't touch a company of the user's without asking."""
        if not name or name in self.memory["companies"]:
            return
        if not self.ui.ask(f"Can I play on in the company {name}? The game saves by itself, so what I do there stays."):
            raise Quit(f"Okay, I'm leaving {name} alone. Press New in the game's menu, and I'll make my own company there.")
        self.memory["companies"].append(name)
        self.save()

    # ---- the office
    def office(self, wanted, staff=None):
        """Opens the menu in the office and picks something. False if it isn't there."""
        if not self.do("office", staff=staff):
            return False
        self.until(lambda: self.s.get("menu"), 2)
        menu = self.s.get("menu") or []
        i = next((i for i, x in enumerate(menu) if x["label"].lower().startswith(wanted)), None)
        if i is None:
            self.missed = [x["label"] for x in menu]
            self.do("leave")
            return False
        return self.do("menu", at=i) and self.until(lambda: self.window or not self.s.get("menu"), 4) and (self.until(lambda: self.window, 1) or True)

    def study(self, c, who):
        """Research for one person, again and again while there are points for it. Alone in the garage at most facts.ALONE times per game, because every week without a game costs money."""
        key = (c["points"], len(c["games"]))
        if c["points"] < 10 or self.tried.get("research") == key or self.spare() < 20_000 and len(c["staff"]) == 1:
            return False
        if len(c["staff"]) == 1:
            if self.stuck["alone", len(c["games"])] >= facts.ALONE:
                return False
            self.stuck["alone", len(c["games"])] += 1
        return self.once("research", key, "research", who["id"])

    def once(self, name, key, wanted, staff=None):
        """Something from the menu that he does once for this key. If a message came in between, he tries again."""
        if self.office(wanted, staff):
            self.tried[name] = key
            if name == "patch":
                self.note("fixes his last game")
            if staff is not None:
                self.rested.add((len(self.company["games"]), staff))
        else:
            self.stuck[name, key] += 1
            if self.stuck[name, key] > 3:
                self.tried[name] = key
                self.note(f"couldn't find \"{wanted}\" in the menu: {self.missed}")
        return True

    def train(self, c, who):
        """The welcome course for somebody new, the boss course before the first one is hired, and more when there's plenty of money."""
        need = c["course"] and who["id"] == 0 or not who["welcomed"]
        key = (need, len(c["games"]) // 2)
        rested = (len(c["games"]), who["id"]) in self.rested    # between two games everybody does one thing, research or a course. Otherwise the pay eats up the money
        if c["office"] < 2 or self.tried.get(("train", who["id"])) == key or not need and rested or not need and (self.spare() < 500_000 or c["points"] < 40):
            return False
        return self.once(("train", who["id"]), key, "train", who["id"])

    def wants_people(self, c):
        """Is it time to look for one more? One person per game, so the pay never grows faster than the company, and only when the last games pay for it.
        Filling the office at once was tried: the pay of four people eats up the money before they earn anything."""
        if not c["hire"] or c["searching"] or self.spare() < max(400_000, 5 * c["monthly"]):
            return False
        rich = c["cash"] > 14 * (c["monthly"] + 20_000)    # enough for more than a year
        key = len(c["games"])
        sold = [g["earned"] for g in c["games"][-2:]]
        if self.tried.get("hire") == key or len(sold) < 2 or sum(sold) < (8 if rich else 16) * c["monthly"]:
            return False
        self.tried["hire"] = key
        return True

    def begin(self, c):
        """Nothing is being made: people, research and engines first, then the next game. A tutorial can come before any of these windows."""
        waited = c["week"] - self.idle_since    # since the last game was done, building an engine included
        for s in c["staff"]:
            if s["free"] and s["tired"] and self.office("send on vacation", s["id"]):
                self.note(f"{s['name']} goes on vacation")
                self.chat(f"{s['name']} is tired, so you send {'yourself' if s['id'] == 0 else s['name']} on vacation")
                return True
        busy = [s for s in c["staff"] if not s["free"]]
        if self.wants_people(c):
            return self.do("hire") and self.until(lambda: self.window, 4)
        half = sum(n == len(c["games"]) for n, _ in self.rested) < (len(c["staff"]) + 1) // 2
        new = [s for s in c["staff"] if s["free"] and s["welcomed"] and (len(c["games"]), s["id"]) not in self.rested]
        if new and half and not c["course"] and waited < facts.BREAK and c["office"] > 1 and self.study(c, new[-1]):    # research goes first for half of them, or all the points end up in courses
            return True
        for s in c["staff"]:
            if s["free"] and (waited < facts.BREAK or not s["welcomed"] and s["id"] not in self.welcomed) and self.train(c, s):
                if not s["welcomed"]:
                    self.welcomed.add(s["id"])
                return True
        free = [s for s in c["staff"] if s["free"]]
        if free and c["reports"] and c["cash"] > 40_000 and self.office("generate game report", free[-1]["id"]):
            return True
        rested = [s for s in free if len(c["staff"]) == 1 or (len(c["games"]), s["id"]) not in self.rested]
        if rested and waited < facts.BREAK and self.study(c, rested[0]):
            return True
        if busy and (waited < facts.BREAK or len(busy) == len(c["staff"])):
            return False    # everybody works on the next game, so he waits a bit for them. After that they join when they're done
        newest = set(c["engines"][-1]["parts"]) if c["engines"] else set()
        top = max([facts.graphics(p) for p in newest] or [0])
        better = [p for p in c["engine_parts"] if p not in newest and (not facts.graphics(p) or facts.graphics(p) > top)]
        ready = len(better) >= facts.PARTS or any(map(facts.graphics, better))
        ready = ready or c["fans"] >= facts.FANS["medium"] and len(better) >= 3    # from here a medium game can get a 10, and that earns more than five normal ones
        if c["can"]["engine"] and (not c["engines"] or ready) and self.spare() > (150_000 if c["engines"] else 90_000) and self.tried.get("engine") != (len(c["engine_parts"]), len(c["games"])) and self.tried.get("built") != len(c["engine_parts"]):
            return self.once("engine", (len(c["engine_parts"]), len(c["games"])), "create custom engine")
        return self.next_game(c)

    def next_game(self, c):
        """A publisher while he has few fans, otherwise his own idea. The plan comes first, because a sequel has another window."""
        few = c["fans"] < (facts.FANS["large"] if c["can"]["large"] and len(c["staff"]) > 4 else facts.FANS["medium"])
        if self.deal is None and c["can"].get("publishers") and c["can"]["medium"] and len(c["staff"]) > 1 and few and self.spare() > 100_000 and self.tried.get("publisher") != len(c["games"]):
            return self.once("publisher", len(c["games"]), "find publishing deal")
        try:
            if not self.plan:
                self.do("pause")    # the model needs a while, and every week costs money
            plan = self.plan or self.think_of_game()
        except Quit:
            if not c["can"].get("contracts") or self.stuck["jobs"] > 6:
                raise
            self.do("resume")
            self.stuck["jobs"] += 1    # small jobs until there's money for a game
            return self.office("find contract work")
        if self.s.get("paused"):
            self.do("resume")
        if plan["before"] and not self.office("develop sequel"):
            self.plan = {}
            return True
        return bool(plan["before"]) or self.office("develop new game")

    # ---- the whole thing
    def step(self):
        """One look and one thing to do."""
        s = self.look()
        w, c = s["window"], s["company"]
        if s.get("mod", 1) < 3:    # mods are only read when the game starts
            raise Quit(OLD)
        if s["start"]:
            return self.start(s["start"])
        now, before, self.looked = time.time(), self.looked, time.time()
        if not s.get("jammed"):
            self.jammed = 0.0
        elif not w:    # points don't fly while a window is open, so that time doesn't count
            self.jammed += min(now - before, 1)
        if self.jammed > 8:    # the game forgot to open the next part of the work, and would wait forever while the pay runs
            self.jammed = 0.0
            self.note("the game forgot its next step, so he wakes it up")
            return self.do("nudge")
        if c and not (w and w["kind"] == "newGameView") and (c["games"] or c["week"] > 1 or c["game"]):
            self.mine(c["name"])
        if w:    # a tutorial, a message, a choice. There isn't always a tutorial, so he never waits for one.
            self.waiting = None    # another window in front is no reason to wake the game up
            key = f"{w['kind']}|{w['title']}|{w['text'][:80]}"
            self.stuck[key] += 1
            if self.stuck[key] > 250:
                raise Quit(f"I'm stuck on the window \"{w['title'] or w['text'][:40]}\". Can you close it for me?")
            return self.answer(w)
        if not c or s["loading"]:
            return False
        for k in [k for k in self.stuck if isinstance(k, str) and "|" in k]:
            del self.stuck[k]
        if s["menu"]:
            return self.until(lambda: self.window or not self.s["menu"], 1) or self.do("leave")
        if s["paused"] or s["frozen"]:
            return self.do("resume")
        g = c["game"]
        if s["stage"] not in ("PickWorkItems", "GameDefinition"):
            self.waiting = None
        elif self.waiting is None:
            self.waiting = time.time()
        elif time.time() - self.waiting > 5:    # the next window never came
            self.waiting = None
            self.note(f"nothing happens in {s['stage']}, so he wakes the game up")
            return self.do("nudge")
        if g and g["ready"] and not g["done"]:
            self.ready_since = c["week"] if self.ready_since is None else self.ready_since
            if g["bugs"]:
                self.clean = None
            elif self.clean is None:
                self.clean = c["week"]
            if self.clean is not None and c["week"] - self.clean >= facts.POLISH or c["week"] - self.ready_since >= 8:    # fixing bugs helps the reviews, waiting forever costs money
                return self.do("finish")
        elif g and g["working"] and c["can"]["marketing"] and self.advert != g["id"] and s["stage"] == "ExecuteWorkItems" and g["progress"] > .4 and .1 < g["progress"] * 3 % 1 < .8 and self.spare() > 500_000 and not g.get("publisher"):
            self.advert = g["id"]
            return self.office("marketing")
        elif g and g["working"] and c.get("patch") and s["stage"] == "ExecuteWorkItems" and .1 < g["progress"] * 3 % 1 < .7 and c["patch"] < self.spare() * .1 and self.tried.get("patch") != len(c["games"]):
            return self.once("patch", len(c["games"]), "develop patch", c["staff"][-1]["id"])    # the fans are thankful
        if g:
            self.chatter(c, g)
        if g or self.idle_since is None:
            self.idle_since = c["week"]
        if not g and c["idle"] and time.time() > self.nothing:
            if self.begin(c):
                return True
            self.nothing = time.time() + self.WAIT
        return False

    def play(self):
        self.task.playing = self
        self.note("---- starts")
        try:
            self.open()
            while True:
                if not self.step():
                    self.pause(.3)
        except Quit as q:
            if self.halted:    # an order that was on its way may have come after the pause
                try:
                    self.link.send("pause")
                except OSError:
                    pass
            self.note(f"stops: {q}")
            return str(q)
        finally:
            self.done.set()
            self.save()
            self.note(f"---- ends after {self.ask.n} requests to the local model")
