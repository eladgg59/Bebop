"""Finds the video the user means among the ones on the open YouTube page.

He says the name out loud, so it often arrives misspelled ("Azman Gold" is Asmongold). That's why names are also
compared by how they sound."""
import difflib
import re

WATCH = re.compile(r"(?:/watch\?(?:[^#]*&)?v=|/shorts/|youtu\.be/)([\w-]{11})")
UNIT = r"(?:hours?|minutes?|seconds?|שעות|שעה|שעתיים|דקות|דקה|דקותיים|שניות|שנייה|שניה|אחת)"    # The user's YouTube is in Hebrew
LENGTH = re.compile(rf"(?:[\d:.,\s]|{UNIT}|שתי|שני|ו-?|now playing|live|shorts?|new|שידור חי|חדש)*", re.I)
ENDING = re.compile(rf"(?:[\s,]+(?:ו-?)?(?:(?:\d+|שתי|שני)\s+)?{UNIT})+[\s.]*$", re.I)    # what a thumbnail is called
SKIP = {"the", "a", "an", "of", "about", "from", "by", "with", "called", "named", "video", "videos", "one", "that", "this", "on", "in", "and", "to", "his", "her"}
GOOD, CLOSE = .72, .06    # good enough to be the one, and too close to call between two


def words(s):
    return re.findall(r"[^\W_]+", str(s).casefold())


def sound(s):
    """A rough spelling of how a name sounds: azmungul -> asmngl, asmongold -> asmnglt."""
    s = "".join(words(s))
    for a, b in (("ph", "f"), ("ck", "k"), ("sch", "s"), ("sh", "s"), ("th", "t"), ("gh", "g"), ("x", "ks"), ("z", "s"), ("c", "k"), ("q", "k"),
                 ("d", "t"), ("b", "p"), ("v", "f"), ("w", ""), ("h", ""), ("y", "i"), ("j", "g")):
        s = s.replace(a, b)
    s = s[:1] + re.sub(r"[aeiou]", "", s[1:])
    return re.sub(r"(.)\1+", r"\1", re.sub(r"^[eiou]", "a", s))


def ratio(a, b):
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def alike(a, b):
    """0 to 1: are these the same name, by letters and by sound?"""
    a, b = "".join(words(a)), "".join(words(b))
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    sa, sb = sound(a), sound(b)
    if min(len(sa), len(sb)) < 3:    # too short to go by sound
        return ratio(a, b) * .8
    return (ratio(a, b) + ratio(sa, sb)) / 2


def score(want, text):
    """How well what he said fits this title or channel."""
    asked, have = [w for w in words(want) if w not in SKIP] or words(want), words(text)
    if not asked or not have:
        return 0.0
    whole = max((alike("".join(asked), "".join(have[i:i + n])) for n in range(1, len(asked) + 2) for i in range(max(1, len(have) - n + 1))), default=0)
    single = [(max(alike(w, h) for h in have), len(w)) for w in asked]
    each = sum((s if s >= .7 else 0) * n for s, n in single) / sum(n for _, n in single)
    return max(whole, each)


def videos(things):
    """[{id, title, near, shown, things}] from everything that was read from the page. A thing has name, url, box, shown."""
    found = {}
    if things and not any(t["url"] for t in things):    # this browser doesn't tell where links go: any long link could be a video
        long = [t for t in things if t["link"] and len(t["name"]) >= 12]
        under = lambda t: any(o is not t and 0 < t["box"][1] - o["box"][1] <= 100 and t["box"][0] < o["box"][2] and o["box"][0] < t["box"][2] for o in long)
        things = [{**t, "url": f"/watch?v={n:011d}"} if t in long and not under(t) else t for n, t in enumerate(things)]    # under a title is the channel
    for t in things:
        m = WATCH.search(t["url"] or "")
        if m:
            v = found.setdefault(m[1], {"id": m[1], "title": "", "links": [], "near": [], "shown": False})
            v["links"].append(t)
    for v in found.values():
        names = [t for t in v["links"] if t["name"] and not LENGTH.fullmatch(t["name"])]
        v["main"] = max(names or v["links"], key=lambda t: len(t["name"]))
        v["title"], v["shown"] = ENDING.sub("", v["main"]["name"]) or v["main"]["name"], v["main"]["shown"]
    out = [v for v in found.values() if v["title"]]
    for t in things:    # the channel is written under the title
        if WATCH.search(t["url"] or "") or not t["name"] or len(t["name"]) > 80:
            continue
        x1, y1, x2, y2 = t["box"]
        best = None
        for v in out:
            a1, b1, a2, b2 = v["main"]["box"]
            down = y1 - b1
            if x2 > x1 and 0 <= down <= 190 and x1 < max(a2, a1 + 250) and x2 > a1 - 60 and (best is None or down < best[0]):
                best = down, v
        if best and t["name"] not in best[1]["near"]:
            best[1]["near"].append(t["name"])
    return out


def pick(want, found):
    """(the videos that fit best, their score). The ones he can see come first; more than one means: ask."""
    scored = [(max([score(want, v["title"])] + [score(want, n) for n in v["near"][:8]]), v) for v in found]
    good = [(s, v) for s, v in scored if s >= GOOD]
    if not good:
        return [], max((s for s, _ in scored), default=0.0)
    seen = [(s, v) for s, v in good if v["shown"]] or good
    top = max(s for s, _ in seen)
    return sorted((v for s, v in seen if s >= top - CLOSE), key=lambda v: (v["main"]["box"][1], v["main"]["box"][0])), top


def page_title(window_title):
    """The title of the video in a YouTube tab: "(3) Cats - YouTube - Google Chrome" is Cats."""
    return re.sub(r"^\(\d+\+?\)\s*|\s+[-–—]\s+YouTube\b.*$", "", window_title).strip()


def is_open(window_title, video):
    """Does the tab's title say that this video is open now?"""
    a = "".join(words(page_title(window_title)))
    b = "".join(words(video["title"]))
    return len(a) >= 2 and a != "youtube" and (a == b or (len(a) >= 5 and a in b) or ratio(a, b) >= .85)
