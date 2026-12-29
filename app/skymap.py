"""The calm view of the file ball: a few groups at a time instead of every file. First the main folders, what was opened lately and the games; a click on a folder goes into it.
Only looks: nothing is changed, moved or deleted, and nothing leaves this PC."""
import math
import os
import random
import struct
import sys
import time

import fileball
from fileball import unit

WIN = sys.platform == "win32"
FEW, PAGE = 5, 40    # things shown around a main folder, and in an opened one
LATELY = 8           # recently opened files
AROUND = (1.6, 2.2, 2.9, 3.7), (10, 16, 22, 28)    # further out there is more: how far, in balls, and how many clusters of files at each distance
CLUSTER = 7          # files in one of them
GAMES = "#ffd166"
KINDS = (("Pictures", "#ff7fb0", {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic", ".tif", ".tiff", ".psd", ".svg", ".blend"}),
         ("Videos", "#ffb84d", {".mp4", ".mkv", ".mov", ".avi", ".webm"}), ("Music", "#b79bff", {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".m4r", ".aac", ".wma"}),
         ("Documents", "#ff8a66", {".txt", ".md", ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".rtf", ".odt", ".csv", ".log"}),
         ("Other files", "#7ea6ff", None))


class Node:
    """One thing on the map. kind: "folder", "file", "game", "games" (a list of games), "more" (the next page) or "title" (only a name)."""
    __slots__ = ("kind", "name", "note", "color", "file", "game", "path", "count", "p", "spot", "hub", "named", "page", "lit", "to")

    def __init__(self, kind, name, color, note="", file=None, game=None, path="", count=0, named=False, page=0):
        self.kind, self.name, self.color, self.note, self.file, self.game, self.path, self.count = kind, name, color, note, file, game, path, count
        self.lit, self.to = 1.0, None    # further out: how visible it is now, and which hub its cluster hangs on
        self.named, self.page, self.p, self.spot, self.hub = named, page, None, None, False    # named: its name shows without pointing at it


class Map:
    """groups: [[hub, others...]], lines: [(node, node)] that make the shapes, bridges: the same between two hubs."""

    def __init__(self, trail, groups, more=()):
        """more: clusters for further out, [(name of the group they belong to or "", [hub, files...])]"""
        self.trail, self.groups = trail, groups    # trail: [(name, what to open)] from everything to here
        self.lines, self.bridges, self.guests = [], [], []
        self.nodes = [n for g in groups for n in g]
        place(self)
        self.outer = surround(self, more)
        self.wide = [n for g in self.outer for n in g]
        self.far = max((math.hypot(*g[0].p) for g in self.outer), default=0)
        self.files = {n.file.path: n for n in self.wide + self.nodes if n.file}

    def node_of(self, thing):
        """The node of a file or of a game's node, or None."""
        return thing if isinstance(thing, Node) else self.files.get(thing.path) or next((g for g in self.guests if g.file.path == thing.path), None) if thing else None

    def visit(self, file, others=()):
        """Brings a file that isn't on the map, and the ones that go with it, next to its group. The last visitors leave."""
        self.guests = []
        me = self.node_of(file)
        if not me:
            home = next((g[0] for g in self.groups if g[0].kind == "folder" and g[0].name == file.place), self.groups[0][0])
            me = Node("file", file.name, file.color, file=file)
            me.p = near(home.p, .22, 1.1, 1)
            self.guests.append(me)
        for i, f in enumerate(f for f in others if not self.node_of(f)):
            n = Node("file", f.name, f.color, file=f)
            far = math.hypot(*me.p)
            n.p = near(me.p, (.2 + .03 * (i % 3)) / far, i * 2.4 + 2.2, far)
            self.guests.append(n)
        return me


# ---- where things go
def near(p, far, angle, long=None):
    """The point that is far away from p on the ball, in the direction of angle."""
    x, y, z = unit(*p)
    ax, ay, az = unit(*((-y, x, 0) if abs(z) < .9 else (0, -z, y)))
    bx, by, bz = y * az - z * ay, z * ax - x * az, x * ay - y * ax
    s, c = math.sin(far), math.cos(far)
    u, v = s * math.cos(angle), s * math.sin(angle)
    q = x * c + ax * u + bx * v, y * c + ay * u + by * v, z * c + az * u + bz * v
    return tuple(a * long for a in q) if long else q


def place(m):
    """Spreads the groups over the ball, the first ones in front, and joins each into a shape without crossings."""
    n = len(m.groups)
    spots = []
    for i in range(n):
        y = 1 - 2 * (i + .5) / n if n > 2 else 0
        r, a = math.sqrt(max(0, 1 - y * y)), i * 2.399963 if n > 2 else i * math.pi
        spots.append((r * math.cos(a), y, r * math.sin(a)))
    spots.sort(key=lambda p: -fileball.at(fileball.START, p)[2])
    if n < 3:    # one or two groups are right in front
        spots = [(0.0, .34, .94)] if n == 1 else [unit(-.6, .4, .78), unit(.6, .2, .78)]
    room = math.sqrt(4 * math.pi / max(1, n)) / 2 * .82 if n > 2 else 1.1 if n == 1 else .6
    for g, p in zip(m.groups, spots):
        hub, rest, rnd = g[0], g[1:], random.Random(g[0].name)
        hub.p, hub.hub = p, True
        far, first = min(room, .14 * math.sqrt(len(rest)) + .12), rnd.random() * 6.3
        for i, node in enumerate(rest):
            node.p = near(p, far * (.42 + .58 * math.sqrt((i + rnd.random() * .5) / max(1, len(rest) - .5))), first + i * 2.399963 + rnd.uniform(-.25, .25), 1)
        joined, left = [hub], list(rest)
        while left:    # the nearest star comes next
            a, b = min(((a, b) for a in joined for b in left), key=lambda q: math.dist(q[0].p, q[1].p))
            m.lines.append((a, b)); joined.append(b); left.remove(b)
    hubs, seen = [g[0] for g in m.groups], set()
    for a in hubs:
        for b in sorted((b for b in hubs if b is not a), key=lambda b: math.dist(a.p, b.p))[:2]:
            if frozenset((id(a), id(b))) not in seen:
                seen.add(frozenset((id(a), id(b))))
                m.bridges.append((a, b))


def surround(m, more):
    """Places the clusters around the ball, each on the side of the group it belongs to. Returns the ones that got a place."""
    spots = []
    for far, n in zip(*AROUND):
        for i in range(n):
            y = 1 - 2 * (i + .5) / n
            r, a = math.sqrt(max(0, 1 - y * y)), i * 2.399963 + far * 5
            spots.append((r * math.cos(a) * far, y * far * .8, r * math.sin(a) * far))    # a bit flat, because the panel is wider than high
    hubs, waiting, out = {g[0].name: g[0] for g in m.groups}, {}, []
    for name, c in more:
        waiting.setdefault(name, []).append(c)
    while spots and waiting:    # one for each group in turn, so a big folder doesn't take all the room
        for name in list(waiting):
            c = waiting[name].pop(0)
            if not waiting[name]:
                del waiting[name]
            hub = hubs.get(name) or m.groups[len(out) % len(m.groups)][0]
            p = min(spots, key=lambda q: math.hypot(*q) * 1.2 + math.dist(unit(*q), hub.p))
            spots.remove(p)
            c[0].p, c[0].to, far, rnd = p, hub, math.hypot(*p), random.Random(c[0].name)
            for i, n in enumerate(c[1:]):
                n.p = near(p, (.24 + .1 * rnd.random()) / far, i * math.tau / max(1, len(c) - 1) + rnd.uniform(-.3, .3), far * rnd.uniform(.94, 1.06))
            out.append(c)
            if not spots:
                break
    return out


# ---- what was opened lately
def target(data):
    """The path inside a Windows shortcut, or ""."""
    try:
        if data[:4] != b"L\0\0\0" or not data[20] & 2:
            return ""
        at = 76 + (2 + struct.unpack_from("<H", data, 76)[0] if data[20] & 1 else 0)
        _, head, flags, _, base, _, rest = struct.unpack_from("<7I", data, at)
        if not flags & 1:    # on another PC in the network
            return ""
        if head >= 0x24:
            wide = lambda off: data[at + off:].decode("utf-16-le", "ignore").split("\0", 1)[0]
            return wide(struct.unpack_from("<I", data, at + 28)[0]) + wide(struct.unpack_from("<I", data, at + 32)[0])
        thin = lambda off: data[at + off:data.index(b"\0", at + off)].decode("mbcs" if WIN else "utf-8", "ignore")
        return thin(base) + thin(rest)
    except (struct.error, ValueError, IndexError):
        return ""


def recent_folder():
    return os.path.join(os.environ.get("APPDATA") or "", "Microsoft", "Windows", "Recent")


def lately(places, most=60):
    """The files he opened last, in any program, from Windows' own list."""
    out, seen = [], set()
    try:
        with os.scandir(recent_folder()) as rows:
            links = sorted(((e.stat().st_mtime, e.path) for e in rows if e.name.lower().endswith(".lnk")), reverse=True)[:150]
    except OSError:
        return []
    for when, link in links:
        try:
            with open(link, "rb") as f:
                path = target(f.read(20_000))
            name, key = os.path.basename(path), os.path.normcase(path)
            if not path or path.startswith("\\\\") or key in seen or not fileball.can_open(name) or fileball.SECRET.search(name) or not os.path.isfile(path):
                continue
            seen.add(key)
            out.append(as_file(path, places, when))
        except OSError:
            continue
        if len(out) == most:
            break
    return out


def as_file(path, places, when=None, stat=None):
    s = stat or os.stat(path)
    inside = [(n, w, c) for n, w, c in places if os.path.normcase(path).startswith(os.path.normcase(w) + os.sep)]
    name, _, col = max(inside, key=lambda q: len(q[1])) if inside else (os.path.basename(os.path.dirname(path)) or "This PC", "", "#7ea6ff")
    return fileball.File(path, os.path.basename(path), os.path.dirname(path), name, col, s.st_size, when or s.st_mtime, not getattr(s, "st_file_attributes", 0) & 0x441000)


# ---- the maps
def home(places, every, opened, games):
    """Everything at a glance, and more of each folder further out. opened: what he opened lately, the newest first."""
    groups, more, recent, shown = [], [], opened[:LATELY], set()
    if not recent:
        recent, title = sorted((f for f in every if fileball.can_open(f.name) and not fileball.SECRET.search(f.name)), key=lambda f: -f.when)[:LATELY], "Newest files"
    else:
        title = "Opened lately"
    if recent:
        groups.append([Node("title", title, "#e4f6ff")] + [Node("file", f.name, f.color, file=f, named=True) for f in recent])
    if games:
        groups.append([Node("games", "Games", GAMES, count=len(games))] + [Node("game", g.name, GAMES, g.shop, game=g) for g in games[:FEW + 2]])
    inside = {}
    for f in every:
        inside.setdefault(f.place, []).append(f)
    for name, root, col in places:
        files = inside.get(name)
        if not files:
            continue
        folders, rows = {}, []
        for f in files:
            if name == "Downloads" and any(o.path == f.path for o in opened):
                continue
            part = os.path.relpath(f.path, root).split(os.sep)
            if len(part) > 1:
                n, when = folders.get(part[0], (0, 0))
                folders[part[0]] = n + 1, max(when, f.when)
            else:
                rows.append((f.when, Node("file", f.name, col, file=f)))
        rows += [(when, Node("folder", n, col, path=os.path.join(root, n), count=k)) for n, (k, when) in folders.items()]
        rows.sort(key=lambda r: -r[0])
        mine = [Node("file", o.name, col, file=o, named=True) for o in opened if o.place == name][:LATELY] if name == "Downloads" else []    # The user wants the ones he opened lately there
        mine += [n for _, n in rows[:max(0, FEW + 2 - len(mine)) if mine else FEW]]
        groups.append([Node("folder", name, col, path=root, count=len(files))] + mine)
        shown |= {n.file.path for n in mine if n.file}
        more += [(name, c) for c in clusters(files, root, name, col, shown)]
    return Map([("Everything", None)], groups, more) if groups else None


def clusters(files, root, name, col, shown):
    """The rest of one main folder, folder by folder, the newest first: [[hub, files...]]."""
    by = {}
    for f in sorted(files, key=lambda f: -f.when):
        if f.path not in shown:
            by.setdefault(f.folder, []).append(f)
    out, left = [], list(by.items())
    for turn in range(8):    # the next parts of a big folder come after every folder had one
        for where, some in left:
            part = some[turn * CLUSTER:(turn + 1) * CLUSTER]
            if part:
                here = os.path.basename(where) if os.path.normcase(where) != os.path.normcase(root) else f"More in {name}"
                out.append([Node("folder", here, col, path=where, count=len(some) if not turn else 0)] + [Node("file", f.name, col, file=f) for f in part])
    return out[:sum(AROUND[1])]


def folder(path, trail, places, page=0):
    """What is in one folder: its folders, and its files by kind, the newest first. A page at a time."""
    dirs, files = [], []
    with os.scandir(path) as rows:
        for i, e in enumerate(rows):
            if i > 20000:
                break
            try:
                if e.name.startswith((".", "~$")) or e.is_symlink() or getattr(e, "is_junction", lambda: False)():
                    continue
                s = e.stat(follow_symlinks=False)
                if getattr(s, "st_file_attributes", 0) & 0x6 or e.name.lower() in fileball.JUNK:
                    continue
                if e.is_dir(follow_symlinks=False):
                    if e.name.lower() not in fileball.SKIP:
                        dirs.append((s.st_mtime, e.path))
                else:
                    files.append(as_file(e.path, places, stat=s))
            except OSError:
                continue
    here = os.path.basename(path) or path
    col = next((c for _, w, c in places if os.path.normcase(path).startswith(os.path.normcase(w))), "#4fd8ff")
    things = [("d", p) for _, p in sorted(dirs, reverse=True)] + [("f", f) for f in sorted(files, key=lambda f: -f.when)]
    some, groups = things[page * PAGE:(page + 1) * PAGE], []
    folders = [Node("folder", os.path.basename(p), col, path=p, named=True) for k, p in some if k == "d"]
    if folders or not some:
        groups.append([Node("title", here if some else "Nothing in here", col)] + folders)
    left = [f for k, f in some if k == "f"]
    for name, tint, ends in KINDS:
        got = [f for f in left if ends is None or os.path.splitext(f.name)[1].lower() in ends]
        left = [f for f in left if f not in got]
        if got:
            groups.append([Node("title", name, tint)] + [Node("file", f.name, tint, file=f, named=True) for f in got])
    more = len(things) - (page + 1) * PAGE
    if more > 0:
        groups.append([Node("more", f"{more:,} more", "#cfe6f3", path=path, page=page + 1)])
    months = {}
    for k, f in things[(page + 1) * PAGE:]:    # the next ones are already further out, by month
        if k == "f":
            months.setdefault(time.strftime("%B %Y", time.localtime(f.when)), []).append(f)
    out = [("", [Node("title", month, col)] + [Node("file", f.name, col, file=f) for f in some[i:i + CLUSTER]]) for month, some in months.items() for i in range(0, len(some), CLUSTER)]
    return Map(trail, groups, out[:sum(AROUND[1])])


def shelf(games, trail, library=(), page=None):
    """The games: the installed ones by shop, or with a page the ones that are only in the library."""
    if page is not None:
        some, more = library[page * PAGE:(page + 1) * PAGE], len(library) - (page + 1) * PAGE
        parts = [("Not installed", some)]
    else:
        more, shops = 0, {}
        for g in games:
            shops.setdefault(g.shop, []).append(g)
        parts = sorted(shops.items(), key=lambda q: -len(q[1]))
    groups = []
    for shop, some in parts:
        some = sorted(some, key=lambda g: g.name.casefold())
        size = math.ceil(len(some) / max(1, math.ceil(len(some) / 9)))
        for i in range(0, len(some), size or 1):    # small groups are easier to look through than one of thirty
            part = some[i:i + size]
            title = shop if len(some) <= size else f"{shop}  {part[0].name[0].upper()} to {part[-1].name[0].upper()}"
            groups.append([Node("title", title, GAMES if page is None else "#8fa3b5")] + [Node("game", g.name, GAMES if page is None else "#8fa3b5", g.shop, game=g, named=True) for g in part])
    if page is None and library:
        groups.append([Node("games", "Not installed", "#8fa3b5", count=len(library), page=1)])
    if more > 0:
        groups.append([Node("games", f"{more} more", "#cfe6f3", page=page + 2)])
    return Map(trail, groups) if groups else None
