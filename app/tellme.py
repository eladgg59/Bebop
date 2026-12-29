""""Tell me about X": a card with pictures and facts from Wikipedia, while Bebop reads the main ones out loud.

No model is needed for it: the words are Wikipedia's own, so nothing is made up. It takes four or five small requests and at most four
small pictures, only when the user asks, and the card is a still picture that is drawn again only when the pointer moves.
Only the name of the topic goes to Wikipedia. If nothing fits, webfind.py looks further."""
import yours
import collections
import difflib
import html.parser
import json
import re
import threading
import time
import urllib.parse
import urllib.request

import actions

SITE = "https://en.wikipedia.org"
AGENT = {"User-Agent": "Desktop assistant/1.0 (personal use)"}
ASKS = re.compile(r"(?:tell me|teach me|explain(?: to me| me)?|talk to me|show me|give me|get me|i want|find me)(?: (?:some|more|a bit|a little|a bit more|everything|something|all))?(?: (?:info(?:rmation)?|facts?|details|stuff|things))?(?: you know)? (?:about|on|regarding) (.+)"
                  r"|(?:what|how much) (?:do (?:you|u) know|(?:can|could) (?:you|u) (?:tell me|say)) about (.+)|(?:info(?:rmation)?|facts?)(?: card)? (?:about|on) (.+)|explain (.+?) (?:visually|with (?:some )?pictures|in pictures|on a card)|(?:who is|who's|who was|who are|who were) (.+)|(?:explain(?: to me| me)?|(?:expand|elaborate) on) (.+)")
WHAT = re.compile(r"what(?:'s| is| are) (?:a |an )?(.+)")    # "what is RDMA", only for a plain name: see NO_WHAT
NO_WHAT = re.compile(r"\d\s*[-+*/x%]|^(?:the|up|new|next|good|better|best|wrong|left|open|on|off|out|in|at|for|to|more|worse|funny|cool|happening|going|playing|running|using|taking|eating|making|worth|like)\b|\.\w|\b(?:connected|linked|inside|used|related|about|document|pdf|report|of|or|than|between|for|on|in|at|time|date|day|score|volume|battery|temperature|temp|fps|ping|usage|cpu usage|name|plan|point|matter|problem|deal|difference|called|mean|means|doing|holding|wearing|saying|looking|open|to do|todo|free|tomorrow|today|now)\b")
NO_CARD = re.compile(r"\b(?:diagram|chart|graph|drawing|sketch|timeline|simply|simple|short|briefly|like i'?m|error|rules?|code|difference)\b|^(?:more|again|better|further|please|in detail|yourself|everything|all of it)\b")    # a drawing, or something the model does better
FEW = 20    # so few pages with these words in them mean that Wikipedia doesn't know it at all


class Unknown(Exception):
    """Wikipedia has no page for it, and hardly any that mentions it: likely the name of somebody who isn't famous. The model would only guess then."""

SURE = re.compile(r"\b(?:info(?:rmation)?|facts?|about|regarding|visually|pictures?|card)\b")
# talk about himself, his friends or his PC is no topic for an encyclopedia
OWN = re.compile(yours.fill(r"\b(?:me|my|mine|i|i'm|we|us|our|you|your|yours|yourself|he|him|his|she|her|they|them|their|it|its|this|that|these|those|here|there|today|tonight|yesterday|tomorrow|last (?:night|call|time)|calls?|friends?|bebop|$owner"
                 r"|weather|news|screen|timers?|reminders?|tabs?|windows? (?:open|on)|files?|folders?|pc|computer|yours?|what|why|how|if|when|who|whether|playing|jokes?|story|stories|something|anything|everything|nothing|someone|everyone|calling|online|winning|chat|server|channel|messages?|mails?|emails?)\b"))
SKIP = re.compile(r"^(?:website|signature|url|image|logo|works|awards|coordinates|full list|military service|other names?|native name|pronunciation|links?|code ?names?)$", re.I)
PLAIN_FILE = re.compile(r"icon|logo|signature|flag[_ ]of|commons|wikidata|symbol|question|edit|ambox|disambig|padlock|\bmap\b|locator|audio|sound", re.I)
SMALL = 330    # the width of a picture, one of the sizes Wikipedia has ready
MOST_PICTURES, MOST_FACTS, MOST_PARTS = 4, 6, 5


def wants(line):
    """The topic if he asks to be told about something in the world, otherwise ""."""
    t = re.sub(r"\b(?:our|are|r|the r) ?dma\b", "rdma", actions.plain(line))    # what Whisper makes of RDMA
    if re.match(r"(?:show|give|get|find) me on |i want on |(?:put|show|make) .*\bcard$", t):    # "show me on the card" isn't about cars
        return ""
    m = WHAT.fullmatch(t.strip(" ?!."))
    if m:
        about = m[1].strip()
        return "" if len(about.split()) > 4 or NO_WHAT.search(about) or OWN.search(about) or NO_CARD.search(about) or actions.not_english(about) or not re.search(r"[a-z]{2}", about) else about
    m = ASKS.fullmatch(t)
    if not m:
        return ""
    topic = next(g for g in m.groups() if g).strip(" ?.!,")
    topic = re.sub(r"^(?:the topic(?: of)?|the (?:thing|stuff) called) | (?:please|again|for me|real quick|quickly|with pictures|visually|on a card|on (?:the|my) screen)$", "", topic).strip()
    if not topic or len(topic.split()) > 8 or re.match(r"(?:on|in|at|with|from|for|to|about)\b", topic) or OWN.search(topic) or NO_CARD.search(topic) or actions.not_english(topic):
        return ""
    topic = re.sub(r"^(?:the|a|an) (?=\w)", "", topic)
    if m[5] and len(topic.split()) < 2:    # "who is" and one name is more likely a friend. "Tell me about Batman" works
        return ""
    return topic


def get(url, most=3_000_000, timeout=7):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=timeout) as r:
        return r.read(most)


def ask(**what):
    return json.loads(get(f"{SITE}/w/api.php?" + urllib.parse.urlencode({"format": "json", "formatversion": 2, "redirects": 1, **what})))


class Box(html.parser.HTMLParser):
    """Reads the short description and the rows of the table at the right side of an article."""
    QUIET = ("style", "script", "sup")

    def __init__(self):
        super().__init__()
        self.rows, self.short, self.table, self.quiet, self.cell, self.row, self.describes, self.hidden = [], "", 0, 0, None, {}, False, 0

    def handle_starttag(self, tag, attrs):
        css = dict(attrs).get("class") or ""
        if tag == "table" and (self.table or "infobox" in css):
            self.table += 1
        elif tag == "div" and "shortdescription" in css:
            self.describes = True
        elif tag in self.QUIET:
            self.quiet += 1
        elif self.hidden or tag == "span" and ("display:none" in (dict(attrs).get("style") or "").replace(" ", "") or "noprint" in css):
            self.hidden += tag == "span"    # such as a date written a second time
        elif self.table == 1:
            if tag == "tr":
                self.row = {}
            elif tag in ("th", "td"):
                self.cell = tag
                self.row.setdefault(tag, "")
            elif tag in ("br", "li", "div", "p") and self.cell:
                self.row[self.cell] += "\n"

    def handle_endtag(self, tag):
        if tag in self.QUIET:
            self.quiet = max(0, self.quiet - 1)
        elif tag == "span" and self.hidden:
            self.hidden -= 1
        elif tag == "div":
            self.describes = False
        elif tag == "table" and self.table:
            self.table -= 1
        elif self.table == 1 and tag in ("th", "td"):
            self.cell = None
        elif self.table == 1 and tag == "tr" and self.row.get("th") and self.row.get("td"):
            self.rows.append((self.row["th"], self.row["td"]))
            self.row = {}

    def handle_data(self, data):
        if self.describes:
            self.short += data
        elif self.table and self.cell and not self.quiet and not self.hidden:
            self.row[self.cell] += data


def facts(page):
    """(short description, [(name, value)]) from the first part of an article."""
    box = Box()
    box.feed(page)
    out = []
    for name, value in box.rows:
        name = " ".join(name.split()).strip(" :•")
        lines = [" ".join(x.split()).strip(" ,•") for x in value.replace("\xa0", " ").split("\n")]
        value = ", ".join(x for x in lines if x)
        value = re.sub(r"\[[^\]]{1,12}\]", "", value).replace(" ,", ",").strip()
        if name and value and len(name) <= 28 and not SKIP.match(name) and re.search(r"\w", value):
            out.append((name, value if len(value) <= 90 else value[:88].rsplit(" ", 1)[0].rstrip(" ,") + "…"))
    return " ".join(box.short.split()), out[:MOST_FACTS]


ABBREVIATED = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|No|vs|etc|approx|ca|Inc|Ltd|Co|Corp|Prof|Gen|Lt|Col|Mt|Ft|U\.S|U\.K|e\.g|i\.e|a\.k\.a)|\b[A-Z])\.$")


def sentences(words):
    out = []
    for one in re.split(r"(?<=[.!?])[\"”')]*\s+(?=[\"“'(]?[A-Z0-9])", " ".join(words.split())):
        if out and ABBREVIATED.search(out[-1]):
            out[-1] += " " + one
        else:
            out.append(one)
    return [s for s in out if s]


def clean(words):
    """Without the brackets with sounds, dates and other names, which nobody wants to hear."""
    before = None
    while before != words:
        before, words = words, re.sub(r"\s*\((?=[^()]*(?:[ⓘ/;]|\d{3}|listen|pronounced|born|abbreviated|lit\.|also ))[^()]*\)", "", words)
    return re.sub(r"\s+([,.;:])", r"\1", re.sub(r"\(\s*[,;]?\s*\)", "", " ".join(words.split())))


def story(extract, most=MOST_PARTS):
    """The start of the article in a few parts of one or two sentences, short enough to listen to. From more than one paragraph, so it isn't only about the beginning."""
    paragraphs = [sentences(clean(p)) for p in extract.split("\n") if len(p.strip()) > 40]
    share, out = ([most] if len(paragraphs) == 1 else [3, 2] if len(paragraphs) == 2 else [2, 1, 1, 1]), []
    for n, own in zip(share, paragraphs):
        parts = []
        for s in own:
            if len(s) > 330:
                s = re.split(r"; |, (?:which|while|during which|and) ", s)[0].rstrip(" ,;.") + "."
            if len(s) > 330:
                continue
            if parts and len(parts[-1]) + len(s) < 170:
                parts[-1] += " " + s
            else:
                parts.append(s)
        out += parts[:n]
    return out[:most]


def near(topic, title, extract=""):
    """Is this article about what he asked for? The search always finds something."""
    small = lambda s: re.findall(r"[a-z0-9]+", s.lower())
    a, b = small(topic), small(title)
    if not a or not b:
        return False
    fits = lambda x, words: any(x == w or x.rstrip("s") == w.rstrip("s") or len(x) > 4 and difflib.SequenceMatcher(None, x, w).ratio() >= .78 for w in words)
    said = [x for x in a if x not in ("the", "a", "an", "of", "and", "in", "called")] or a
    hits = sum(fits(x, b) for x in said)
    if hits / len(said) >= .6 or len("".join(a)) > 4 and difflib.SequenceMatcher(None, "".join(a), "".join(b)).ratio() >= .75:    # "card" isn't "Car"
        return True
    return hits > 0 and all(fits(x, b + small(extract[:1500])) for x in said)


def article(topic):
    """The page of Wikipedia about this: {title, extract, fullurl}. None if there is none, and Unknown if nothing there is even close."""
    q = dict(action="query", prop="extracts|pageprops|info", inprop="url", exintro=1, explaintext=1, ppprop="disambiguation")

    def good(p):
        return p if not p.get("missing") and not p.get("invalid") and "disambiguation" not in (p.get("pageprops") or {}) and len(p.get("extract") or "") > 60 else None

    def page(title):
        return good(((ask(titles=title, **q).get("query") or {}).get("pages") or [{}])[0])
    name = topic if re.search(r"[A-Z]", topic) else topic[:1].upper() + topic[1:]
    found = {}

    def search():
        try:
            found["got"] = ask(action="query", list="search", srsearch=topic, srlimit=4, srprop="", srinfo="suggestion|totalhits", generator="search", gsrsearch=topic, gsrlimit=4, exlimit="max",
                               prop=q["prop"], inprop="url", exintro=1, explaintext=1, ppprop="disambiguation").get("query") or {}    # the found pages come along, so nothing is asked twice
        except (OSError, ValueError, AttributeError) as e:
            found["error"] = e
    job = threading.Thread(target=search, daemon=True)    # at the same time, since most names that aren't famous have no page
    job.start()
    hit = page(name) or (page(topic.upper()) if re.fullmatch(r"[a-z]{2,5}", topic) else None)    # "rdma" is RDMA there. The exact name, or one that leads to it: "RTX 5080" is part of "GeForce RTX 50 series"
    if hit:
        return hit
    job.join(8)
    if "got" not in found:
        raise found.get("error") or TimeoutError("the search took too long")
    got = found["got"]
    ready = {p.get("title"): p for p in got.get("pages") or []}
    hits = (got.get("searchinfo") or {}).get("totalhits", FEW)
    meant = (got.get("searchinfo") or {}).get("suggestion") or ""    # "quantom physics" finds nothing, but Wikipedia knows what was meant
    if meant and near(topic, meant):
        hit = page(meant[:1].upper() + meant[1:])
        if hit:
            return hit
        got["search"] = (got.get("search") or []) + ((ask(action="query", list="search", srsearch=meant, srlimit=3, srprop="").get("query") or {}).get("search") or [])
    for title in [f["title"] for f in got.get("search") or []]:
        if near(topic, title) or len(topic.split()) > 1:
            hit = good(ready[title]) if title in ready else page(title)
            if hit and near(topic, hit["title"], hit["extract"]):
                return hit
    if hits < FEW:
        raise Unknown(topic)
    return None


def picture_links(items):
    out = []
    for i in items:
        links = [s.get("src") or "" for s in i.get("srcset") or []]
        if i.get("type") != "image" or not links or not i.get("showInGallery", True) or PLAIN_FILE.search(re.sub(r"[_\-.]", " ", i.get("title", "")[5:])):
            continue
        link = links[0].split("?")[0]
        link = "https:" + link if link.startswith("//") else link
        if not re.match(r"https://(?:upload|thumb)\.wikimedia\.org/", link) or not re.search(r"\.(?:jpe?g|png|webp)$", link, re.I):
            continue
        out.append(re.sub(r"/(\d+)px-(?=[^/]+$)", lambda m: f"/{min(int(m[1]), SMALL)}px-", link))
    return out[:MOST_PICTURES]


KEPT = collections.OrderedDict()    # the last topics, so asking again is quick


def look(topic):
    """{title, short, facts, story, links, url} or None. The words come first: pictures are fetched afterwards."""
    key = " ".join(topic.lower().split())
    if key in KEPT:
        return KEPT[key]
    page = article(topic)
    if not page:
        return None
    parts, extra = story(page["extract"]), {}

    def fetch(name, fn):
        try:
            extra[name] = fn()
        except (OSError, ValueError, KeyError, TypeError):
            pass    # the card is fine without it
    name = page["title"]
    jobs = [threading.Thread(target=fetch, args=a, daemon=True) for a in (
        ("facts", lambda: facts(ask(action="parse", prop="text", section=0, disablelimitreport=1, disableeditsection=1, page=name)["parse"]["text"])),
        ("links", lambda: picture_links(json.loads(get(f"{SITE}/api/rest_v1/page/media-list/" + urllib.parse.quote(name.replace(" ", "_"), safe=""))).get("items") or [])))]
    [j.start() for j in jobs]
    end = time.monotonic() + 7
    [j.join(max(0, end - time.monotonic())) for j in jobs]
    if not parts:
        return None
    short, rows = extra.get("facts") or ("", [])
    got = {"title": name, "short": short if short.lower() != "none" else "", "facts": rows, "story": parts, "links": extra.get("links") or [], "url": page.get("fullurl") or SITE}
    if len(extra) == 2:
        KEPT[key] = got
        while len(KEPT) > 12:
            KEPT.popitem(last=False)
    return got


def pictures(links, each):
    """Fetches the pictures one after another and hands each one on as soon as it's there."""
    for i, link in enumerate(links):
        try:
            each(i, get(link, 2_000_000))
        except (OSError, ValueError):
            continue


def card_box(ui):
    """The box with a topic in it. ui is bebop_hud. floats.py puts it in a small window of its own."""
    import webbrowser

    from PySide6.QtCore import QPointF, QRectF, Qt, QVariantAnimation
    from PySide6.QtGui import QImage, QPainterPath, QPen, QPixmap, QPolygonF

    class Topic(ui.Panel):
        W, WRAP = 600, int(Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop)

        def build(self):
            self.got, self.pics, self.now, self.glide, self.places, self.words, self.heads = None, {}, None, 0.0, [], [], []
            self.slide = QVariantAnimation(self, duration=260)
            self.slide.valueChanged.connect(self.to_spot)

        def tick(self): pass    # nothing on it changes by itself

        def put(self, title, got):
            self.title, self.got = title, got
            self.size, wide = 15, self.W - 32
            tall = lambda words, px, w: ui.QFontMetricsF(ui.font(px)).boundingRect(QRectF(0, 0, w, 9999), self.WRAP, words).height()
            added = got.get("more") or []    # what he found on the web afterwards, each with its question
            shapes = [(size, True, 99, 9) for size in (15, 14, 13, 12)] + ([(13, True, 2, 9), (13, False, 2, 9), (12, False, 1, 9), (13, False, 1, 1), (12, False, 0, 1), (12, False, 0, 1, 1), (11, False, 0, 1, 1)] if added else [])    # for that, some of the old part makes room
            for self.size, facts, parts, newest, *bare in shapes:    # the last ones go without the pictures
                self.words, self.heads = got["story"][:parts], []
                y, self.places = 40 + (22 if got["short"] else 0), []
                self.strip = QRectF(16, y + 4, wide, 148) if got["links"] and not bare else None
                y += 162 if self.strip else 6
                self.grid = []
                for i in range(0, len(got["facts"]) if facts else 0, 2):
                    pair, half = got["facts"][i:i + 2], (wide - 14) / 2
                    high = max(tall(v, 14, half - 4) for _, v in pair) + 20
                    self.grid += [(QRectF(16 + k * (half + 14), y, half, high), *row) for k, row in enumerate(pair)]
                    y += high + 6
                y += 6
                for part in [None, *added[-newest:]]:
                    if part:
                        self.heads.append((QRectF(18, y + 5, wide - 4, 18), f"{part['head']}  ·  from {part['from']}"))
                        self.words = self.words + part["story"]
                        y += 26
                    for words in part["story"] if part else self.words:
                        high = tall(words, self.size, wide - 30) + 14
                        self.places.append(QRectF(16, y, wide, high))
                        y += high + 4
                if y <= 760:
                    break
            self.now = None
            return self.W, int(y) + 38

        def show_picture(self, i, data):
            img = QImage.fromData(data)
            if not img.isNull() and self.strip:
                if img.height() > 300:
                    img = img.scaledToHeight(300, Qt.SmoothTransformation)
                self.pics[i] = QPixmap.fromImage(img)
                self.update()

        def point(self, i):
            """Moves the pointer to the part he's reading now. None takes it away."""
            if i is not None and not 0 <= i < len(self.places):
                return
            old, self.now = self.now, i
            self.slide.stop()
            if i is not None:
                there = self.places[i].top() + 16
                if old is None:
                    self.glide = there
                else:
                    self.slide.setStartValue(float(self.glide)); self.slide.setEndValue(float(there)); self.slide.start()
            self.update()

        def to_spot(self, y):
            self.glide = float(y)
            self.update(0, int(self.places[0].top()) - 20, 40, self.height())

        def draw(self, p, r):
            got, c = self.got, self.accent
            if got["short"]:
                ui.text(p, QRectF(16, 34, self.width() - 32, 22), got["short"][:1].upper() + got["short"][1:], 14, ui.DIM)
            if self.strip:
                n, gap = len(got["links"]), 8
                have = [self.pics.get(i) for i in range(n)]
                share = [max(.6, min(1.9, q.width() / max(1, q.height()))) if q else 1.2 for q in have]    # each gets room for its own shape
                x, room = self.strip.x(), self.strip.width() - gap * (n - 1)
                for q, s in zip(have, share):
                    box = QRectF(x, self.strip.y(), room * s / sum(share), self.strip.height())
                    x += box.width() + gap
                    p.setPen(Qt.NoPen); p.setBrush(ui.color(c, 22)); p.drawRoundedRect(box, 6, 6)
                    if q:
                        scale = max(box.width() / q.width(), box.height() / q.height())
                        w, h = box.width() / scale, box.height() / scale
                        p.save()
                        shape = QPainterPath(); shape.addRoundedRect(box, 6, 6); p.setClipPath(shape, Qt.IntersectClip)
                        p.setRenderHint(ui.QPainter.SmoothPixmapTransform)
                        p.drawPixmap(box, q, QRectF((q.width() - w) / 2, (q.height() - h) * .25, w, h))    # faces are more often at the top
                        p.restore()
            for box, name, value in self.grid:
                ui.text(p, QRectF(box.x(), box.y(), box.width(), 18), name, 12, c.lighter(125))
                p.setFont(ui.font(14)); p.setPen(ui.INK); p.drawText(box.adjusted(0, 18, 0, 4), self.WRAP, value)
            for i, (box, words) in enumerate(zip(self.places, self.words)):
                here = i == self.now and not self.still
                p.setPen(QPen(ui.color(c, 190), 1.2) if here else Qt.NoPen); p.setBrush(ui.color(c, 46 if here else 14))
                p.drawRoundedRect(box, 7, 7)
                p.setFont(ui.font(self.size)); p.setPen(ui.INK if here or self.now is None or self.still else ui.QColor("#b7d3e2"))
                p.drawText(box.adjusted(22, 6, -8, 0), self.WRAP, words)
            for box, words in self.heads:
                ui.text(p, box, words, 12, c.lighter(125))
            if self.now is not None and not self.still:
                y = self.glide
                p.setPen(Qt.NoPen); p.setBrush(c.lighter(130))
                p.drawPolygon(QPolygonF([QPointF(20, y - 7), QPointF(32, y), QPointF(20, y + 7)]))
            if got.get("draft"):    # still being written
                return ui.text(p, QRectF(16, self.height() - 26, self.width() - 32, 20), "Searching the web, nothing opens on your screen", 12, ui.DIM)
            foot = QRectF(16, self.height() - 26, self.width() - 32 - (0 if self.still else 290), 20)
            ui.text(p, foot, (f"From {got['from']}." if got.get("from") else "From Wikipedia, CC BY-SA.") + ("" if self.still else " Click to read more."), 12, ui.DIM)
            if not self.still:
                self.hits.append((foot, lambda: webbrowser.open(got["url"])))
                self.button(p, QRectF(self.width() - 290, self.height() - 32, 98, 24), "More" if got.get("from") or got.get("more") else "Web summary", lambda: self.hud.more_about(got), px=12)
                self.hud.copy_buttons(self, p, ui)

        def as_text(self):
            """The whole card as words, for the clipboard."""
            got = self.got
            return "\n".join([got["title"] + (f": {got['short']}" if got["short"] else ""), "", *[f"{n}: {v}" for n, v in got["facts"]], *([""] if got["facts"] else []), *got["story"], *[w for part in got.get("more") or [] for w in ("", f"{part['head']} (from {part['from']}: {part['url']})", *part["story"])], "", f"From {got.get('from') or 'Wikipedia'}: {got['url']}"])
    return Topic
