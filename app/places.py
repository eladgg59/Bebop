"""Where a window goes: "make chrome half of my screen", "chrome left, discord top right", "put it on the second screen"."""
import json
import re
from pathlib import Path
from typing import NamedTuple


class Want(NamedTuple):
    name: str           # which window, "" for "it"
    spot: tuple         # (size, side, level), or None to keep its size
    screen: str = ""    # first, second, third, left, right, top, bottom, main, other or tablet
    start: bool = False    # open the program if it isn't open
    off: str = ""       # "tablet" for "back from the tablet": then "it" is a window that is there


FILE = Path(__file__).parent / "screens.json"    # only there when the user said which screen is the first one

WORDS = set("left right top bottom upper lower middle center centre half halves third thirds quarter quarters fourth two one wide narrow big small side corner hand part "
            "of my the a an screen monitor display desktop to on in at into take takes up taking fill fills cover covers be only over just size sized so it's is percent".split())
KEYS = re.compile(r"\b(?:left|right|top|bottom|upper|lower|middle|cent(?:er|re)|half|halves|thirds?|quarters?|fourth|\d+ percent)\b")
VERB = re.compile(r"^(?:make|put|move|snap|place|set|have|get|resize|send|dock|pin|stick|shrink|let)\b ?")
MOVES = re.compile(r"^(?:make|put|move|snap|place|set|have|get|send|dock|pin|stick|swap|switch|throw|drag|bring|open(?: up)?|show(?: me)?|start|launch|change)\b ?")
ORDER = {"1": "first", "one": "first", "1st": "first", "2": "second", "two": "second", "2nd": "second", "3": "third", "three": "third", "3rd": "third", "primary": "main", "next": "other", "upper": "top", "lower": "bottom", "another": "other"}
WHICH = r"first|second|third|1st|2nd|3rd|main|primary|other|next|another"
SCREEN = re.compile(rf"\b(?:(?:the|my) )?(?:(?P<a>{WHICH}|left|right|top|bottom|upper|lower) (?:screen|monitor|display)|(?:screen|monitor|display) (?:number )?(?P<b>one|two|three|[123])\b"
                    r"|(?:screen|monitor|display) (?:on|to) the (?P<c>left|right|top|bottom)|(?:on|to) the (?P<d>tablet))\b")    # tablet() makes "on the tablet" of all he can say for it
BARE = re.compile(rf"\b(?:on|to|onto) (?:the |my )?(?P<a>{WHICH})(?: one)?$")
TABLET = re.compile(r"\b(?P<how>on|onto|to|from|off|(?<=half )of|(?<=side )of|(?<=third )of|(?<=thirds )of|(?<=corner )of|(?<=quarter )of|(?<=part )of)(?: of)? (?:the |my )?tablet(?:'s)?(?: (?:screen|monitor|display))?"
                    r"(?=$|,| (?:and|then|while|on|to|from|in the|at the|full|fullscreen|maximized|left|right|top|bottom|upper|lower|middle)\b)")
TABLET_VERB = re.compile(r"(?:make|put|move|snap|place|get|send|dock|pin|stick|throw|drag|bring|take|pull|switch(?= to\b|$)|change(?= to\b|$)|open(?: up)?|show(?: me)?|start|launch)\b ?")
# "get a game on my tablet", "show me how to draw on my tablet" and "send the photos to my tablet" are about the tablet itself
ITS_OWN = re.compile(r"^(?:up |me )*(?:a|an|some|any|how|what|where|when|why|who|which|if|you|i|we|they|he|she|there)\b|\b(?:battery|storage|wi ?fi|charger|charging|files?|folders?|photos?|links?|updates?|wallpaper|brightness)$")
NO_TABLET = "Your tablet isn't connected as a screen right now."
SIDE = re.compile(r" (?:side by side|next to each other|beside each other|together on (?:the|my) screen|in split screen|on a split screen|in a split screen)$")
NOT_WINDOWS = re.compile(r"\b(?:volume|sound|brightness|video|text|font|speed|timer|music|song|mouse|cursor|message|panel)\b")
NAMES = {"left_half": ("half", "left", ""), "right_half": ("half", "right", ""), "top_half": ("half", "", "top"), "bottom_half": ("half", "", "bottom"),
         "top_left": ("quarter", "left", "top"), "top_right": ("quarter", "right", "top"), "bottom_left": ("quarter", "left", "bottom"), "bottom_right": ("quarter", "right", "bottom"),
         "left_third": ("third", "left", ""), "middle_third": ("third", "middle", ""), "right_third": ("third", "right", ""),
         "left_two_thirds": ("two thirds", "left", ""), "right_two_thirds": ("two thirds", "right", ""), "middle": ("half", "middle", ""),
         "half": ("half", "", ""), "third": ("third", "", ""), "two_thirds": ("two thirds", "", "")}
WIDTH = {"half": 1 / 2, "third": 1 / 3, "two thirds": 2 / 3, "quarter": 1 / 4}


def spot(t):
    """(how big, left/right/middle or "", top/bottom or "") from words like "on the left third of my screen"."""
    has = lambda w: re.search(rf"\b(?:{w})\b", t)
    p = re.search(r"\b(\d+) percent\b", t)
    size = f"{p[1]} percent" if p else "two thirds" if has("two thirds?|wide|big") else "third" if has("thirds?|narrow|small") else "quarter" if has("quarters?|fourth") else "half" if has("half|halves") else ""
    if p and not 15 <= int(p[1]) <= 95:
        return None
    side = "left" if has("left") else "right" if has("right") else "middle" if has("middle|center|centre") else ""
    level = "top" if has("top|upper") else "bottom" if has("bottom|lower") else ""
    if side in ("left", "right") and level:
        size = "quarter"    # the corners
    elif size == "quarter" and not side and not level:
        side, level = "left", "top"
    elif has("corner"):
        size, side, level = "quarter", side if side != "middle" else "left", level or "top"
    return size or "half", side, level


def box(s, area):
    """The part of the screen (left, top, width, height) that a spot is."""
    size, side, level = s
    x, y, W, H = area
    if level and side in ("left", "right"):
        w, h = 1 / 2, 1 / 2
    elif level:
        w, h = 1, WIDTH.get(size) or int(size.split()[0]) / 100
    else:
        w, h = WIDTH.get(size) or int(size.split()[0]) / 100, 1
    left = {"left": 0, "right": 1 - w, "middle": (1 - w) / 2}.get(side, 0)
    top = 1 - h if level == "bottom" else 0
    a, b, c, d = round(W * left), round(H * top), round(W * (left + w)), round(H * (top + h))
    return x + a, y + b, c - a, d - b


def say(s):
    size, side, level = s
    if level and side in ("left", "right"):
        return f"in the {level} {side} corner"
    if side == "middle" and size == "half":
        return "in the middle"
    return f"on the {level or side} {size}" + (" of the screen" if "percent" in size else "")


def order():
    """The names of the screens in the order the user gave them, or []."""
    try:
        got = json.loads(FILE.read_text(encoding="utf-8"))
        return [n for n in got if isinstance(n, str)] if isinstance(got, list) else []
    except (OSError, ValueError):
        return []


def number(screens):
    """The screens in order: the first, the second. The user's own order counts, otherwise the numbers Windows gives them."""
    mine = order()
    if {s["name"] for s in screens} == set(mine):
        return sorted(screens, key=lambda s: mine.index(s["name"]))
    return sorted(screens, key=lambda s: int((re.findall(r"\d+$", s["name"]) or ["99"])[0]))


def find_screen(which, screens, now):
    """The screen the user means, or None. screens are in order, now is the one the window is on."""
    if which == "tablet":    # by what it is, since its number changes
        return next((s for s in screens if s.get("tablet")), None)
    if which in ("first", "second", "third"):
        i = ("first", "second", "third").index(which)
        return screens[i] if i < len(screens) else None
    if which == "main":
        return next((s for s in screens if s["main"]), None)
    if which == "other":
        ids = [s["id"] for s in screens]
        return screens[(ids.index(now) + 1) % len(screens)] if now in ids and len(screens) > 1 else None
    if len(screens) < 2:
        return None
    middle = lambda s: (s["area"][0] + s["area"][2] / 2, s["area"][1] + s["area"][3] / 2)
    axis = 0 if which in ("left", "right") else 1
    if len({middle(s)[axis] for s in screens}) < 2:
        return None    # "the left screen" when they are above each other
    return (min if which in ("left", "top") else max)(screens, key=lambda s: middle(s)[axis])


def call_screen(screen, screens):
    """"the second screen, the left one". The side is said too, so a wrong number shows right away."""
    if screen.get("tablet"):
        return "the tablet"
    if len(screens) < 2:
        return "your screen"
    names = ("first", "second", "third", "fourth", "fifth", "sixth")
    side = next((w for w in ("left", "right", "top", "bottom") if len(screens) == 2 and (f := find_screen(w, screens, None)) and f["id"] == screen["id"]), "")
    return f"the {names[min(5, [s['id'] for s in screens].index(screen['id']))]} screen" + (f", the {side} one" if side else "")


def moved(box, old, new):
    """The same place and share of another screen."""
    x, y, w, h = box
    a, b, c, d = old
    A, B, C, D = new
    W, H = min(C, round(w * C / c)), min(D, round(h * D / d))
    return min(max(A, A + round((x - a) * C / c)), A + C - W), min(max(B, B + round((y - b) * D / d)), B + D - H), W, H


def about_screens(t):
    """("order", which, number), ("flip",), ("swap",), ("where", window) or None."""
    t = " ".join(t.replace("monitors", "screens").replace("monitor", "screen").replace("displays", "screens").replace("display", "screen").split())
    if re.fullmatch(r"(?:swap|switch|flip|change|reverse) (?:the |my )?(?:screen numbers|numbers (?:of|on) (?:the |my )?screens)|(?:the |my )?screens? (?:numbers )?are (?:the other way(?: a?round)?|swapped|switched|reversed)|(?:it's|its) the other way a?round", t):
        return ("flip",)
    m = re.fullmatch(r"(?:the |my )?(left|right|top|bottom|main|other) (?:screen|one) is (?:the |my |screen |number )*(first|second|one|two|1|2)(?: (?:one|screen))?", t) \
        or re.fullmatch(r"(?:the |my )?(first|second) (?:screen|one) is (?:the |my )?(left|right|top|bottom|main)(?: (?:one|screen))?", t)
    if m:
        a, b = (ORDER.get(g, g) for g in m.groups())
        return ("order", a, b) if b in ("first", "second") else ("order", b, a)
    if re.fullmatch(r"(?:swap|switch|flip|exchange|trade) (?:(?:the|my|both|all|all the|all my|the two|my two) (?:screens|windows)(?: (?:on|of|between) (?:the |my |both |the two |my two )?screens)?|everything|screens with each other|what's on (?:the|my) screens|(?:the )?windows (?:on|of|between) (?:the |my |both )*screens)", t):
        return ("swap",)
    m = re.fullmatch(r"(?:what|which) screen(?: is|'s) (.+?)(?: (?:on|in))?(?: now| right now)?|(?:what|which) screen is it", t) or re.fullmatch(r"is (.+?) on (?:the |my )?(?:first|second|left|right|main|other) screen", t) \
        or re.fullmatch(r"is (\w+(?: \w+)?) on (?:the |my )?tablet(?: screen)?", t)
    if m:
        return ("where", m[1] or "it")
    return None


def tablet(t):
    """(the same words with the tablet said in one way, "tablet" if something has to come back from it).
    "to my tablet's screen" becomes "to the tablet", "back from the tablet" becomes "to the main screen". The words are "" if he only talks about his tablet."""
    t = " ".join(t.replace("\u2019", "'").split())
    m = TABLET.search(re.sub(r" (?:right now|now|instead|again|too)$", "", t))
    if not m:
        return t, ""
    t = re.sub(r" (?:right now|now|instead|again|too)$", "", t).replace("full screen", "full").replace("fullscreen", "full")
    t = re.sub(r"^(?:maximi[sz]e|full) (.+?)(?= (?:on|onto|to) (?:the |my )?tablet\b)", r"put \1 full", t)
    m = TABLET.search(t)
    before, after, away = t[:m.start()].strip(), t[m.end():], m["how"] in ("from", "off")
    verb = TABLET_VERB.match(before)
    what = before[verb.end():].strip() if verb else before
    if not verb and before or ITS_OWN.search(what) or away and not what or re.fullmatch(r"(?:switch|put|start|open(?: up)?) on", before + " " + m["how"]):
        return "", ""
    if not away:
        before = re.sub(rf" (?:back )?from {SCREEN.pattern}", "", before)    # "from the second screen to the tablet"
        return f"{before} {'to' if m['how'] in ('to', 'onto') else 'on'} the tablet{after}".strip(), ""
    if not re.match(r"(?:move|put|bring|take|get|drag|throw|pull|send)\b", before):
        return "", ""
    before = re.sub(r" back$", "", re.sub(r"^\w+ (?:back )?", "move ", before))
    if before == "move":
        return "", ""
    named = SCREEN.search(before + after) or BARE.search(before + after)
    return before + ("" if named else " to the main screen") + after, "tablet"


def clause(t, verb, screens=False):
    """What one part of the request wants, or None. screens is True when another part names a screen, so "the second" is one too."""
    on = SCREEN.search(t) or (BARE.search(t) if screens else None)
    if on:
        which = next(g for g in on.groupdict().values() if g)
        rest, m = " ".join((t[:on.start()] + " screen " + t[on.end():]).split()), MOVES.match(t)
        if verb and not m:
            return None
        words = MOVES.sub("", rest).split()
        n = len(words)
        while n and (words[n - 1] in WORDS or words[n - 1] in ("onto", "over", "full", "whole", "entire", "maximized", "from", "there") or words[n - 1].isdigit()):
            n -= 1
        name, tail = " ".join(words[:n]), " ".join(words[n:])
        name = re.sub(r" (?:tab|window|app)? ?(?:from|over|back)$", "", name)
        if which == "tablet" and "screen" in name.split():    # "on the tablet to watch a movie"
            return None
        if len(name.split()) > 5 or NOT_WINDOWS.search(name.replace("apple music", "")) or name in ("i", "you", "we", "they", "he", "she", "me", "go", "look"):
            return None
        s = ("full", "", "") if re.search(r"\b(?:full|whole|entire|maximized)\b", tail) else spot(tail) if KEYS.search(tail) else None
        return Want(name or "it", s, ORDER.get(which, which), bool(m and re.match(r"open|start|launch", m[0])))
    m = VERB.match(t)
    if verb and not m:
        return None
    words = (t[m.end():] if m else t).split()
    n = len(words)
    while n and (words[n - 1] in WORDS or re.fullmatch(r"\d+", words[n - 1]) and n < len(words) and words[n] == "percent"):
        n -= 1
    name, tail = " ".join(words[:n]), " ".join(words[n:])
    if name in ("i", "you", "we", "they", "he", "she", "me"):
        return None
    if not name:    # "make it half": "it" isn't one of the words, but "move the left" is about nothing
        return None
    s = spot(tail) if KEYS.search(tail) and not NOT_WINDOWS.search(name) and len(name.split()) <= 5 else None
    return Want(name, s) if s else None


def parse(t):
    """[Want] or None. t is already in small letters."""
    t = re.sub(r"(\d+) ?%", r"\1 percent", t.replace("you tube", "youtube").replace("half-screen", "half").replace("-", " "))
    t, off = tablet(t)
    if re.fullmatch(r"(?:(?:make|do|give me|use|open|turn on|go) )?(?:a |the |into |to |in )?split ?screen(?: mode)?|split (?:my |the )?screen(?: in (?:half|two))?", t):
        return [Want("", ("half", "left", "")), Want("the next window", ("half", "right", ""))]
    if re.fullmatch(r"(?:swap|switch|change|next|other)(?: to the)?(?: (?:other|next))? (?:screens?|monitors?|displays?)", t):    # "swap monitors": the window he used last
        return [Want("it", None, "other")]
    m = re.fullmatch(r"(?:split|share) (?:my |the )?screen (?:between|with|for) (.+?) and (.+)", t)
    beside = SIDE.search(t)
    if not m and beside:
        m = re.fullmatch(r"(.+?) and (.+)", VERB.sub("", re.sub(r"^(?:show(?: me)?|open) ", "", t[:beside.start()])))
    if m:
        return [Want(m[1], ("half", "left", "")), Want(m[2], ("half", "right", ""))]
    parts = [p for p in re.split(r"(?:,? (?:and|then|while|with)(?: then)? |, ?)", t) if p]
    if not 1 <= len(parts) <= 4:
        return None
    out = [clause(p, i == 0 and (len(parts) == 1 or bool(VERB.match(p))), bool(SCREEN.search(t))) for i, p in enumerate(parts)]
    return [w._replace(off=off) if off else w for w in out] if all(out) else None
