"""Bebop's pen: circles, arrows and lines on top of the real screen, and small cards with a chart, a diagram or a sketch.

Everything here is only paint. The marks let every click through to the program under them, nothing takes the keyboard,
and the model only fills in names and numbers: no code that it writes is ever run.
"""
import json
import math
import random
import re
import time

from PySide6.QtCore import QPoint, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

import actions
import pc

FAMILY = "Segoe UI"
INK, DIM, PEN = QColor("#e4f6ff"), QColor("#86a9bf"), QColor("#35d6ff")
COLORS = ["#35d6ff", "#ffb84d", "#3ce6a8", "#ff6f9f", "#b18cff", "#4c8dff", "#ffe066", "#ff8f6b"]
NAMED = {"blue": "#4c8dff", "cyan": "#35d6ff", "green": "#3ce6a8", "orange": "#ff9f43", "pink": "#ff6f9f", "purple": "#b18cff", "red": "#ff5a5a",
         "yellow": "#ffe066", "white": "#e4f6ff", "black": "#04101d", "gray": "#86a9bf", "grey": "#86a9bf", "brown": "#b07a4b"}
MARKS = ("circle", "arrow", "underline", "box")
KINDS = ("bars", "line", "pie", "timeline", "flow", "list", "sketch")
SHAPES = ("circle", "box", "triangle", "line", "text")
MOST = {"bars": 12, "line": 40, "pie": 8, "timeline": 10, "flow": 12, "list": 10}
STAY = 25    # seconds until marks fade by themselves


# ---- what the user asks for
VERBS = {"circle": "circle", "underline": "underline", "highlight": "box", "mark": "circle", "box": "box"}
NOT_HERE = re.compile(r"\b(?:youtube|google|video|videos|steam|as (?:read|unread|done|spam)|on discord)\b")
POINTS = re.compile(r"^(?:circle|underline|highlight|mark)(?! back\b) .+|^(?:draw|put|make) (?:a |an )?(?:circle|arrow|box|line|square|rectangle) (?:around|to|at|on|under|over|pointing (?:to|at)|next to) .+"
                    r"|^point (?:to|at|out|me to) .+|^show me where .+")
WHERE = re.compile(r"^(?:where(?:'s| is| are)|show me) (?:the |my )?(.+? (?:button|icon|tab|setting|settings|option|menu|link|box|switch))$")
STEPS = re.compile(r"^(?:walk|guide|take|lead) me through\b|^guide me\b|^show me how\b|^teach me how\b|\bstep by step\b")
CARD = re.compile(r"^(?:draw|sketch|doodle|plot|chart|graph|diagram)\b(?! the line)|^(?:make|show|give|create|build|do|explain|compare|put)\b.*\b(?:chart|graph|diagram|timeline|flow ?chart|pie|drawing|sketch)\b"
                  r"|\b(?:as|in|with|on) a (?:\w+ )?(?:chart|graph|diagram|timeline|flow ?chart|drawing|sketch|card)\b|\bon (?:a|the|that) card\b|^(?:make|create|give|show|draw)(?: me)? (?:a |another )card\b")
HERE = re.compile(r"\b(?:this|that|these|those|here|screen|page|window)\b")
AGAIN = re.compile(r"\b(?:it|that|this|the (?:last |same )?(?:chart|graph|diagram|timeline|card|drawing|sketch|bars?|picture|list|flow ?chart))\b")
CLEAR = re.compile(r"(?:clear|erase|remove|delete|hide|close|wipe|get rid of|clean)(?: up)? (?:(?:all|all of|all the|the|your|that|this|those|these|my) ?)*"
                   r"(?:drawings?|marks?|circles?|arrows?|cards?|charts?|graphs?|diagrams?|sketch(?:es)?|timelines?|shapes?|squares|rectangles|triangles|stars|hearts|everything(?: that)? you(?: have|'ve)? (?:drew|drawn)|lines on (?:the|my) screen|(?:drawings?|marks?) (?:on|from|off) (?:the|my) screen)|stop drawing")
ONWARD = re.compile(r"(?:(?:ok|okay|yes|yeah|yep|alright|cool|and|now) )*(?:next|next step|done|i did(?: it| that)?|did it|go on|continue|what(?:'s)? next|now what|then what|i clicked(?: it)?|clicked(?: it)?|ready|okay|ok|got it)")


def words(line):
    return " ".join(actions.plain(line).replace("’", "'").split())


def clears(line):
    return bool(CLEAR.fullmatch(words(line)))


def onward(line):
    """True for "done" or "next" while he waits for the user's click."""
    return bool(ONWARD.fullmatch(" ".join(re.sub(r"[^a-z' ]", " ", line.lower()).split())))


def wants(line):
    """What a request needs: "point" (marks on the screen), "steps" (show how to do something), "card", or ""."""
    t = words(line)
    if clears(line) or actions.MORE.search(t):
        return ""
    if (POINTS.search(t) or WHERE.search(t)) and not NOT_HERE.search(t):
        return "point"
    if STEPS.search(t) and not NOT_HERE.search(t):
        return "steps"
    return "card" if CARD.search(t) else ""


def needs_screen(line):
    kind = wants(line)
    return kind in ("point", "steps") or (kind == "card" and bool(HERE.search(words(line))))


def target(line):
    """("circle", "subscribe") from "circle the subscribe button", or None if the model has to work it out."""
    t = words(line)
    if wants(line) != "point":
        return None
    m = re.match(r"(circle|underline|highlight|mark) (?:the |my |where )?(.+)", t)
    if m:
        shape, name = VERBS[m[1]], m[2]
    else:
        m = re.match(r"(?:draw|put|make) (?:a |an )?(circle|arrow|box|line|square|rectangle) (?:around|to|at|on|under|over|pointing (?:to|at)|next to) (?:the |my )?(.+)", t)
        if m:
            shape, name = {"line": "underline", "square": "box", "rectangle": "box"}.get(m[1], m[1]), m[2]
        else:
            m = re.match(r"point (?:to|at|out|me to) (?:the |my )?(.+)|show me where (?:the |my |i can find )*(.+?)(?: is| are)?$", t) or WHERE.search(t)
            if not m:
                return None
            shape, name = "arrow", next(g for g in m.groups() if g)
    name = re.sub(r"(?: button| icon| link)?(?: (?:on|in) (?:the|my|this) (?:screen|page|window))?$", "", name)
    if not name or len(name.split()) > 6 or re.search(r"\b(?:and|every|all|both|i|you|it|this|that|which|biggest|best|wrong|mistakes?|errors?)\b", name):
        return None
    return shape, name


# ---- plain shapes, straight on the screen
FIGURES = {"square": "square", "cube": "square", "box": "square", "rectangle": "rectangle", "circle": "circle", "ring": "circle", "ball": "circle", "oval": "oval", "ellipse": "oval",
           "triangle": "triangle", "star": "star", "heart": "heart", "diamond": "diamond", "pentagon": "pentagon", "hexagon": "hexagon", "line": "line", "arrow": "arrow", "cross": "cross", "x": "cross"}
ONE = "|".join(sorted(FIGURES, key=len, reverse=True))
PAINTS = "|".join(NAMED)
SIZES = {"tiny": .08, "small": .13, "little": .13, "big": .42, "large": .42, "huge": .65, "giant": .65, "massive": .65}
USUAL = .24    # of the screen's height
COUNT = {"two": 2, "2": 2, "three": 3, "3": 3, "four": 4, "4": 4, "five": 5, "5": 5}
CARDS = {"chart": 0, "graph": 0, "diagram": 0, "timeline": 0, "card": 0, "sketch": 0}
ON_SCREEN = re.compile(r"\b(?:on|in|to|of|at|onto) (?:(?:the|my) )?(?:(?:first|second|third|left|right|main|other) (?:screen|monitor|display)|(?:screen|monitor) (?:one|two|three|[123])|tablet(?: (?:screen|monitor|display))?|screen|monitor|display)\b")
PLACE = re.compile(r"\b(?:(?:right )?(?:in|to|at|into|on|onto|towards?) )?(?:the |my )?(?:very |exact |dead )?((?:(?:top|bottom|upper|lower|left|right|middle|cent(?:er|re))(?: |$))+)(?:(?:hand )?(?:side|corner|edge|part)\b)?")
OTHERS = re.compile(r"\b(?:windows?|tabs?|apps?|browser|chrome|discord|steam|youtube|videos?|volume|music|song|files?|folders?|button|icon|timers?|panel|game|text|message)\b|\b(?:left|right|top|bottom|side|middle) of (?!the screen|my screen|the monitor|screen)")


def named_screen(t):
    m = re.search(r"\b(first|second|third|left|right|main|other) (?:screen|monitor|display)\b|\b(?:screen|monitor) (one|two|three|[123])\b|\b(?:on|onto|to) (?:the |my )?(tablet)\b", t)
    return "" if not m else m[1] or m[3] or {"1": "first", "one": "first", "2": "second", "two": "second"}.get(m[2], "third")


def place_of(t):
    """((x, y), the rest of the words): 0 is left or top, .5 the middle, 1 right or bottom, None where he didn't say."""
    m = PLACE.search(t)
    if not m:
        return None, t
    w = m[1].split()
    x = 0 if "left" in w else 1 if "right" in w else None
    y = 0 if "top" in w or "upper" in w else 1 if "bottom" in w or "lower" in w else None
    if any(v in ("middle", "center", "centre") for v in w):
        x, y = .5 if x is None else x, .5 if y is None else y
    return (x, y), t[:m.start()] + " " + t[m.end():]


def shapes(line):
    """The plain shapes to draw, for "draw a big red square in the top left", or [] if it's anything else."""
    t = words(line)
    m = re.match(r"(?:draw|sketch|paint|make|put|create|add|show|give)(?: me| us)? (.+)", t)
    if not m or actions.MORE.search(t):
        return []
    out = []
    for part in re.split(r",? and (?=(?:an?|two|three|four|five|[2-5]) )|, (?=(?:an?|two|three|four|five|[2-5]) )", m[1]):
        got = re.match(rf"(?:(an?|one|another|the|{'|'.join(COUNT)}) )?((?:\w+ )*?)({ONE})(e?s)?\b(.*)", part)
        if not got or not got[1] or (got[1] == "the" and got[3] == "line") or bool(got[4]) != (got[1] in COUNT):
            return []
        a = {"shape": FIGURES[got[3]], "color": "", "size": USUAL, "fill": False, "screen": named_screen(got[5]), "at": None}
        at, rest = place_of(ON_SCREEN.sub(" ", got[5]))
        a["at"] = at
        for w in (got[2] + " " + rest).split():
            if w in NAMED:
                a["color"] = w
            elif w in SIZES:
                a["size"] = SIZES[w]
            elif w in ("filled", "solid", "full"):
                a["fill"] = True
            elif w not in ("simple", "nice", "new", "normal", "regular", "plain", "really", "very", "in", "color", "colored", "shape", "shaped", "for", "me", "please", "now", "again", "here", "with", "the", "just", "basic", "of", "my"):
                return []
        out += [a] * COUNT.get(got[1], 1)
    return out[:8]


IN_PAINT = re.compile(r"(?:,? (?:on|in|into|with|using|inside) (?:the |my )?(?:ms |microsoft )?paint(?: app| program| window)?|^(?:open|go to|in|on|use|start) (?:the |my )?(?:ms |microsoft )?paint(?: app)?,? (?:and |then |and then |to )?(?=draw|sketch|make|put|paint))\b")


def paints(line):
    """The plain shapes for Paint, for "draw me a circle on Paint", or []."""
    t = words(line)
    rest = " ".join(IN_PAINT.sub("", t, count=1).split())
    return shapes(rest) if rest != t else []


def white_room(img, cols=160, rows=90):
    """The biggest empty white rectangle in a picture as (left, top, right, bottom) from 0 to 1: the free part of Paint's sheet. None if there's no good one."""
    small = img.convertToFormat(QImage.Format_RGB32)
    W, H = small.width(), small.height()
    raw, line = bytes(small.constBits()), small.bytesPerLine()
    white = lambda x, y: min(raw[y * line + x * 4:y * line + x * 4 + 3]) >= 254
    grid = [[all(white(min(W - 1, int((c + dx) * W / cols)), min(H - 1, int((r + dy) * H / rows))) for dx in (.1, .5, .9) for dy in (.1, .5, .9)) for c in range(cols)] for r in range(rows)]
    best, high = (0, None), [0] * cols
    for r in range(rows):
        high = [h + 1 if grid[r][c] else 0 for c, h in enumerate(high)]
        stack = []
        for c, h in enumerate([*high, 0]):
            start = c
            while stack and stack[-1][1] >= h:
                start, tall = stack.pop()
                wide = c - start
                size = min(wide * 16 / cols, tall * 9 / rows) * 100 + wide * tall / 1000    # big enough both ways
                if tall and size > best[0]:
                    best = size, (start / cols, (r + 1 - tall) / rows, c / cols, (r + 1) / rows)
            stack.append((start, h))
    box = best[1]
    return box if box and (box[2] - box[0]) * W >= 120 and (box[3] - box[1]) * H >= 120 else None


def strokes(ask, sheet, wide=16, high=9):
    """The lines of a shape on this sheet, as lists of spots from 0 to 1 of the screen, the size he asked for but never outside."""
    l, t, r, b = sheet[0] * wide, sheet[1] * high, sheet[2] * wide, sheet[3] * high
    kx, ky = {"rectangle": (1.6, 1), "oval": (1.6, 1), "line": (1.6, .02), "arrow": (1.5, .5), "triangle": (1.1, 1)}.get(ask["shape"], (1, 1))
    size = min(max(.2, min(1, ask["size"] * 1.9)) * (b - t), (r - l) * .9 / kx, (b - t) * .9 / ky)
    w, h = size * kx, size * ky
    at = ask["at"] or (.5, .5)
    put = lambda k, lo, hi, s: lo + (hi - lo) * .04 + ((hi - lo) * .92 - s) * (.5 if k is None else k)
    box = QRectF(put(at[0], l, r, w), put(at[1], t, b, h), w, h)
    lines = [outline_of(ask["shape"], box)]
    if ask["shape"] == "cross":
        lines.append([box.topRight(), box.bottomLeft()])
    if ask["shape"] == "arrow":
        tip = QPointF(box.right(), box.center().y())
        lines = [[QPointF(box.left(), tip.y()), tip], [QPointF(tip.x() - w * .22, tip.y() - h * .4), tip, QPointF(tip.x() - w * .22, tip.y() + h * .4)]]
    return [[(p.x() / wide, p.y() / high) for p in line] for line in lines]


def changed(before, after, box):
    """Did something appear inside this part of the picture?"""
    cut = lambda i: i.copy(round(box[0] * i.width()), round(box[1] * i.height()), round((box[2] - box[0]) * i.width()), round((box[3] - box[1]) * i.height())).convertToFormat(QImage.Format_RGB32)
    a, b = bytes(cut(before).constBits()), bytes(cut(after).constBits())
    return sum(a[i] != b[i] for i in range(0, min(len(a), len(b)), 4)) > 60


def spoken(names):
    names = [f"{'an' if n[0] in 'aeiou' else 'a'} {n}" for n in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def change(line):
    """What to do with something he drew: {"shape" he names or "", "it": he only says it, and one of at, by, scale, color, become, remove}, or None."""
    t = words(line)
    if actions.MORE.search(re.sub(r"^.*?\byou (?:just )?(?:drew|made|draw)\b", "", t)) or len(t.split()) > 18 or OTHERS.search(ON_SCREEN.sub(" ", t)) or re.search(r"\bfull ?screen\b", t):
        return None
    noun = re.search(rf"\b(?:the|that|this|your)(?: (?:last|other|{PAINTS}|big|small|little))* ({ONE}|drawing|shape|{'|'.join(CARDS)})\b", t)
    said = noun[1] if noun else ""
    drew = bool(re.search(r"\byou (?:just )?(?:drew|made|draw)\b", t))
    it = bool(re.search(r"\b(?:it|that|this)\b", t))
    bare = re.fullmatch(r"(?:(?:a (?:little )?bit|a little|much|more|even|slightly|way) )*(?:to the |in the )?(?:bigger|larger|smaller|left|right|middle|center|up|down|higher|lower)(?: more)?", t)
    if not (noun or drew or it or bare):
        return None
    out = {"shape": FIGURES.get(said, ""), "card": said in CARDS, "it": not (noun or drew), "screen": named_screen(t)}
    act = t[noun.end():] if noun and re.search(r"\b(?:move|bring|put|make|turn|place|color|delete|remove|erase)\b", t[noun.end():]) else t
    if re.match(r"(?:delete|remove|erase|clear|hide|get rid of|wipe|take away)\b", act.strip(" ,")):
        return {**out, "remove": True}
    m = re.search(r"\b(?:(a (?:little )?bit|a little|slightly|much|way|a lot|twice|two times|double|three times|half)(?: as)? )?(?:the size\b|(bigger|larger|big|large|huge|smaller|small|tiny)\b)|\b(double|halve)\b", act)
    if m and re.search(r"\b(?:make|double|halve|bigger|smaller|larger|resize|turn)\b", act):
        less = (m[2] or "") in ("smaller", "small", "tiny") or m[1] == "half" or m[3] == "halve"
        k = 2 if m[1] in ("much", "way", "a lot", "twice", "two times", "double", "half") or m[3] or m[2] in ("huge", "tiny") else 3 if m[1] == "three times" else 1.2 if m[1] else 1.5
        return {**out, "scale": 1 / k if less else k}
    verb = re.search(r"\b(make|turn|change|colou?r|paint|fill)\b", act)
    if verb:
        paint = re.search(rf"\b({PAINTS})\b", act[verb.end():])
        new = re.search(rf"\b(?:an?|into an?) (?:(?:{PAINTS}) )?({ONE})\b(?! (?:chart|graph))", act[verb.end():])
        if new:
            return {**out, "become": FIGURES[new[1]], **({"color": paint[1]} if paint else {})}
        if paint or verb[1] == "fill":
            return {**out, "color": paint[1] if paint else "", "fill": True if verb[1] == "fill" else None}
    if not bare and not re.search(r"\b(?:move|bring|put|place|drag|shift|center|centre|send|get|take|slide|push|pull|have)\b", act):
        return None
    clean = ON_SCREEN.sub(" ", act)
    m = re.search(r"\b(?:(a (?:little )?bit|a little|slightly|more|further|farther|much|way|a lot)(?: more)? )?((?:to|towards) the )?(left|right|up|down|higher|lower)\b(?! (?:corner|side|edge))( (?:a (?:little )?bit|a little|more|a lot|slightly))?", clean)
    if m and not re.search(r"\ball the way\b|\b(?:top|bottom|upper) (?:left|right)|\blower (?:left|right)", clean) and (m[1] or m[4] or not m[2]):
        much = (m[1] or m[4] or "").strip()
        step = .07 if "bit" in much or "little" in much or much == "slightly" else .3 if much in ("much", "way", "a lot") else .15
        dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "higher": (0, -1), "down": (0, 1), "lower": (0, 1)}[m[3]]
        return {**out, "by": (dx * step, dy * step)}
    at, _ = place_of(clean)
    if at is None and re.search(r"\bcent(?:er|re)\b", clean):
        at = (.5, .5)
    return {**out, "at": at} if at else out if out["screen"] else None


def honest(say, fallback):
    """The model's own sentence, unless it says it moved or removed something: marks and cards can't do that."""
    return fallback if re.search(r"\b(?:moved|brought|removed|deleted|erased|dragged)\b", say, re.I) else say


def about_last(line):
    """True if he wants the last card changed: "make it a line chart", "add Friday to the chart"."""
    t = words(line)
    return bool(AGAIN.search(t)) and bool(re.match(r"(?:make|change|turn|add|remove|put|redraw|draw|show|use|sort|fix|color|colour|no\b|with)", t))


# ---- checking what the model filled in
def unjson(v):
    if isinstance(v, str) and v.strip()[:1] in "[{":
        try:
            return json.loads(v)
        except ValueError:
            pass
    return v


def number(v):
    """57 from 57, "57 min" or "1,200". None if there is no number, or no useful one."""
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        m = re.search(r"-?\d[\d,]*(?:\.\d+)?", v)
        v = float(m[0].replace(",", "")) if m else None
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) and abs(v) < 1e15 else None


def short(v, most):
    s = " ".join(str(v if v is not None else "").split())
    return s if len(s) <= most else s[:most - 1].rstrip() + "…"


def tidy(kind, title="", items=None, shapes=None, unit=""):
    """A card that can be drawn, from what the model wrote. Raises ValueError with what is missing, so he can try again."""
    kind = {"bar": "bars", "chart": "bars", "graph": "line", "diagram": "flow", "steps": "flow", "flowchart": "flow", "drawing": "sketch"}.get(str(kind).lower(), str(kind).lower())
    if kind not in KINDS:
        raise ValueError("kind must be one of " + ", ".join(KINDS))
    out = {"kind": kind, "title": short(title, 60) or "Bebop", "unit": short(unit, 10)}
    if kind == "sketch":
        good = []
        for s in (unjson(shapes) or unjson(items) or [])[:60]:
            if not isinstance(s, dict) or s.get("shape") not in SHAPES:
                continue
            at = {k: number(s.get(k)) for k in ("x", "y", "w", "h")}
            if at["x"] is None or at["y"] is None:
                continue
            at = {k: max(-100.0, min(200.0, v if v is not None else 0 if s["shape"] == "line" else 20)) for k, v in at.items()}
            c = str(s.get("color", "")).lower()
            good.append({"shape": s["shape"], **at, "color": c if c in NAMED else "cyan", "text": short(s.get("text"), 30)})
        if not good:
            raise ValueError("a sketch needs shapes, each with shape, x, y, w, h and color")
        return {**out, "shapes": good}
    rows = []
    for i in (unjson(items) or [])[:MOST[kind]]:
        i = unjson(i)
        i = i if isinstance(i, dict) else {"label": i}
        to = unjson(i.get("to")) or []
        row = {"label": short(i.get("label") or i.get("name") or i.get("title"), 60), "text": short(i.get("text"), 120), "value": number(i.get("value")),
               "to": [short(t, 60) for t in (to if isinstance(to, list) else [to])][:4]}
        if row["label"] or row["text"]:
            rows.append({**row, "label": row["label"] or row["text"], "text": row["text"] if row["label"] else ""})
    if not rows:
        raise ValueError("items is empty. Give each item a label" + (" and a value" if kind in ("bars", "line", "pie") else ""))
    if kind in ("bars", "line", "pie"):
        if any(r["value"] is None for r in rows):
            raise ValueError("every item needs a value that is a number")
        if kind == "pie" and (min(r["value"] for r in rows) < 0 or not sum(r["value"] for r in rows)):
            raise ValueError("a pie needs values above 0. Use bars")
        if kind == "line" and len(rows) < 2:
            raise ValueError("a line needs at least 2 items")
    return {**out, "items": rows}


# ---- painting
def font(px, bold=False):
    f = QFont(FAMILY)
    f.setPixelSize(max(9, int(px)))
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def write(p, r, s, px=14, col=INK, flags=Qt.AlignLeft | Qt.AlignVCenter, bold=False, wrap=False):
    f = font(px, bold)
    p.setFont(f)
    p.setPen(QColor(col))
    p.drawText(QRectF(r), int(flags | (Qt.TextWordWrap if wrap else 0)), str(s) if wrap else QFontMetricsF(f).elidedText(str(s), Qt.ElideRight, QRectF(r).width()))


def width(s, px, bold=False):
    return QFontMetricsF(font(px, bold)).horizontalAdvance(s)


def height(s, px, w, bold=False):
    return QFontMetricsF(font(px, bold)).boundingRect(QRectF(0, 0, w, 4000), int(Qt.TextWordWrap | Qt.AlignLeft), s).height()


def with_alpha(c, a):
    c = QColor(c)
    c.setAlphaF(max(0, min(1, a)))
    return c


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def stroke(p, pts, t, col=PEN, w=4.0):
    """The first part of a line, as if a pen is drawing it: a soft glow with a bright line in it."""
    k = max(2, round(len(pts) * t))
    if t <= 0 or len(pts) < 2:
        return
    path = QPainterPath(pts[0])
    for q in pts[1:k]:
        path.lineTo(q)
    p.setBrush(Qt.NoBrush)
    for wide, a in ((w * 3.4, .16), (w * 1.9, .35), (w, 1)):
        p.setPen(QPen(with_alpha(col, a), wide, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)


def loop(r, seed):
    """A circle drawn by hand around a box: a bit uneven, and the ends cross."""
    rnd = random.Random(seed)
    a, b, tilt = r.width() / 2, r.height() / 2, rnd.uniform(-.05, .05)
    n = 1 / 1.25 if a > 1.6 * b else 1 / 1.1    # wide things get a rounder box than a real ellipse, so it doesn't cut through the text
    out = []
    for i in range(72):
        u = i / 71
        ang = -2.2 + u * (2 * math.pi + .45)
        grow = 1 + .05 * (u - .5) + .012 * math.sin(3 * ang + seed)
        x = math.copysign(abs(math.cos(ang)) ** n, math.cos(ang)) * a * grow
        y = math.copysign(abs(math.sin(ang)) ** n, math.sin(ang)) * b * grow
        out.append(QPointF(r.center().x() + x - y * tilt, r.center().y() + y + x * tilt))
    return out


def curve(a, b, bend):
    dx, dy = b.x() - a.x(), b.y() - a.y()
    mid = QPointF((a.x() + b.x()) / 2 - dy * bend, (a.y() + b.y()) / 2 + dx * bend)
    return [QPointF((1 - u) ** 2 * a.x() + 2 * u * (1 - u) * mid.x() + u * u * b.x(), (1 - u) ** 2 * a.y() + 2 * u * (1 - u) * mid.y() + u * u * b.y())
            for u in (i / 31 for i in range(32))]


def head(p, tip, before, col=PEN, size=17.0):
    ang = math.atan2(tip.y() - before.y(), tip.x() - before.x())
    side = lambda d: QPointF(tip.x() - size * math.cos(ang + d), tip.y() - size * math.sin(ang + d))
    p.setPen(QPen(QColor(col), 1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor(col))
    p.drawPolygon(QPolygonF([tip, side(.45), side(-.45)]))


class Marks(QWidget):
    """The marks on the real screen. As big as the monitor, but every click goes through it."""

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.marks, self.born, self.end = [], 0.0, 0.0
        self.clock = QTimer(self, interval=25, timeout=self.tick)
        self.wait = QTimer(self, singleShot=True, timeout=self.fade)

    def put(self, area, marks, stay=STAY):
        """area is the monitor in real pixels, and so are the boxes in marks: [{shape, box (left, top, right, bottom), label}]."""
        screens = QGuiApplication.screens()
        s = next((s for s in screens if (s.geometry().x(), s.geometry().y()) == tuple(area[:2])), None) or QGuiApplication.primaryScreen()
        g = s.geometry()
        k = g.width() / area[2] if area[2] else 1    # Windows' display scale, such as 1 / 1.25
        self.marks = []
        for n, m in enumerate(marks):
            l, t, r, b = ((v - o) * k for v, o in zip(m["box"], (area[0], area[1]) * 2))
            self.marks.append({"shape": m["shape"], "r": QRectF(l, t, max(6, r - l), max(6, b - t)), "label": m.get("label", ""), "seed": n + 3})
        self.born, self.end = time.monotonic(), 0.0
        self.setGeometry(g)
        self.show()
        self.raise_()
        pc.hide_from_pictures(self.winId())
        self.clock.start()
        self.wait.start(int(stay * 1000))
        self.update()

    def fade(self):
        if self.marks and not self.end:
            self.end = time.monotonic()
            self.clock.start()

    def tick(self):
        now = time.monotonic()
        if self.end and now - self.end > .35:
            self.marks = []
            self.clock.stop()
            return self.hide()
        if not self.end and now - self.born > 1 + .35 * len(self.marks):
            self.clock.stop()    # it's drawn, so nothing changes until it fades
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        now = time.monotonic()
        if self.end:
            p.setOpacity(max(0, 1 - (now - self.end) / .35))
        W, H, taken = self.width(), self.height(), []
        for n, m in enumerate(self.marks):
            t = ease((now - self.born - n * .35) / .65)
            if t > 0:
                self.one(p, m, t, W, H, taken, [o["r"] for o in self.marks])

    def one(self, p, m, t, W, H, taken, things):
        r, near = m["r"], m["r"]
        if m["shape"] == "circle":
            near = r.adjusted(-max(14, r.width() * .1), -12, max(14, r.width() * .1), 12)
            stroke(p, loop(near, m["seed"]), t)
        elif m["shape"] == "box":
            near = r.adjusted(-7, -6, 7, 6)
            p.setPen(QPen(with_alpha(PEN, t), 3)); p.setBrush(with_alpha(PEN, .16 * t))
            p.drawRoundedRect(near, 8, 8)
        elif m["shape"] == "underline":
            y = min(H - 4, r.bottom() + 5)
            stroke(p, [QPointF(r.left() - 4 + (r.width() + 8) * i / 30, y + 1.6 * math.sin(i / 3 + m["seed"])) for i in range(31)], t)
            near = r.adjusted(0, 0, 0, 10)
        else:    # an arrow comes from the side with the most room
            c = r.center()
            dx, dy = (1 if c.x() < W / 2 else -1), (1 if c.y() < H / 2 else -1)
            tip = QPointF(min(max(c.x() + dx * min(r.width() / 2, 60) * .5, 4), W - 4), (r.bottom() + 7) if dy > 0 else (r.top() - 7))
            start = QPointF(min(max(tip.x() + dx * 120, 10), W - 10), min(max(tip.y() + dy * 105, 10), H - 10))
            pts = curve(start, tip, .22 * dx * dy)
            stroke(p, pts[:-3], t, w=5)
            if t > .9:
                head(p, tip, pts[-6], size=24)
            near = QRectF(start.x() - 4, start.y() - 4, 8, 8)
        if m["label"] and t > .5:
            p.save()
            p.setOpacity(p.opacity() * min(1, (t - .5) * 2))
            w = min(width(m["label"], 17, True) + 26, 420)
            below = QRectF(near.center().x() - w / 2, near.bottom() + 8, w, 34)
            above = below.translated(0, -near.height() - 50)
            right = QRectF(near.right() + 10, near.center().y() - 17, w, 34)
            left = QRectF(near.left() - 10 - w, near.center().y() - 17, w, 34)
            inside = lambda q: QRectF(min(max(q.x(), 6), W - w - 6), min(max(q.y(), 6), H - 40), w, 34)
            spots = [inside(q) for q in ((below, above, right, left) if near.center().y() > r.center().y() else (above, below, right, left))]
            free = lambda q: not any(q.intersects(o) for o in taken) and not any(q.intersects(o) for o in things)
            q = next((q for q in spots if free(q)), spots[0])
            taken.append(q)
            p.setPen(QPen(PEN, 1.4)); p.setBrush(QColor(6, 24, 42, 240))
            p.drawRoundedRect(q, 9, 9)
            write(p, q.adjusted(8, 0, -8, 0), m["label"], 17, INK, Qt.AlignCenter, True)
            p.restore()


def outline_of(s, r):
    """The line of a shape in this box, as points from the first to the last."""
    c, a, b = r.center(), r.width() / 2, r.height() / 2
    at = lambda x, y: QPointF(c.x() + x * a, c.y() + y * b)
    ring = lambda n, turn=-math.pi / 2, k=lambda i: 1: [at(k(i) * math.cos(turn + 2 * math.pi * i / n), k(i) * math.sin(turn + 2 * math.pi * i / n)) for i in range(n + 1)]
    if s in ("circle", "oval"):
        return ring(72)
    if s == "star":
        return ring(10, k=lambda i: 1 if i % 2 == 0 else .4)
    if s in ("pentagon", "hexagon"):
        return ring(5 if s == "pentagon" else 6)
    if s == "heart":
        u = [2 * math.pi * i / 72 for i in range(73)]
        return [at(math.sin(v) ** 3, -(13 * math.cos(v) - 5 * math.cos(2 * v) - 2 * math.cos(3 * v) - math.cos(4 * v) + 2.5) / 14.6) for v in u]
    return {"triangle": [at(0, -1), at(1, 1), at(-1, 1), at(0, -1)], "diamond": [at(0, -1), at(1, 0), at(0, 1), at(-1, 0), at(0, -1)],
            "line": [at(-1, 0), at(1, 0)], "arrow": [at(-1, 0), at(.8, 0)], "cross": [at(-1, -1), at(1, 1)]}.get(s) or [at(-1, -1), at(1, -1), at(1, 1), at(-1, 1), at(-1, -1)]


class Figure(QWidget):
    """One plain shape on the screen, such as a square. It stays until the user wants it gone, and clicks go through it."""
    PAD = 14

    def __init__(self, ask, screen, at):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.shape, self.color, self.fill = ask["shape"], ask["color"] or "cyan", ask["fill"]
        self.size_, self.born = max(40.0, screen.height() * ask["size"]), time.monotonic()
        self.clock = QTimer(self, interval=25, timeout=self.tick)
        self.slide = QPropertyAnimation(self, b"pos", self)
        self.slide.setDuration(280)
        self.to = QPoint()    # where it is, or where it is sliding to
        self.fit(screen, at)

    def spread(self):
        """Its width and height."""
        w, h = {"rectangle": (1.6, 1), "oval": (1.6, 1), "line": (1.6, .02), "arrow": (1.5, .5), "triangle": (1.1, 1)}.get(self.shape, (1, 1))
        return w * self.size_, max(8, h * self.size_)

    def fit(self, screen, at):
        """Puts its middle at this spot, but keeps all of it on the screen."""
        w, h = self.spread()
        W, H = min(round(w) + 2 * self.PAD, screen.width()), min(round(h) + 2 * self.PAD, screen.height())
        self.resize(W, H)
        self.go(QPoint(round(at.x() - W / 2), round(at.y() - H / 2)), screen, False)

    def go(self, spot, screen, slowly=True):
        self.to = QPoint(max(screen.left(), min(spot.x(), screen.right() + 1 - self.width())), max(screen.top(), min(spot.y(), screen.bottom() + 1 - self.height())))
        self.slide.stop()
        if slowly and self.isVisible():
            self.slide.setStartValue(self.pos())
            self.slide.setEndValue(self.to)
            self.slide.start()
        else:
            self.move(self.to)

    def middle(self):
        return QPointF(self.to.x() + self.width() / 2, self.to.y() + self.height() / 2)

    def start(self):
        self.show()
        self.raise_()
        pc.hide_from_pictures(self.winId())
        self.clock.start()

    def tick(self):
        if time.monotonic() - self.born > 1:
            self.clock.stop()
        self.update()

    def outline(self):
        """Its line as points, from the first to the last."""
        return outline_of(self.shape, QRectF(self.rect()).adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t, c, pts = ease((time.monotonic() - self.born) / .7), QColor(NAMED[self.color]), self.outline()
        if self.fill and self.shape not in ("line", "arrow", "cross"):
            p.setPen(Qt.NoPen); p.setBrush(with_alpha(c, .55 * t))
            p.drawPolygon(QPolygonF(pts))
        smooth = [a + (b - a) * (k / 10) for a, b in zip(pts, pts[1:]) for k in range(10)] + [pts[-1]]
        stroke(p, smooth, t, c, 5)
        if self.shape == "cross":
            r = QRectF(self.rect()).adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
            stroke(p, [r.topRight() + (r.bottomLeft() - r.topRight()) * (k / 20) for k in range(21)], t, c, 5)
        if self.shape == "arrow" and t > .9:
            head(p, QPointF(self.width() - self.PAD, self.height() / 2), pts[0], c, max(20, self.size_ * .2))


class Card(QWidget):
    """A small window beside the user's work with one drawing in it. Drag it anywhere, and the X closes it."""
    TOP = 46

    def __init__(self, spec, owner):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.spec, self.owner, self.grip, self.copied, self.still = spec, owner, None, 0.0, False
        self.born = time.monotonic()
        self.clock = QTimer(self, interval=25, timeout=self.tick)
        self.resize(*self.want())

    def want(self):
        s, kind = self.spec, self.spec["kind"]
        n = len(s.get("items", ()))
        if kind == "bars":
            return 520, self.TOP + 30 + n * 40
        if kind == "line":
            return 580, 370
        if kind == "pie":
            return 540, self.TOP + max(270, 30 + n * 32)
        if kind == "timeline":
            return 520, int(self.TOP + 24 + sum(self.event(i)[0] for i in s["items"]))
        if kind == "list":
            return 460, int(self.TOP + 24 + sum(self.entry(i) for i in s["items"]))
        if kind == "flow":
            spots, w, h = self.flow()
            return int(max(340, w)), int(self.TOP + h)
        return 480, self.TOP + 440

    # ---- behaviour
    def start(self):
        self.show()
        self.raise_()
        pc.hide_from_pictures(self.winId())
        self.clock.start()

    def tick(self):
        if time.monotonic() - self.born > 3 and time.monotonic() - self.copied > 1.6:
            self.clock.stop()
        self.update()

    def x_box(self): return QRectF(self.width() - 40, 9, 28, 28)
    def copy_box(self): return QRectF(self.width() - 108, 10, 62, 26)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self.x_box().contains(e.position()):
            return self.owner.drop(self)
        if self.copy_box().contains(e.position()):
            return self.copy()
        self.grip = e.globalPosition().toPoint() - self.pos()

    def copy(self):
        self.still = True    # without the buttons, and with everything drawn
        QGuiApplication.clipboard().setPixmap(self.grab())
        self.still, self.copied = False, time.monotonic()
        self.clock.start()

    def words(self):
        """What it says, as text. "" for a drawing."""
        rows = [": ".join(x for x in (i.get("label", ""), self.value(i["value"]) if isinstance(i.get("value"), (int, float)) else i.get("text", "")) if x) for i in self.spec.get("items", ())]
        return "\n".join([self.spec["title"], *rows]) if rows else ""

    def mouseMoveEvent(self, e):
        if self.grip is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self.grip)
        self.update(self.rect().adjusted(0, 0, 0, self.TOP - self.height()))

    def mouseReleaseEvent(self, e):
        self.grip = None

    # ---- drawing
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(PEN, 1.4)); p.setBrush(QColor(6, 24, 42, 246))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 12, 12)
        write(p, QRectF(20, 4, w - (40 if self.still else 136), self.TOP - 6), self.spec["title"], 18, PEN.lighter(130), bold=True)
        if not self.still:
            at = QPointF(self.mapFromGlobal(QCursor.pos()))
            write(p, self.copy_box(), "Copied" if time.monotonic() - self.copied < 1.5 else "Copy", 14, INK if self.copy_box().contains(at) else DIM, Qt.AlignCenter)
            p.setPen(QPen(INK if self.x_box().contains(at) else DIM, 2))
            c = self.x_box().center()
            for d in (-1, 1):
                p.drawLine(QPointF(c.x() - 5, c.y() - 5 * d), QPointF(c.x() + 5, c.y() + 5 * d))
        self.t = 99 if self.still else time.monotonic() - self.born
        getattr(self, "draw_" + self.spec["kind"])(p, QRectF(20, self.TOP, w - 40, h - self.TOP - 16))

    def value(self, v):
        s = f"{abs(v):,.0f}" if v == int(v) else f"{abs(v):,.2f}".rstrip("0").rstrip(".")
        u, minus = self.spec["unit"], "-" if v < 0 else ""
        if u and u in "$€₪£":
            return minus + u + s
        s = minus + s
        return s if not u else s + ("" if u in "%°" else " ") + u

    def draw_bars(self, p, r):
        items = self.spec["items"]
        name = min(170, max(width(i["label"], 15) for i in items) + 14)
        num = max(width(self.value(i["value"]), 15, True) for i in items) + 14
        low, high = min(0, *(i["value"] for i in items)), max(0, *(i["value"] for i in items))
        room = r.width() - name - num
        zero = r.left() + name + (-low / ((high - low) or 1)) * room
        for n, i in enumerate(items):
            y = r.top() + 6 + n * 40
            long = i["value"] / ((high - low) or 1) * room * ease((self.t - n * .07) / .6)
            write(p, QRectF(r.left(), y, name - 10, 28), i["label"], 15, INK)
            p.setPen(Qt.NoPen); p.setBrush(QColor(COLORS[n % len(COLORS)]))
            p.drawRoundedRect(QRectF(min(zero, zero + long), y + 4, max(2, abs(long)), 20), 4, 4)
            write(p, QRectF(max(zero, zero + long) + 8, y, num, 28), self.value(i["value"]), 15, INK, bold=True)

    def draw_line(self, p, r):
        items = self.spec["items"]
        vals = [i["value"] for i in items]
        low, high = min(vals), max(vals)
        low = 0 if 0 <= low < high * .6 else low
        high = high if high > low else low + 1
        step = 10 ** math.floor(math.log10((high - low) / 3))
        step *= next(k for k in (1, 2, 5, 10) if (high - low) / (step * k) <= 5)
        low, high = math.floor(low / step) * step, math.ceil(high / step) * step
        lines = [low + step * k for k in range(round((high - low) / step) + 1)]
        side = max(width(self.value(v), 13) for v in lines) + 12
        box = QRectF(r.left() + side, r.top() + 12, r.width() - side - 14, r.height() - 46)
        at = lambda n, v: QPointF(box.left() + box.width() * n / (len(items) - 1), box.bottom() - (v - low) / (high - low) * box.height())
        for v in lines:
            y = at(0, v).y()
            p.setPen(QPen(QColor(53, 214, 255, 45), 1)); p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
            write(p, QRectF(r.left(), y - 10, side - 10, 20), self.value(v), 13, DIM, Qt.AlignRight | Qt.AlignVCenter)
        every = max(1, math.ceil(len(items) * (max(width(i["label"][:14], 13) for i in items) + 14) / box.width()))
        for n, i in enumerate(items):
            if n % every == 0:
                x = min(max(at(n, low).x(), box.left()), r.right() - 30)
                write(p, QRectF(x - 60, box.bottom() + 8, 120, 20), i["label"][:14], 13, DIM, Qt.AlignCenter)
        pts = []
        for n in range(len(items) - 1):
            a, b = at(n, vals[n]), at(n + 1, vals[n + 1])
            pts += [a + (b - a) * (k / 12) for k in range(12)]
        pts.append(at(len(items) - 1, vals[-1]))
        t = ease(self.t / 1.1)
        stroke(p, pts, t, w=3)
        if len(items) <= 14:
            for n, v in enumerate(vals):
                if t >= n / (len(items) - 1) * .98:
                    p.setPen(QPen(QColor("#06182a"), 2)); p.setBrush(INK); p.drawEllipse(at(n, v), 5, 5)

    def draw_pie(self, p, r):
        items = self.spec["items"]
        total, size = sum(i["value"] for i in items), 230.0
        box, a = QRectF(r.left(), r.top() + 12, size, size), 90.0
        t = ease(self.t / .9)
        for n, i in enumerate(items):
            part = i["value"] / total
            p.setPen(QPen(QColor(6, 24, 42), 2)); p.setBrush(QColor(COLORS[n % len(COLORS)]))
            p.drawPie(box, round(a * 16), -round(part * 360 * 16 * t))
            a -= part * 360 * t
            y = r.top() + 16 + n * 32
            p.setPen(Qt.NoPen); p.drawRoundedRect(QRectF(box.right() + 26, y + 6, 13, 13), 3, 3)
            x = box.right() + 48
            write(p, QRectF(r.right() - 52, y, 52, 26), f"{part * 100:.0f}%", 15, INK, Qt.AlignRight | Qt.AlignVCenter, True)
            write(p, QRectF(x, y, r.right() - x - 58, 26), i["label"], 15, INK)

    @staticmethod
    def event(i):
        a = height(i["label"], 16, 440, True)
        return a + (height(i["text"], 15, 440) + 3 if i["text"] else 0) + 20, a

    def draw_timeline(self, p, r):
        y, x = r.top() + 6, r.left() + 9
        for n, i in enumerate(self.spec["items"]):
            h, a = self.event(i)
            t = ease((self.t - n * .16) / .4)
            if n < len(self.spec["items"]) - 1:
                stroke(p, [QPointF(x, y + 12), QPointF(x, y + 12 + h * t)], t, w=2)
            p.setPen(QPen(QColor(6, 24, 42), 3)); p.setBrush(QColor(COLORS[n % len(COLORS)])); p.drawEllipse(QPointF(x, y + 11), 9 * t, 9 * t)
            p.setOpacity(t)
            write(p, QRectF(x + 24, y, 440, a + 2), i["label"], 16, INK, Qt.AlignLeft | Qt.AlignTop, True, True)
            if i["text"]:
                write(p, QRectF(x + 24, y + a + 3, 440, h), i["text"], 15, QColor("#b7d3e2"), Qt.AlignLeft | Qt.AlignTop, False, True)
            p.setOpacity(1)
            y += h

    @staticmethod
    def entry(i):
        return height(i["label"], 16, 390) + (height(i["text"], 14, 390) + 2 if i["text"] else 0) + 14

    def draw_list(self, p, r):
        y = r.top() + 4
        for n, i in enumerate(self.spec["items"]):
            h, a = self.entry(i), height(i["label"], 16, 390)
            p.setOpacity(ease((self.t - n * .12) / .35))
            p.setPen(Qt.NoPen); p.setBrush(PEN); p.drawEllipse(QPointF(r.left() + 6, y + 11), 4, 4)
            write(p, QRectF(r.left() + 24, y, 390, a + 2), i["label"], 16, INK, Qt.AlignLeft | Qt.AlignTop, False, True)
            if i["text"]:
                write(p, QRectF(r.left() + 24, y + a + 2, 390, h), i["text"], 14, DIM, Qt.AlignLeft | Qt.AlignTop, False, True)
            y += h
        p.setOpacity(1)

    def flow(self):
        """Where each box of a diagram goes, and how big the card is. Boxes with no arrows given follow each other."""
        if hasattr(self, "spots"):
            return self.spots
        items = self.spec["items"]
        find = {i["label"].lower(): n for n, i in enumerate(items)}
        links = [(n, find[t.lower()]) for n, i in enumerate(items) for t in i["to"] if t.lower() in find and find[t.lower()] != n]
        aimed = {b for _, b in links}    # models leave out the plain arrows: a box goes to the next one, unless that one is a branch
        links = sorted(links + [(n, n + 1) for n in range(len(items) - 1) if not items[n]["to"] and n + 1 not in aimed])
        row = [0] * len(items)
        for _ in items:    # an arrow points to a lower row. One that goes back up stays as it is, so circles are fine.
            for a, b in links:
                if a < b:
                    row[b] = max(row[b], row[a] + 1)
        self.links = links
        size = []
        for i in items:
            w = min(210, max(110, width(i["label"], 15, True) + 30, min(210, width(i["text"], 13) + 30)))
            size.append((w, height(i["label"], 15, w - 22, True) + (height(i["text"], 13, w - 22) + 3 if i["text"] else 0) + 20))
        rows = [[n for n in range(len(items)) if row[n] == k] for k in sorted(set(row))]
        full = max(sum(size[n][0] for n in line) + 26 * (len(line) - 1) for line in rows)
        back = 46 if any(row[a] >= row[b] for a, b in links) else 0
        W, y, spots = max(340, full + 40 + 2 * back), 8.0, [None] * len(items)
        for line in rows:
            x, tall = (W - sum(size[n][0] for n in line) - 26 * (len(line) - 1)) / 2, max(size[n][1] for n in line)
            for n in line:
                spots[n] = QRectF(x, y + (tall - size[n][1]) / 2, *size[n])
                x += size[n][0] + 26
            y += tall + 42
        self.spots = spots, W, y - 42 + 24
        return self.spots

    def draw_flow(self, p, r):
        spots, W, _ = self.flow()
        off = QPointF(0, self.TOP)
        spots = [q.translated(off) for q in spots]
        for k, (a, b) in enumerate(self.links):
            A, B, t = spots[a], spots[b], ease((self.t - .3 - max(a, b) * .14) / .4)
            if t <= 0:
                continue
            if B.top() > A.bottom():
                start, tip = QPointF(A.center().x(), A.bottom()), QPointF(B.center().x(), B.top() - 2)
                pts = [QPointF(start.x() + (tip.x() - start.x()) * (3 * u * u - 2 * u ** 3), start.y() + (tip.y() - start.y()) * u) for u in (i / 20 for i in range(21))]
            else:    # back up, or beside it: around the right side
                start, tip = QPointF(A.right(), A.center().y()), QPointF(B.right() + 2, B.center().y())
                out = max(q.right() for q in spots) + 26
                pts = [start, QPointF(out, start.y()), QPointF(out, tip.y()), tip]
            stroke(p, pts, t, QColor("#5fa8c4"), 2)
            if t > .9:
                head(p, tip, pts[-2], QColor("#5fa8c4"), 11)
        for n, (i, q) in enumerate(zip(self.spec["items"], spots)):
            p.setOpacity(ease((self.t - n * .14) / .35))
            c = QColor(COLORS[n % len(COLORS)])
            p.setPen(QPen(c, 1.6)); p.setBrush(QColor(int(6 + c.red() * .12), int(24 + c.green() * .12), int(42 + c.blue() * .12)))
            p.drawRoundedRect(q, 8, 8)
            a = height(i["label"], 15, q.width() - 22, True)
            write(p, QRectF(q.left() + 11, q.top() + 10, q.width() - 22, a + 2), i["label"], 15, INK, Qt.AlignHCenter | Qt.AlignTop, True, True)
            if i["text"]:
                write(p, QRectF(q.left() + 11, q.top() + 13 + a, q.width() - 22, q.height()), i["text"], 13, QColor("#b7d3e2"), Qt.AlignHCenter | Qt.AlignTop, False, True)
        p.setOpacity(1)

    def draw_sketch(self, p, r):
        shapes = self.spec["shapes"]
        edge = lambda k, side: [s[k] + side * (abs(s["w"] if k == "x" else s["h"]) / 2 if s["shape"] != "line" else 0) for s in shapes] \
            + [s[k] + s["w" if k == "x" else "h"] for s in shapes if s["shape"] == "line"]
        left, right, top, low = min(edge("x", -1)), max(edge("x", 1)), min(edge("y", -1)), max(edge("y", 1))
        k = min(r.width() / max(1, right - left), (r.height() - 8) / max(1, low - top), 9)    # the whole drawing fits, wherever the model put it
        X = lambda x: r.center().x() + (x - (left + right) / 2) * k
        Y = lambda y: r.center().y() + (y - (top + low) / 2) * k
        gap = min(.18, 2 / len(shapes))
        for n, s in enumerate(shapes):
            t = ease((self.t - n * gap) / .45)
            if t <= 0:
                continue
            c = QColor(NAMED[s["color"]])
            line = QColor("#86a9bf") if s["color"] == "black" else c
            x, y, w, h = X(s["x"]), Y(s["y"]), abs(s["w"]) * k, abs(s["h"]) * k
            if s["shape"] == "line":
                a, b = QPointF(x, y), QPointF(X(s["x"] + s["w"]), Y(s["y"] + s["h"]))
                stroke(p, [a + (b - a) * (i / 16) for i in range(17)], t, line, 3.5)
                continue
            if s["shape"] == "text":
                p.setOpacity(t)
                write(p, QRectF(x - 200, y - 14, 400, 28), s["text"], 17, line, Qt.AlignCenter, True)
                p.setOpacity(1)
                continue
            path = QPainterPath()
            if s["shape"] == "circle":
                path.addEllipse(QPointF(x, y), w / 2, h / 2)
            elif s["shape"] == "box":
                path.addRoundedRect(QRectF(x - w / 2, y - h / 2, w, h), 3, 3)
            else:
                path.addPolygon(QPolygonF([QPointF(x, y - h / 2), QPointF(x + w / 2, y + h / 2), QPointF(x - w / 2, y + h / 2), QPointF(x, y - h / 2)]))
            # Filled with a solid colour, so what's in front covers what's behind it.
            p.fillPath(path, with_alpha(QColor(int(6 + c.red() * .5), int(24 + c.green() * .5), int(42 + c.blue() * .5)) if s["color"] != "black" else c, t))
            stroke(p, [path.pointAtPercent(i / 60) for i in range(61)], t, line, 2.5)


class Ink:
    """Everything Bebop has drawn. Only used from the window's own thread."""
    MOST = 4

    def __init__(self):
        self.marks, self.cards, self.figures = Marks(), [], []
        self.waits = None    # the card that says that he's drawing
        self.recent, self.touched = None, 0.0    # what "it" means, and until something else was asked

    def last(self):
        return self.cards[-1].spec if self.cards else None

    # ---- shapes on the screen, and changing what is there
    def touch(self, thing):
        self.recent, self.touched = thing, time.monotonic()

    def let_go(self):
        """The user asked for something else, so "it" isn't the drawing any more."""
        self.touched = 0.0

    def meant(self, ask):
        """The drawing he talks about, or None if there is none or "it" is something else."""
        things = self.figures + self.cards
        if ask["it"]:
            return self.recent if self.recent in things and self.touched and time.monotonic() - self.touched < 300 else None
        if ask["shape"]:
            same = [f for f in self.figures if f.shape == ask["shape"] or {f.shape, ask["shape"]} == {"square", "rectangle"}]
            named = [c for c in self.cards if ask["shape"] in c.spec["title"].lower()]    # "A square", drawn by the model as a sketch
            return self.recent if self.recent in same + named else (same or named or [None])[-1]
        if ask["card"]:
            return self.recent if self.recent in self.cards else (self.cards or [None])[-1]
        return self.recent if self.recent in things else (things or [None])[-1]

    @staticmethod
    def screen_at(origin=None, thing=None):
        """A monitor's rectangle: the one that starts at origin, the one with this drawing, or the one with the mouse."""
        screens = QGuiApplication.screens()
        s = next((s for s in screens if origin and (s.geometry().x(), s.geometry().y()) == tuple(origin)), None)
        if not s and thing:
            s = QGuiApplication.screenAt((thing.to if isinstance(thing, Figure) else thing.pos()) + QPoint(thing.width() // 2, thing.height() // 2))
        return (s or QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()).availableGeometry()

    def origin(self, ask):
        """Where the monitor of this drawing starts, for "the other screen"."""
        g = QGuiApplication.screenAt(self.screen_at(None, self.meant(ask)).center())
        return (g.geometry().x(), g.geometry().y()) if g else None

    def figure(self, ask, origin=None):
        """Draws one shape. Without a place it goes to the middle, or beside the others if that is taken."""
        g = self.screen_at(origin)
        x, y = ask["at"] or (None, None)
        at = QPointF(g.left() + g.width() * (.5 if x is None else x), g.top() + g.height() * (.5 if y is None else y))
        while len(self.figures) >= 12:
            self.drop(self.figures[0])
        f = Figure(ask, g, at)
        if not ask["at"]:
            taken = [QRect(o.to, o.size()) for o in self.figures]
            step = f.width() + 10
            for n in (0, 1, -1, 2, -2, 3, -3):
                q = QRect(f.to + QPoint(n * step, 0), f.size())
                if g.contains(q) and not any(q.intersects(o) for o in taken):
                    f.go(q.topLeft(), g, False)
                    break
        self.figures.append(f)
        f.start()
        self.touch(f)
        paint = f"{ask['color']} " if ask["color"] else ""
        return f"{'an' if (paint or f.shape)[0] in 'aeiou' else 'a'} {paint}{f.shape}"

    def alter(self, ask, origin=None):
        """Moves, resizes, recolors, reshapes or removes a drawing. What it returns is what really happened."""
        o = self.meant(ask)
        if not o:
            return "I don't see that drawing any more."
        name = o.shape if isinstance(o, Figure) else "card"
        if ask.get("remove"):
            self.drop(o)
            return f"The {name} is gone."
        old = self.screen_at(None, o)
        g = self.screen_at(origin) if origin else old
        spot, w, h = o.to if isinstance(o, Figure) else o.pos(), o.width(), o.height()
        if "at" in ask or "by" in ask or origin:
            goal = QPoint(spot)
            if "by" in ask:
                goal += QPoint(round(ask["by"][0] * g.width()), round(ask["by"][1] * g.height()))
            else:
                x, y = ask.get("at") or (None, None)
                far = lambda now, a, b, size: (now - a) / max(1, b - size)    # keeps the same place on another screen
                x = far(spot.x(), old.left(), old.width(), w) if x is None else x
                y = far(spot.y(), old.top(), old.height(), h) if y is None else y
                goal = QPoint(round(g.left() + x * (g.width() - w)), round(g.top() + y * (g.height() - h)))
            goal = QPoint(max(g.left(), min(goal.x(), g.right() + 1 - w)), max(g.top(), min(goal.y(), g.bottom() + 1 - h)))
            self.touch(o)
            if (goal - spot).manhattanLength() < 4:
                return f"The {name} is already there."
            o.go(goal, g) if isinstance(o, Figure) else o.move(goal)
            if "by" in ask:
                return f"I moved the {name}."
            x, y = ask.get("at") or (None, None)
            where = {(.5, .5): "in the middle", (0, None): "on the left", (1, None): "on the right", (None, 0): "at the top", (None, 1): "at the bottom", (0, .5): "on the left", (1, .5): "on the right",
                     (.5, 0): "at the top", (.5, 1): "at the bottom", (0, 0): "in the top left corner", (1, 0): "in the top right corner", (0, 1): "in the bottom left corner", (1, 1): "in the bottom right corner"}.get((x, y), "")
            return f"The {name} is {where or 'on that screen'} now."
        if not isinstance(o, Figure):
            return "I can move a card or take it away, but I can't change its size or color yet."
        at, said = o.middle(), ""
        if ask.get("scale"):
            before = o.size_
            o.size_ = max(40.0, min(o.size_ * ask["scale"], g.height() * .9, g.width() * .9 / 1.6))
            if abs(o.size_ - before) < 2:
                return f"The {name} can't get any {'bigger' if ask['scale'] > 1 else 'smaller'}."
            said = f"The {name} is {'bigger' if ask['scale'] > 1 else 'smaller'} now."
        if ask.get("become"):
            o.shape = ask["become"]
            said = f"It's {'an' if o.shape[0] in 'aeiou' else 'a'} {o.shape} now."
        if ask.get("color"):
            o.color = ask["color"]
            said = said or f"The {name} is {o.color} now."
        if ask.get("fill"):
            o.fill = True
            said = said or f"I filled the {name}."
        o.fit(g, at)
        o.update()
        self.touch(o)
        return said or "I didn't get what to change."

    def named(self, name):
        """The shape on the screen that he calls this, for "circle the square"."""
        kind = FIGURES.get(re.sub(r"^(?:the|that|your) ", "", name))
        return next((f for f in reversed(self.figures) if f.shape == kind), None)

    def ring(self, mark, f):
        """Marks one of his own shapes: it isn't in his pictures of the screen, so he can't find it by looking."""
        s = (QGuiApplication.screenAt(f.middle().toPoint()) or QGuiApplication.primaryScreen()).geometry()
        self.marks.put((s.x(), s.y(), s.width(), s.height()), [{"shape": mark, "box": (f.to.x(), f.to.y(), f.to.x() + f.width(), f.to.y() + f.height()), "label": ""}])
        return f"There, around the {f.shape} I drew." if mark == "circle" else f"There, the {f.shape} I drew."

    def wait_card(self):
        """Something to see at once, while the model still works out the card."""
        if not self.waits:
            self.waits = Card({"kind": "list", "title": "Your card", "items": [{"label": "Drawing it, one moment …", "text": ""}]}, self)
            self.waits.move(self.place(self.waits))
            self.waits.start()

    def done_waiting(self):
        c, self.waits = self.waits, None
        if c:
            self.drop(c)

    def card(self, spec, replace=False):
        self.done_waiting()
        old = self.cards[-1] if replace and self.cards else next((c for c in self.cards if c.spec["title"].lower() == spec["title"].lower()), None)
        spot = old.pos() if old else None
        if old:
            self.drop(old)
        while len(self.cards) >= self.MOST:
            self.drop(self.cards[0])
        c = Card(spec, self)
        c.move(self.within(c, spot) if spot else self.place(c))
        self.cards.append(c)
        c.start()
        self.touch(c)

    @staticmethod
    def area(at=None):
        return (QGuiApplication.screenAt(at or QCursor.pos()) or QGuiApplication.primaryScreen()).availableGeometry()

    def within(self, c, spot):
        a = self.area(spot)
        return QRect(max(a.left(), min(spot.x(), a.right() - c.width())), max(a.top(), min(spot.y(), a.bottom() - c.height())), 1, 1).topLeft()

    def place(self, c):
        """The first free place, from the top right corner down and then to the left."""
        a = self.area()
        for x in range(a.right() - c.width() - 24, a.left(), -60):
            for y in range(a.top() + 90, max(a.top() + 91, a.bottom() - c.height() - 10), 40):
                q = QRect(x, y, c.width(), c.height())
                if not any(q.intersects(o.geometry().adjusted(-12, -12, 12, 12)) for o in self.cards):
                    return q.topLeft()
        return QRect(a.right() - c.width() - 24 - 34 * len(self.cards), a.top() + 90 + 34 * len(self.cards), 1, 1).topLeft()

    def drop(self, c):
        for them in (self.cards, self.figures):
            if c in them:
                them.remove(c)
        if c is self.recent:
            self.recent = None
        c.clock.stop()
        c.close()
        c.deleteLater()

    def clear(self):
        """Takes everything away. True if there was something."""
        had = bool(self.cards) or bool(self.figures) or bool(self.marks.marks)
        for c in self.cards + self.figures:
            self.drop(c)
        self.marks.fade()
        return had

    def close(self):
        self.clear()
        self.marks.close()
