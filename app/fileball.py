"""The file ball: finds the user's newest files, works out which belong together, and places them on a ball.
It only looks at files. It never changes, moves or deletes one, and nothing it reads leaves this PC."""
import math
import os
import re
import subprocess
import sys
import time
from bisect import bisect_left
from pathlib import Path

from PySide6.QtCore import QStandardPaths as Std

WIN = sys.platform == "win32"
MOST = 1500         # files on the ball
EACH = 400          # and from one place, so hundreds of camera pictures don't fill it
DEEP = 4            # folders inside folders
LOOK = 40000        # entries it goes through in one place before it stops
SECONDS = 6         # and the longest it takes for one place
READ = 300_000      # bigger text files aren't read for names of other files
PLACES = [("Desktop", Std.DesktopLocation, "#4fd8ff"), ("Documents", Std.DocumentsLocation, "#ff8a66"), ("Downloads", Std.DownloadLocation, "#7ea6ff"),
          ("Pictures", Std.PicturesLocation, "#ff7fb0"), ("Music", Std.MusicLocation, "#b79bff"), ("Videos", Std.MoviesLocation, "#ffb84d")]
SKIP = {"env", "venv", "node_modules", "__pycache__", "site-packages", "appdata", "$recycle.bin"}
JUNK = {"desktop.ini", "thumbs.db", ".ds_store"}
TEXT = {".txt", ".md", ".py", ".json", ".html", ".css", ".js", ".csv", ".bat", ".ini", ".m3u", ".m3u8", ".ino", ".xml", ".srt", ".yaml", ".yml", ".cfg", ".log"}
# Only these open with a click. Anything that could run a program is shown in its folder instead.
OPENS = {".txt", ".md", ".log", ".csv", ".json", ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".rtf", ".odt", ".png", ".jpg", ".jpeg", ".gif", ".webp",
         ".bmp", ".heic", ".tif", ".tiff", ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".m4r", ".aac", ".wma", ".mp4", ".mkv", ".mov", ".avi", ".webm", ".zip", ".psd", ".blend"}
SECRET = re.compile(r"token|passw|secret|credential|(?<![a-z])(?:api|private|ssh)?keys?(?![a-z])|models\.json", re.I)    # never read, only shown by name
WRITTEN = re.compile(r"[\w\-().]*[\w\-()]\.\w{1,8}")    # something in a text that looks like a file's name
COMMON = set("""screenshot screen shot image images photo picture video audio file files copy final untitled document backup version edit edited download
downloads with from this that your what have and the for new img dsc vid whatsapp capture recording snapchat setup install installer part main test page
desktop icon""".split())
USES, NAME, FOLDER = "uses", "name", "folder"


class File:
    __slots__ = ("path", "name", "folder", "place", "color", "size", "when", "p", "v", "links", "spot", "here", "made", "linked")

    def __init__(self, path, name, folder, place, col, size, when, here, made=0):
        self.path, self.name, self.folder, self.place, self.color, self.size, self.when, self.here = path, name, folder, place, col, size, when, here
        self.made, self.p, self.linked = made or when, None, False    # linked: were its links worked out
        self.links, self.spot = [], None    # links: (other file, kind, why)


class Ball:
    """files, links [(file, file, kind)] and the places [(name, colour, point)]."""
    def __init__(self, files, links, places):
        self.files, self.links, self.places = files, links, places
        self.folders = {}
        for f in files:
            self.folders.setdefault(f.folder, []).append(f)

    def join(self, files):
        """More files on a finished ball. settle() gave them their points."""
        have = {f.path for f in self.files}
        for f in files:
            if f.path not in have and f.p:
                self.files.append(f)
                self.folders.setdefault(f.folder, []).append(f)

    def related(self, f, kinds):
        """[(file, kind, why)] with the strongest reasons first, each file once."""
        rows = [r for k in (USES, NAME) if k in kinds for r in f.links if r[1] == k]
        if FOLDER in kinds:
            seen = {id(r[0]) for r in rows}
            rows += [(o, FOLDER, "Same folder") for o in self.folders.get(f.folder, ()) if o is not f and id(o) not in seen]
        return rows

    def find(self, words):
        """Files whose name or place has all the words, best first."""
        want = words.casefold().split()
        hits = [f for f in self.files if want and all(w in f.name.casefold() or w == f.place.casefold() for w in want)]
        return sorted(hits, key=lambda f: (not f.name.casefold().startswith(want[0]), len(f.name)))


def places():
    """[(name, folder, colour)] of the folders to look in, each folder once."""
    out, seen = [], set()
    here = Path(__file__).resolve().parent
    own = here
    for name, where, col in PLACES:
        out.append((name, Std.writableLocation(where), col))
    out.append(("Bebop", str(own), "#46e6a6"))
    good = []
    for name, where, col in out:
        key = os.path.normcase(os.path.normpath(where)) if where else ""
        if key and key not in seen and os.path.isdir(where) and key != os.path.normcase(str(Path.home())):
            seen.add(key)
            good.append((name, os.path.normpath(where), col))
    return good


def walk(name, root, col, others=(), stop_now=lambda: None):
    """Every file of one place, not going into links, hidden folders, programs' parts or another place."""
    out, todo, n, stop = [], [(root, 0)], 0, time.monotonic() + SECONDS
    while todo:
        folder, deep = todo.pop(0)
        try:
            with os.scandir(folder) as rows:
                for e in rows:
                    n += 1
                    if n > LOOK or time.monotonic() > stop:
                        return out
                    if n % 200 == 0:
                        stop_now()
                        time.sleep(.001)    # the window must stay smooth
                    try:
                        if e.name.startswith((".", "~$")) or e.is_symlink() or getattr(e, "is_junction", lambda: False)():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if deep < DEEP and e.name.lower() not in SKIP and os.path.normcase(e.path) not in others:
                                todo.append((e.path, deep + 1))
                            continue
                        s = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    flags = getattr(s, "st_file_attributes", 0)
                    if flags & 0x6 or e.name.lower() in JUNK:    # hidden or system
                        continue
                    out.append(File(e.path, e.name, folder, name, col, s.st_size, s.st_mtime, not flags & 0x441000, getattr(s, "st_birthtime", 0) or (s.st_ctime if WIN else 0)))    # not here = only in the cloud: reading would download it
        except OSError:
            pass
    return out


def share(groups, most=MOST):
    """The newest files, divided fairly: a small folder shows everything, the big ones split the rest."""
    left, out = most, []
    order = sorted(groups, key=len)
    for i, g in enumerate(order):
        take = min(len(g), EACH, left // (len(order) - i))
        out += sorted(g, key=lambda f: -f.when)[:take]
        left -= take
    return out


def words(name):
    stem = name.rsplit(".", 1)[0].casefold()
    return {w for w in re.findall(r"[^\W\d_]{4,}", stem) if w not in COMMON}


def connect(files, only=None, stop=lambda: None):
    """The links that aren't just "same folder". only: just the ones of this file."""
    links, seen = [], set()

    def link(a, b, kind, why_a, why_b):
        key = frozenset((id(a), id(b)))
        if a is b or key in seen or only and only is not a and only is not b:
            return
        seen.add(key)
        links.append((a, b, kind))
        a.links.append((b, kind, why_a)); b.links.append((a, kind, why_b))

    ends = {}    # "photo.jpg" -> every file whose name ends with that, like "volcano photo.jpg"
    for f in files:
        m = WRITTEN.findall(f.name.casefold())
        if m and len(f.name) > 5:
            ends.setdefault(m[-1], []).append(f)
    code = {(f.folder, f.name[:-3].casefold()): f for f in files if f.name.lower().endswith(".py")}
    until = time.monotonic() + 25
    if not only:
        for f in files:
            f.linked = True
    for f in files:
        kind = os.path.splitext(f.name)[1].lower()
        if kind not in TEXT or not f.here or f.size > READ or SECRET.search(f.name):
            continue
        if time.monotonic() > until:
            break
        stop()
        try:
            with open(f.path, encoding="utf-8", errors="ignore") as src:
                inside = src.read().casefold()
        except OSError:
            continue
        time.sleep(.001)
        found = [code.get((f.folder, w)) for w in re.findall(r"^[ \t]*(?:import|from)[ \t]+(\w+)", inside, re.M)] if kind == ".py" else []
        for m in WRITTEN.finditer(inside):
            for o in ends.get(m[0], ()):
                n = o.name.casefold()
                start = m.end() - len(n)
                if start >= 0 and inside.startswith(n, start) and not (start and (inside[start - 1].isalnum() or inside[start - 1] == "_")):
                    found.append(o)
        for o in found:
            if o:
                link(f, o, USES, "This file uses it", "It uses this file")
    shared = {}
    for f in files:
        for w in words(f.name):
            shared.setdefault(w, []).append(f)
    for w, group in sorted(shared.items()):
        if 2 <= len(group) <= 7:    # a word in more files than that says little
            for i, a in enumerate(group):
                for b in group[i + 1:]:
                    if a.folder != b.folder or w not in COMMON and len(group) <= 4:
                        link(a, b, NAME, f"Both names say \"{w}\"", f"Both names say \"{w}\"")
    return links


def web(files):
    """A light web between neighbours of one folder, because every pair would hide the ball."""
    folders, links = {}, []
    for f in files:
        folders.setdefault(f.folder, []).append(f)
    for group in folders.values():
        for i, a in enumerate(group):
            for step in (1, 3):
                if i + step < len(group):
                    links.append((a, group[i + step], FOLDER))
    return links


def unit(x, y, z):
    d = math.sqrt(x * x + y * y + z * z) or 1.0
    return x / d, y / d, z / d


def spread(files, before=None):
    """Gives every file a point on the ball, evenly, so that each folder is one area. Returns the files in the order of their points."""
    old = [f for f in files if before and f.path in before]
    if len(old) > .9 * len(files):    # only a few are new: the ball stays as it is
        where = {}
        for f in old:
            f.p = where[f.folder] = before[f.path]
        for i, f in enumerate(f for f in files if f.path not in before):
            x, y, z = where.get(f.folder) or unit(math.sin(i * 7.1), math.cos(i * 3.3), math.sin(i * 1.7 + 1))
            f.p = where[f.folder] = unit(x + .05 * math.sin(i * 2.4), y + .05 * math.cos(i * 2.4), z + .03)
        rank = {path: i for i, path in enumerate(before)}
        return sorted(files, key=lambda f: rank.get(f.path, len(rank)))
    files = sorted(files, key=lambda f: (f.place, f.folder.casefold(), f.name.casefold()))
    n, points = len(files), []
    for i in range(n):
        y = 1 - 2 * (i + .5) / n
        r, a = math.sqrt(max(0, 1 - y * y)), i * 2.399963
        points.append((r * math.cos(a), y, r * math.sin(a)))

    def split(lo, hi, pts):
        """Halves the files between two folders if possible, and the points across their longest side."""
        if hi - lo == 1:
            files[lo].p = pts[0]
            return
        mid = (lo + hi) // 2
        for key in (lambda f: f.place, lambda f: f.folder):
            cuts = [i for i in range(lo + 1, hi) if key(files[i]) != key(files[i - 1])]
            if cuts:
                at_ = bisect_left(cuts, mid)
                mid = min(cuts[max(0, at_ - 1):at_ + 1], key=lambda i: abs(i - mid))
                break
        axis = max(range(3), key=lambda q: max(p[q] for p in pts) - min(p[q] for p in pts))
        pts = sorted(pts, key=lambda p: p[axis])
        split(lo, mid, pts[:mid - lo]); split(mid, hi, pts[mid - lo:])
    split(0, n, points)
    return files


def settle(ball, f):
    """A point for one more file, next to its folder or its place."""
    near = next((o for o in ball.files if o.folder == f.folder), None) or next((o for o in ball.files if o.place == f.place), ball.files[0])
    x, y, z = near.p
    f.p = unit(x + .035, y + .03, z - .02)


def copy(f):
    """The same file without its links, to work something out on another thread."""
    return File(f.path, f.name, f.folder, f.place, f.color, f.size, f.when, f.here, f.made)


def look(where=None, stop=lambda: None):
    """Every file in his places, one list for each place."""
    where = where or places()
    keys = {os.path.normcase(w) for _, w, _ in where}
    return [g for g in (walk(n, w, c, keys - {os.path.normcase(w)}, stop) for n, w, c in where) if g]


def scan(before=None, where=None, found=None):
    """Looks through the folders and returns a Ball, or None if there are no files. Takes a few seconds: run it on a thread."""
    where = where or places()
    groups = look(where)
    if found is not None:    # all of them, for questions about files that aren't on the ball
        found.extend(f for g in groups for f in g)
    files = share(groups)
    if not files:
        return None
    old = {f.path: f for f in before.files} if before else {}
    if before and {(f.path, f.when) for f in files} == {(f.path, f.when) for f in before.files}:
        return before
    files = spread(files, {k: f.p for k, f in old.items()})
    links = connect(files) + web(files)
    mids = []
    for name, _, col in where:
        g = [f.p for f in files if f.place == name]
        if g:
            mids.append((name, col, unit(*(sum(p[q] for p in g) for q in range(3)))))
    return Ball(files, links, mids)


# ---- turning the ball
START = (1.0, 0.0, 0.0, 0.0, .94, -.34, 0.0, .34, .94)


def turn(m, x, y, z, angle):
    """m turned by angle around the axis (x, y, z)."""
    s, c = math.sin(angle), math.cos(angle)
    k = 1 - c
    r = (c + x * x * k, x * y * k - z * s, x * z * k + y * s, x * y * k + z * s, c + y * y * k, y * z * k - x * s, x * z * k - y * s, y * z * k + x * s, c + z * z * k)
    return tuple(r[i * 3] * m[j] + r[i * 3 + 1] * m[3 + j] + r[i * 3 + 2] * m[6 + j] for i in range(3) for j in range(3))


def at(m, p):
    x, y, z = p
    return m[0] * x + m[1] * y + m[2] * z, m[3] * x + m[4] * y + m[5] * z, m[6] * x + m[7] * y + m[8] * z


# ---- opening
def can_open(name):
    return os.path.splitext(name)[1].lower() in OPENS


def show(path):
    """Opens the folder with the file marked."""
    if WIN:
        subprocess.Popen(f'explorer /select,"{path}"')
    return WIN


def open_folder(path):
    if not WIN or not os.path.isdir(path):
        return False
    try:
        os.startfile(path)
        return True
    except OSError:
        return False


def open_file(path, in_folder=False):
    """What happened, for Bebop to write down: "opened", "shown", "gone" or "no"."""
    if not os.path.exists(path):
        return "gone"
    if not WIN:
        return "no"
    try:
        if not in_folder and can_open(path):
            os.startfile(path)
            return "opened"
    except OSError:
        pass    # no program for it
    return "shown" if show(path) else "no"
