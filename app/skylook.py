"""How the calm view of the file ball looks: as constellations or as neurons. Only drawing."""
import math
import random

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

LOOKS = {"stars": "Constellations", "neurons": "Neurons", "all": "All files"}
KEPT = {}    # finished little pictures, so nothing soft is worked out twice


def tint(col, a):
    c = QColor(col)
    c.setAlpha(max(0, min(255, int(a))))
    return c


def keep(key, w, h, ratio, draw):
    if key not in KEPT:
        if len(KEPT) > 160:
            KEPT.clear()
        pic = QPixmap(max(1, round(w * ratio)), max(1, round(h * ratio)))
        pic.setDevicePixelRatio(ratio)
        pic.fill(Qt.transparent)
        q = QPainter(pic)
        q.setRenderHint(QPainter.Antialiasing)
        q.setPen(Qt.NoPen)
        draw(q)
        q.end()
        KEPT[key] = pic
    return KEPT[key]


def glow(col, ratio, size=64):
    """A soft round light."""
    def draw(q):
        g = QRadialGradient(QPointF(size / 2, size / 2), size / 2)
        for at, a in ((0, 230), (.12, 150), (.3, 58), (.6, 14), (1, 0)):
            g.setColorAt(at, tint(col, a))
        q.setBrush(g); q.drawRect(QRectF(0, 0, size, size))
    return keep(("glow", QColor(col).rgb(), ratio), size, size, ratio, draw)


def put(p, pic, x, y, size, a):
    p.setOpacity(max(0.0, min(1.0, a)))
    p.drawPixmap(QRectF(x - size / 2, y - size / 2, size, size), pic, QRectF(pic.rect()))


def night(w, h, ratio):
    """The sky behind the constellations."""
    def draw(q):
        rnd = random.Random(3)
        g = QLinearGradient(0, 0, w * .4, h)
        g.setColorAt(0, QColor(6, 11, 30, 235)); g.setColorAt(.55, QColor(10, 17, 44, 225)); g.setColorAt(1, QColor(4, 8, 22, 240))
        q.setBrush(g); q.drawRect(QRectF(0, 0, w, h))
        for i in range(26):    # the milky way
            t = i / 25
            x, y, r = w * (t * 1.1 - .05) + rnd.uniform(-30, 30), h * (.92 - t * .85) + rnd.gauss(0, h * .07), h * rnd.uniform(.12, .3)
            g = QRadialGradient(QPointF(x, y), r)
            g.setColorAt(0, tint(rnd.choice(("#7f8cff", "#5fa8ff", "#a985ff")), 17)); g.setColorAt(1, tint("#000000", 0))
            q.setBrush(g); q.drawEllipse(QPointF(x, y), r, r)
        for _ in range(int(w * h / 3600)):
            s = rnd.choice((.5, .5, .6, .7, .9))
            q.setBrush(QColor(205, 222, 255, rnd.randint(28, 120))); q.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(0, h)), s, s)
    return keep(("night", w, h, ratio), w, h, ratio, draw)


def tissue(w, h, ratio):
    """The dark, blurry depth behind the neurons."""
    def draw(q):
        rnd = random.Random(5)
        g = QRadialGradient(QPointF(w * .5, h * .48), max(w, h) * .62)
        g.setColorAt(0, QColor(28, 18, 58, 235)); g.setColorAt(.6, QColor(10, 10, 34, 235)); g.setColorAt(1, QColor(4, 6, 20, 245))
        q.setBrush(g); q.drawRect(QRectF(0, 0, w, h))
        for _ in range(16):
            x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(20, 90)
            g = QRadialGradient(QPointF(x, y), r)
            c = rnd.choice(("#ff5fb4", "#5b8cff", "#3fe0d0", "#a06bff"))
            g.setColorAt(0, tint(c, 26)); g.setColorAt(.7, tint(c, 12)); g.setColorAt(1, tint(c, 0))
            q.setBrush(g); q.drawEllipse(QPointF(x, y), r, r)
    return keep(("tissue", w, h, ratio), w, h, ratio, draw)


SHELL = [(lambda y, a: (math.sqrt(1 - y * y) * math.cos(a), y, math.sqrt(1 - y * y) * math.sin(a)))(random.Random(i).uniform(-1, 1), i * 2.4) for i in range(150)]


def light(z):
    """How bright something is: what is behind the ball stays faint."""
    return .16 + .84 * max(0.0, min(1.0, (z + .55) / 1.25))


def stars(p, m, view, t, ratio, dim):
    """dim(node) is 1 for what matters now and less for the rest. view: (cx, cy, R, matrix)."""
    cx, cy, R, M = view
    faint, clear = [], []
    for x, y, z in SHELL:    # far stars that turn along
        Z = M[6] * x + M[7] * y + M[8] * z
        (clear if Z > .3 else faint).append(QPointF(cx + (M[0] * x + M[1] * y + M[2] * z) * R * 1.5, cy + (M[3] * x + M[4] * y + M[5] * z) * R * 1.3))
    p.setPen(QPen(QColor(200, 220, 255, 42), 1.3)); p.drawPoints(faint)
    p.setPen(QPen(QColor(215, 230, 255, 95), 1.7)); p.drawPoints(clear)
    for a, b in m.lines:
        (ax, ay, az), (bx, by, bz) = a.spot, b.spot
        d = math.hypot(bx - ax, by - ay)
        if d > 18:    # the line stops a bit before each star, like on a star map
            u, v = (bx - ax) / d * 8, (by - ay) / d * 8
            p.setPen(QPen(tint(QColor(a.color).lighter(135), 150 * light((az + bz) / 2) * min(dim(a), dim(b))), 1.1))
            p.drawLine(QLineF(ax + u, ay + v, bx - u, by - v))
    for n in sorted(m.nodes + m.guests, key=lambda n: n.spot[2]):
        x, y, z = n.spot
        a, wink = light(z) * dim(n), .88 + .12 * math.sin(t * 2.1 + x * .013 + hash(n.name) % 7)
        big = (17 if n.kind != "title" else 7) if n.hub else 10 if n.kind in ("folder", "game") else 8
        big *= .8 + .28 * z
        put(p, glow(n.color, ratio), x, y, big * 4.6 * wink, a * .9)
        p.setOpacity(a)
        if n.hub and n.kind != "title":
            r = big * 1.75 * wink
            for dx, dy in ((r, 0), (0, r)):
                g = QLinearGradient(x - dx, y - dy, x + dx, y + dy)
                g.setColorAt(0, tint("#ffffff", 0)); g.setColorAt(.5, tint("#ffffff", 220)); g.setColorAt(1, tint("#ffffff", 0))
                p.setPen(QPen(QBrush(g), 1.3)); p.drawLine(QLineF(x - dx, y - dy, x + dx, y + dy))
        p.setPen(Qt.NoPen); p.setBrush(QColor(n.color).lighter(170)); p.drawEllipse(QPointF(x, y), big * .24 + .6, big * .24 + .6)
        if n.kind == "folder" and not n.hub:    # a folder is a star with a ring: there's more inside
            p.setBrush(Qt.NoBrush); p.setPen(QPen(tint(n.color, 170), 1.1)); p.drawEllipse(QPointF(x, y), big * .62, big * .62)
    p.setOpacity(1)


def cell(col, ratio, seed):
    """The body of a nerve cell, a soft uneven blob with a bright middle."""
    size, rnd = 96, random.Random(seed)

    def draw(q):
        k, mid = 11, size / 2
        far = [mid * rnd.uniform(.5, .74) for _ in range(k)]
        pts = [QPointF(mid + math.cos(i / k * math.tau) * far[i], mid + math.sin(i / k * math.tau) * far[i]) for i in range(k)]
        path = QPainterPath((pts[-1] + pts[0]) / 2)
        for i in range(k):
            path.quadTo(pts[i], (pts[i] + pts[(i + 1) % k]) / 2)
        g = QRadialGradient(QPointF(mid * .9, mid * .85), mid * .8)
        g.setColorAt(0, tint(QColor(col).lighter(165), 245)); g.setColorAt(.35, tint(col, 215)); g.setColorAt(1, tint(QColor(col).darker(190), 205))
        q.setBrush(g); q.setPen(QPen(tint(QColor(col).lighter(150), 150), 1.6)); q.drawPath(path)
        g = QRadialGradient(QPointF(mid, mid), mid * .26)
        g.setColorAt(0, tint("#ffffff", 235)); g.setColorAt(.5, tint(QColor(col).lighter(180), 190)); g.setColorAt(1, tint(col, 0))
        q.setPen(Qt.NoPen); q.setBrush(g); q.drawEllipse(QPointF(mid, mid), mid * .26, mid * .26)
    return keep(("cell", QColor(col).rgb(), ratio, seed), size, size, ratio, draw)


def bend(a, b, seed, much=.16):
    """A nerve between two points: a curve with a small swing. Returns its four points."""
    (ax, ay, _), (bx, by, _) = a, b
    s = ((seed % 97) / 48 - 1) * much
    dx, dy = bx - ax, by - ay
    return (ax, ay), (ax + dx * .33 - dy * s, ay + dy * .33 + dx * s), (ax + dx * .68 + dy * s * .8, ay + dy * .68 - dx * s * .8), (bx, by)


def along(c, t):
    u = 1 - t
    k = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
    return sum(q * o[0] for q, o in zip(k, c)), sum(q * o[1] for q, o in zip(k, c))


def curve(c):
    path = QPainterPath(QPointF(*c[0]))
    path.cubicTo(QPointF(*c[1]), QPointF(*c[2]), QPointF(*c[3]))
    return path


def neurons(p, m, view, t, ratio, dim):
    cx, cy, R, _ = view
    p.setBrush(Qt.NoBrush)
    ways = [(m_a, m_b, 1) for m_a, m_b in m.bridges] + [(g[0], n, 0) for g in m.groups for n in g[1:]]
    sparks = []
    for a, b, bridge in ways:
        z, seed = (a.spot[2] + b.spot[2]) / 2, sum(map(ord, a.name + b.name))
        lit = light(z) * min(dim(a), dim(b))
        c = bend(a.spot, b.spot, seed)
        path = curve(c)
        if not bridge:
            p.setPen(QPen(tint(a.color, 42 * lit), 5.5, Qt.SolidLine, Qt.RoundCap)); p.drawPath(path)
        p.setPen(QPen(tint(QColor(b.color).lighter(120), (62 if bridge else 170) * lit), 1.0 if bridge else 1.6, Qt.SolidLine, Qt.RoundCap)); p.drawPath(path)
        go = (t * (.16 if bridge else .3) + seed * .137) % 1.6    # a signal runs along it, then a pause
        if go < 1 and lit > .35:
            sparks.append((*along(c, go), a.color, lit * math.sin(go * math.pi)))
    for g in m.groups:    # short branches that end in nothing
        hub = g[0]
        x, y, z = hub.spot
        rnd, a = random.Random(hub.name), light(z) * dim(hub)
        size = R * (.15 if hub.kind != "title" else .1) * (.85 + .3 * z)
        p.setPen(QPen(tint(hub.color, 125 * a), 1.5, Qt.SolidLine, Qt.RoundCap))
        path, tips = QPainterPath(), QPainterPath()
        for i in range(8):
            w = i / 8 * math.tau + rnd.uniform(-.3, .3) + math.sin(t * .5 + i) * .05
            far = size * rnd.uniform(.8, 1.25)
            ex, ey = x + math.cos(w) * far, y + math.sin(w) * far
            k = w + rnd.uniform(-.7, .7)
            path.moveTo(x, y); path.quadTo(x + math.cos(k) * far * .55, y + math.sin(k) * far * .55, ex, ey)
            for side in (-.5, .45):
                tips.moveTo(ex, ey); tips.lineTo(ex + math.cos(w + side) * far * .36, ey + math.sin(w + side) * far * .36)
        p.drawPath(path)
        p.setPen(QPen(tint(hub.color, 85 * a), 1)); p.drawPath(tips)
    for n in sorted(m.nodes + m.guests, key=lambda n: n.spot[2]):
        x, y, z = n.spot
        a = light(z) * dim(n)
        if n.hub:
            size = (46 if n.kind != "title" else 26) * (.85 + .3 * z) * (1 + .03 * math.sin(t * 1.7 + len(n.name)))
            put(p, glow(n.color, ratio), x, y, size * 2.3, a * .75)
            put(p, cell(n.color, ratio, len(n.name)), x, y, size, a)
        else:
            size = (19 if n.kind in ("folder", "game") else 13) * (.85 + .3 * z)
            put(p, glow(n.color, ratio), x, y, size * 2.2, a * .8)
            p.setOpacity(a); p.setPen(Qt.NoPen); p.setBrush(tint(QColor(n.color).lighter(135), 235)); p.drawEllipse(QPointF(x, y), size * .22, size * .22)
            if n.kind == "folder":
                p.setBrush(Qt.NoBrush); p.setPen(QPen(tint(n.color, 180), 1.4)); p.drawEllipse(QPointF(x, y), size * .42, size * .42)
    for x, y, col, a in sparks:
        put(p, glow("#ffffff", ratio), x, y, 13, a)
        put(p, glow(col, ratio), x, y, 26, a * .8)
    p.setOpacity(1)


def outskirts(p, m, view, t, dim, straight=False):
    """The files further out: small cells on long nerves. Drawn in few strokes, because there are hundreds."""
    dots, sparks = {}, []
    p.setBrush(Qt.NoBrush)
    for g in m.outer:
        hub = g[0]
        a = hub.lit * dim(hub)
        if a < .03 and all(n.lit < .03 for n in g):
            continue
        seed = sum(map(ord, hub.name))
        c = bend(hub.to.spot, hub.spot, seed, .1)
        far = min(hub.lit, .3 + .7 * light(hub.to.spot[2])) * dim(hub)
        p.setPen(QPen(tint(hub.color, 62 * far), 1.1)); p.drawPath(curve(c))
        go = (t * .12 + seed * .137) % 2
        if go < 1 and far > .3:
            sparks.append((*along(c, go), far * math.sin(go * math.pi)))
        path = QPainterPath()
        for i, n in enumerate(g[1:]):
            if n.lit > .05:
                path.addPath(curve(bend(hub.spot, n.spot, seed + i * 31, 0 if straight else .22)))
        p.setPen(QPen(tint(QColor(hub.color).lighter(110), 120 * a), 1.2, Qt.SolidLine, Qt.RoundCap)); p.drawPath(path)
        for n in g:
            b = int(min(1, n.lit * dim(n)) * 5)
            if b:
                dots.setdefault((n.color, b, n is hub), []).append(QPointF(n.spot[0], n.spot[1]))
    for (col, b, hub), pts in dots.items():
        for size, a in ((17 if hub else 10, 9), (11 if hub else 6, 17)):
            p.setPen(QPen(tint(col, a * b), size, Qt.SolidLine, Qt.RoundCap)); p.drawPoints(pts)
        p.setPen(QPen(tint(QColor(col).lighter(140), 48 * b), 6 if hub else 3.2, Qt.SolidLine, Qt.RoundCap)); p.drawPoints(pts)
    p.setPen(QPen(QColor(255, 255, 255, 190), 2.6, Qt.SolidLine, Qt.RoundCap))
    p.drawPoints([QPointF(x, y) for x, y, a in sparks if a > .4])


def background(look, w, h, ratio):
    return night(w, h, ratio) if look == "stars" else tissue(w, h, ratio)
