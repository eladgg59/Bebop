"""How Skydive finds his way in programs that nobody taught him. Nothing in here is about one program.

He remembers what he found out himself: what a button opened, which steps worked for a request, and which led nowhere (class Knows, saved in
"skydive knows.json" on this PC). He also reads a whole window, row by row, so he can answer questions about what is in it (rows).
What he types is never saved, and only the model on this PC gets to see these notes."""
import json
import re
import threading
from pathlib import Path

import hands
import pc as pclib

FILE = Path(__file__).parent / "skydive knows.json"
LOCK = threading.Lock()
PROGRAMS, PLACES, WAYS = 60, 40, 14    # the most he keeps: programs, and for each one places and requests
WAYS_IN = """Ways to find something in any program, also one you don't know:
- tabs and the list at the side, then menus, then buttons with only a sign such as three lines, three dots or a gear
- the program's own search or filter box, or the keys ctrl+f or ctrl+k
- scroll down in the part of the window where it could be, or right click the thing it is about
- go back and take another door. If a door didn't lead there, don't take it again"""
LITTLE = set("a an and are as at be can could do for from go i in into is it its list me my of on one open please show tell that the them then there this to up us what which who with you your".split())


def words(text):
    """The words that say what a request is about."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[^\W_]{2,}", text.lower())} - LITTLE


def program(win):
    """The program or website that a window shows, as a short name."""
    app = win["app"].lower().removesuffix(".exe")
    if win["app"] not in pclib.BROWSERS:
        return app
    title = hands.BROWSER_END.sub("", win["title"])
    return re.split(r"\s+[-–—|]\s+", title)[-1].strip().lower()[:40] or app


class Knows:
    """What he found out himself, for each program: {places: {button: what it opened}, ways: [{goal, steps, worked, dead}]}."""

    def __init__(self):
        self.data = {}
        try:
            data = json.loads(FILE.read_text(encoding="utf-8"))
            self.data = {k: v for k, v in data.items() if isinstance(v, dict) and isinstance(v.get("places"), dict) and isinstance(v.get("ways"), list)} if isinstance(data, dict) else {}
        except (OSError, ValueError):    # the first time, or a broken file
            pass

    def about(self, name):
        mine = self.data.pop(name, None) or {"places": {}, "ways": []}    # the program he used last goes to the end, and the oldest one is forgotten first
        self.data[name] = mine
        return mine

    def opened(self, win, label, fresh):
        """A click on label showed these new things. Names of people in a chat program aren't kept."""
        if hands.PRIVATE.search(win["title"]) or not 1 < len(label) <= 50 or re.search(r"\bdirect message\b|\bunread\b|\b(?:offline|online|idle)\b|\d{4,}", label, re.I):
            return
        places = self.about(program(win))["places"]
        places.pop(label, None)
        places[label] = "" if hands.is_discord(win) else ", ".join(f[:30] for f in fresh[:4])
        while len(places) > PLACES:
            places.pop(next(iter(places)))

    def learned(self, win, goal, steps, worked, dead):
        """How a request went. A way that works replaces the one from before."""
        if hands.PRIVATE.search(win["title"]) or not (steps or dead):
            return
        goal, mine = " ".join(goal.split("\n")[0].split())[:160], self.about(program(win))
        same = [w for w in mine["ways"] if words(w["goal"]) == words(goal)]
        if not worked and any(w["worked"] for w in same):    # it worked once, so that is still the best he knows
            return
        mine["ways"] = [w for w in mine["ways"] if w not in same][-(WAYS - 1):] + [{"goal": goal, "steps": steps[-10:] if worked else [], "worked": worked, "dead": dead[-8:]}]

    def wrong(self, goal):
        """The user says it didn't work, so the way he just learned doesn't count."""
        for mine in self.data.values():
            for way in mine["ways"]:
                if way["worked"] and words(way["goal"]) == words(goal):
                    way.update(worked=False, dead=way["steps"][-8:], steps=[])

    def save(self):
        with LOCK:
            while len(self.data) > PROGRAMS:
                self.data.pop(next(iter(self.data)))
            try:
                part = FILE.with_suffix(".new")    # so the file is never half written
                part.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
                part.replace(FILE)
            except OSError:    # then he only forgets it
                pass

    def tell(self, win, goal):
        """What helps with this request in this program, as text for the model. Places that have to do with the request come first."""
        mine, about = self.data.get(program(win)), words(goal)
        if not mine:
            return ""
        out = []
        alike = lambda w: len(about & words(w["goal"])) / max(1, len(about | words(w["goal"])))
        for way in sorted((w for w in mine["ways"] if alike(w) >= .34), key=alike, reverse=True)[:2]:
            out.append(f"This worked for \"{way['goal']}\": {'; '.join(way['steps'])}" if way["worked"] else f"This led nowhere for \"{way['goal']}\": {'; '.join(way['dead'])}")
        places = sorted(reversed(mine["places"].items()), key=lambda p: -len(about & words(" ".join(p))))[:10]
        if places:
            out.append("Doors you know here: " + "; ".join(f"{name}" + (f" opens {what}" if what else "") for name, what in places))
        return "What you found out yourself about this program earlier. It may have changed since then:\n" + "\n".join(f"- {o}" for o in out) + "\n\n" if out else ""


def rows(things, area):
    """Named things as lines of text, from top to bottom. What stands beside each other goes on one line, so a name keeps its price. things: [(name, (left, top, right, bottom))]."""
    left, top, W, H = area
    seen, kept = set(), []
    for name, b in things:
        name = " ".join(name.split())
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if not name or not (left <= x < left + W and top <= y < top + H) or (name, round(x / 12), round(y / 8)) in seen:
            continue
        seen.add((name, round(x / 12), round(y / 8)))
        kept.append((y, x, name[:200], b))
    kept.sort(key=lambda k: -(k[3][2] - k[3][0]) * (k[3][3] - k[3][1]))
    alone = []
    for k in kept:    # a row often has the words of everything in it as its own name
        if not any(k[2] in big[2] and big[3][0] <= k[1] <= big[3][2] and big[3][1] <= k[0] <= big[3][3] for big in alone):
            alone.append(k)
    out, at = [], None
    for y, x, name, _ in sorted(alone, key=lambda k: k[:2]):
        if at is not None and y - at < 9:
            out[-1].append((x, name))
        else:
            out.append([(x, name)])
            at = y
    return [" | ".join(n for _, n in sorted(row)) for row in out]
