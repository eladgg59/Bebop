"""The user's own shortcut buttons: each has a name, a color and a list of steps, such as close Discord, open Steam, open a website, or anything he could say to Bebop.

This file keeps them (shortcuts.json), understands sentences about them, carries out their steps, and has the window where he makes and changes one.
Hud is built on the class Shortcuts. The buttons themselves are drawn by the panel "commands" in bebop_hud.py.
A program is closed the way its X does it, so it can still ask about unsaved work. Nothing here forces a window to close."""
import json
import os
import re
import threading
import urllib.parse
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QCompleter, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

import abilities as A
import actions
import games
import hands
import pc as pclib
import pccare

FILE = Path(__file__).parent / "shortcuts.json"
KINDS = ("open", "path", "close", "site", "say")
MOST, STEPS = 60, 20
# the buttons that were always there. He can change these too
FIRST = [("Apple Music", "open apple music"), ("Discord", "open discord"), ("Steam", "open steam"), ("YouTube", "open youtube"),
         ("Downloads", "open downloads"), ("Task Manager", "open task manager"), ("Screenshot", "take a screenshot"), ("Lock PC", "lock the pc")]
# the background parts of these are never ended: Windows needs them, or Bebop and the Discord bots run in them
NEVER = pccare.SYSTEM | {"explorer", "python", "pythonw", "applicationframehost", "shellexperiencehost", "searchhost", "startmenuexperiencehost", "textinputhost", "taskmgr"}
NOT_LISTED = re.compile(r"a windows app|pythonw?|search ?host|shell ?(?:experience ?)?host|credential ?ui ?broker|werfault|snipping ?tool|msiexec|explorer", re.I)


# ---------------------------------------------------------------- keeping them

def good(s):
    """One shortcut from the file, cleaned up, or None."""
    if not isinstance(s, dict) or not str(s.get("name") or "").strip() or not isinstance(s.get("steps"), list):
        return None
    steps = [{"do": x["do"], "what": str(x["what"]).strip(), **({"all": True} if x.get("all") is True and x["do"] == "close" else {})}
             for x in s["steps"] if isinstance(x, dict) and x.get("do") in KINDS and str(x.get("what") or "").strip()]
    color, at = s.get("color"), s.get("at")
    own = isinstance(at, list) and len(at) == 2 and all(type(n) is int and 0 <= n < 200 for n in at)    # the place he dragged it to: column, row
    return {"name": str(s["name"]).strip(), "color": color if isinstance(color, int) and 0 <= color < 6 else None, "steps": steps[:STEPS], **({"at": at} if own else {})} if steps else None


def load():
    try:
        got = json.loads(FILE.read_text(encoding="utf-8"))
        return [s for s in map(good, got) if s][:MOST]
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError):
        try:    # keep the broken file, so nothing is lost
            os.replace(FILE, FILE.with_suffix(".broken.json"))
        except OSError:
            pass
    return [{"name": n, "color": None, "steps": [{"do": "say", "what": what}]} for n, what in FIRST]


def save(rows):
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, FILE)


def arrange(rows, cols):
    """{(column, row): shortcut}. Each one he dragged is in its own place, the others fill the first free places in their order."""
    cells = {}
    for s in rows:
        at = tuple(s.get("at") or ())
        if at and at[0] < cols and at not in cells:
            cells[at] = s
    n, placed = 0, {id(s) for s in cells.values()}
    for s in rows:
        if id(s) not in placed:
            while (n % cols, n // cols) in cells:
                n += 1
            cells[n % cols, n // cols] = s
    return cells


def bare(url):
    return re.sub(r"^https?://(?:www\.)?|/+$", "", url.lower())


def told(step):
    """A step in words."""
    what = step["what"]
    if step["do"] == "site":
        what = site_name(what)
    elif step["do"] == "path" or step["do"] == "open" and is_file(what):
        what = file_name(what)
    return {"close": "close ", "say": ""}.get(step["do"], "open ") + what


def site_name(what):
    """A website in a few words. Nobody wants to hear a whole address."""
    url = address(what)
    name = actions.site_of(what) or next((n for n in (*actions.SITES, "apple music") if url and urllib.parse.urlsplit(url).netloc.lower().removeprefix("www.") == bare(actions.site_url(n))), "")
    return actions.nice(name) if name else urllib.parse.urlsplit(url).netloc.removeprefix("www.") or what


def place(what):
    """A path the way Windows needs it. "Copy as path" puts quotes around it, and a browser writes file:///."""
    what = what.strip().strip("\"'“”„‘’\u202a\u202c").strip()    # Windows' own file window hides a mark in front of a path that is copied there
    if re.match(r"file:///?", what, re.I):
        what = urllib.parse.unquote(re.sub(r"^file:/+(?=[A-Za-z]:)|^file:(?=//[^/])|^file://(?=/)", "", what, flags=re.I))
    what = os.path.expanduser(os.path.expandvars(what))
    if re.fullmatch(r"[A-Za-z]:", what):
        what += "\\"
    return what.replace("/", "\\") if re.match(r"[A-Za-z]:|\\\\|//", what) else what


def file_name(what):
    """What to call a file or folder: "D:\\Films" is Films, "D:\\" stays."""
    parts = [x for x in re.split(r"[\\/]+", place(what)) if x]
    return parts[-1] if len(parts) > 1 else place(what)


def describe(s):
    line = ", then ".join(map(told, s["steps"]))
    return line[:1].upper() + line[1:]


def is_file(what):
    return bool(re.match(r"[A-Za-z]:[\\/]|\\\\|/", what))


def address(what):
    """What he typed as a web address: "youtube" is YouTube's, "netflix" gets .com, and "" if it can't be one."""
    what = what.strip()
    if actions.site_of(what):
        return actions.site_url(actions.site_of(what))
    if re.match(r"[a-z][a-z0-9+.-]*:(?!\d)", what, re.I) and not re.match(r"https?://\S+$", what, re.I):
        return ""    # only web pages, no "file:" or "javascript:"
    if re.fullmatch(r"[a-z0-9-]{2,}", what, re.I):
        what += ".com"
    if not re.match(r"https?://", what, re.I):
        what = "https://" + what
    return what if re.fullmatch(r"https?://[^\s/?#]+(?:\.[^\s/?#]+|:\d+)(?:[/?#]\S*)?", what, re.I) else ""


# ---------------------------------------------------------------- understanding him

WORD = r"(?:short ?cuts?|(?:quick |shortcut )?buttons?)"
NEW = re.compile(r"(?:make|create|add|set up|give me)(?: me)? (?:a |an |another )?(?:new )?(?:custom )?(?:short ?cut|shortcut button|button)(?: (?:called|named|for) [\"'“]?(.{2,40}?)[\"'”]?)?(?:(?:,| that| which| to|:)\s*(?:it )?(.+))?", re.I)
CHANGE = re.compile(rf"(edit|change|delete|remove) (?:the |my )?(?:{WORD} (?:called |named )?(.+)|(.+?) {WORD})", re.I)
LIST = re.compile(r"(?:what(?:'s| are)|list|tell me|read)(?: me)? (?:all )?(?:my |the )?(?:short ?cuts|(?:quick |shortcut )buttons)(?: do i have| are there)?|(?:what|which) (?:short ?cuts|buttons) do i have", re.I)
RUN = re.compile(rf"(?:run|press|activate|do) (?:the |my )?(.+?)(?: {WORD})?|(?:click|hit|tap|push|start|launch|open|use) (?:on )?(?:the |my )?(.+?) {WORD}", re.I)


def same(name):
    return A.same(re.sub(r"[^\w' ]", " ", name))


def find(rows, name):
    want = same(name)
    return next((s for s in rows if want and same(s["name"]) == want), None)


def step_of(text):
    """"closes chrome" as a step: what a program or a website is goes there, anything else is said to Bebop."""
    m = re.fullmatch(r"(?:it )?opens? (?:the |my )?(?:folder |file )?(.+)", text.strip(" ,"), re.I)
    if m and is_file(place(m[1])):
        return {"do": "path", "what": place(m[1])}
    text = re.sub(r"^(?:it )?(open|close|play|start|launch|quit|visit|set|turn|mute|put|show|take|lock|go)(?:e?s) ", r"\1 ", text.strip(" .,"), flags=re.I)
    m = re.fullmatch(r"(open|launch|start|visit|go to|close|quit|exit) (?:the |my |up )?(.+)", text, re.I)
    if not m:
        return {"do": "say", "what": text}
    does, what = m[1].lower(), re.sub(r" (?:app|program|website|site)$", "", m[2])
    if does in ("close", "quit", "exit"):
        return {"do": "close", "what": what}
    if actions.site_of(what) or actions.web_address("open " + what):
        return {"do": "site", "what": what}
    return {"do": "open", "what": what}


def wants(line, rows):
    """(what, details) if this is about his shortcuts, otherwise None. Only whole sentences count."""
    keep = A.said(line)
    m = NEW.fullmatch(keep)
    if m and not re.search(r"\bdesktop\b|\bkeyboard\b", keep, re.I):
        parts = re.split(r"\s*,\s*(?:and |then )*|\s+and then\s+|\s+then\s+|\s+and\s+(?=(?:it )?(?:opens?|closes?|plays?|starts?|launch|quits?|sets?|turns?|mutes?|puts?|locks?|shows?|takes?|goes)\b)", m[2] or "", flags=re.I)
        return "new", ((m[1] or "").strip(), [step_of(p) for p in parts if p.strip()][:STEPS])
    m = CHANGE.fullmatch(keep)
    if m:
        s = find(rows, m[2] or m[3])
        return ("edit" if m[1].lower() in ("edit", "change") else "drop", s) if s else None
    if LIST.fullmatch(keep):
        return "list", None
    s = find(rows, keep)
    if s and (len(s["steps"]) > 1 or s["steps"][0]["do"] != "say") and not A.NOT_ROUTINE.fullmatch(same(keep)):    # just its name
        return "run", s
    m = RUN.fullmatch(keep)
    s = m and find(rows, m[1] or m[2])
    return ("run", s) if s else None


# ---------------------------------------------------------------- the steps, on the task's own thread

def squash(s):
    return re.sub(r"[\W_]+", "", s.lower())


def is_program(exe, what):
    """Is this running program the one he means? Exact, since a page about Discord must not count as Discord."""
    stem = re.sub(r"(?:\.root)?\.exe$", "", exe.lower())
    return bool(stem) and squash(what) in (squash(stem), squash(pccare.nice(exe))) or squash(stem) == squash(hands.Task.app_name(what))


def windows_of(wins, what):
    """The open windows of a program. Some are called differently from their file, and then the end of the title tells: "main.py - Visual Studio Code"."""
    return [w for w in wins if is_program(w["app"], what)] or \
           [w for w in wins if w["app"] not in pclib.BROWSERS and squash(re.split(r"\s+[-–—|]\s+", w["title"])[-1]) == squash(what)]


def behind(task, what, exes):
    """Process ids of what is still running of a program. Never Bebop, the bots or a part of Windows."""
    out = []
    for p in pclib.psutil.process_iter(["name"]):
        exe = (p.info["name"] or "").lower()
        if p.pid != os.getpid() and re.sub(r"\.exe$", "", exe) not in NEVER and (exe in exes or is_program(exe, what)):
            out.append(p.pid)
    return out


def close(task, steps):
    """Closes several programs at once. Returns (what was closed, what went wrong)."""
    done, wrong, wins, open_now = [], [], task.pc.windows(), []
    task.ui.step("Closing " + ", ".join(s["what"] for s in steps)[:60])
    for s in steps:
        mine = windows_of(wins, s["what"])
        if any(w["app"] in hands.KEEP_OPEN for w in mine):
            try:
                task.allow(f"Close {s['what']}? Something may be running in it, like a Discord bot.")
            except PermissionError:
                wrong.append(f"I left {s['what']} open.")
                continue
        open_now.append((s, mine, {w["app"] for w in mine}))
    ids = lambda: {w["id"] for w in task.pc.windows()}
    for way in (task.pc.close, task.pc.close_menu):    # some programs listen only to the second one
        here = ids()
        left = [w["id"] for _, mine, _ in open_now for w in mine if w["id"] in here]
        if not left:
            break
        task.check()
        for i in left:
            way(i)
        task.until(lambda: not ids() & set(left), 3)
    here = ids()
    for s, mine, exes in open_now:
        what = s["what"]
        if any(w["id"] in here for w in mine):
            wrong.append(f"{what} is still open. It may be asking you something.")
            continue
        ended = False
        if s.get("all"):
            running = lambda: behind(task, what, exes)
            if mine and running():
                task.until(lambda: not running(), 3)    # it may just need a moment
            if running() and squash(what) == "steam" and actions.WIN:    # Steam has a way of its own to quit
                os.startfile("steam://exit")
                ended = task.until(lambda: not running(), 8)
            elif running() and not windows_of(task.pc.windows(), what):
                task.check()
                try:
                    task.pc.force(running())
                    ended = True
                except OSError:
                    pass
            if running():
                wrong.append(f"{what} is still running in the background.")
                continue
        if mine or ended:
            done.append(what)
    return done, wrong


def open_one(task, s):
    """Opens a program, a file or a page. Returns what went wrong, or ""."""
    what = s["what"]
    if s["do"] == "site":
        url = address(what)
        if not url:
            return f"{what} isn't a web address."
        if urllib.parse.urlsplit(url).netloc.lower() == "music.apple.com" and url.count("/") > 3:    # in the tab that has his music, and not a second one
            return "" if task.music_tab(url) else "Apple Music didn't open."
        name = actions.site_of(what) or next((n for n in (*actions.SITES, "apple music") if bare(url) == bare(actions.site_url(n))), "")
        if name:    # goes to the tab that already has it
            said = task.open_tab(name)
            return said if said.startswith(task.BAD) else ""
        task.ui.step(f"Opening {url[:60]}")
        actions.about("browser")
        ok = webbrowser.open(url)
        task.pause(.5)
        return "" if ok else f"The browser didn't open {what}."
    if s["do"] == "path" or is_file(place(what)):
        what, name = place(what), file_name(what)
        if not os.path.exists(what):
            return f"{name} isn't there any more. I looked for {what}."
        if not actions.WIN:
            return f"I can't open {name} here."
        task.ui.step(f"Opening {name}")
        actions.about("")    # not the browser any more
        os.startfile(what)
        task.pause(.5)
        return ""
    said = task.do_open_app(what)
    return said if said.startswith(task.BAD + ("More than one",)) else ""


def carry_out(task, name, steps):
    """Does some steps of a shortcut in their order. Returns what to say. One that goes wrong doesn't stop the rest."""
    done, wrong, i = {"Closed": [], "Opened": []}, [], 0
    while i < len(steps):
        task.check()
        n = i + 1
        if steps[i]["do"] == "close":
            while n < len(steps) and steps[n]["do"] == "close":
                n += 1
            some, bad = close(task, steps[i:n])
            done["Closed"] += some
            wrong += bad
        else:
            try:
                bad = open_one(task, steps[i])
            except (PermissionError, ValueError) as e:
                bad = task.plain_words("open", f"Not done: {e}")
            except OSError as e:
                bad = f"{told(steps[i])[5:]} didn't open ({e})."
            wrong.append(bad) if bad else done["Opened"].append(told(steps[i])[5:])
        i = n
    parts = [f"{k} {', '.join(v[:-1]) + ' and ' if v[1:] else ''}{v[-1]}." for k, v in done.items() if v]
    said = " ".join([f"{name}: " + " ".join(parts)] * bool(parts) + wrong)
    if not said:
        rest = [s["what"] for s in steps if s["do"] == "close" and not s.get("all") and behind(task, s["what"], set())]
        said = f"{name}: no windows to close." + (f" {rest[0]} only runs in the background now. Tick Fully in this shortcut if I should end that too." if rest else "")
    task.trail.append(("shortcut", said if parts or not wrong else "That didn't work: " + said))
    task.spoken = " ".join([f"{name} is done."] * (bool(parts) or not wrong) + wrong[:2])
    return said


# ---------------------------------------------------------------- the window where he makes one

LABELS = {"open": "Open program", "path": "Open file or folder", "close": "Close program", "site": "Open website", "say": "Tell Bebop"}
HINTS = {"open": "Pick a program or a game, or type its name", "path": "Paste its path, or press Folder or File", "close": "Pick a program, or type its name", "site": "Paste the address, like youtube.com", "say": "Anything you could say, like: volume 40"}


class Pick(QComboBox):
    def wheelEvent(self, e):    # scrolling through the steps must not change them
        e.ignore()


class Row(QWidget):
    """One step."""

    def __init__(self, editor, step):
        super().__init__()
        self.editor, line = editor, QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        self.do, self.what, self.all = Pick(), Pick(), QCheckBox("Fully")
        for k in KINDS:
            self.do.addItem(LABELS[k], k)
        self.do.setCurrentIndex(KINDS.index(step["do"]))
        self.do.setFixedWidth(178)
        self.what.setEditable(True)
        self.what.setInsertPolicy(QComboBox.NoInsert)
        self.what.setMinimumWidth(200)
        self.what.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.what.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.what.completer().setFilterMode(Qt.MatchContains)
        self.all.setChecked(bool(step.get("all")))
        self.all.setToolTip("Also ends what keeps running in the background, like the icon next to the clock.\nOnly after its windows have closed, so it can still ask about unsaved work.")
        self.folder = self.small("Folder", "Pick a folder on this PC", self.pick_folder, 62)
        self.browse = self.small("File", "Pick a file on this PC", self.pick_file, 46)
        line.addWidget(self.do); line.addWidget(self.what, 1); line.addWidget(self.all); line.addWidget(self.folder); line.addWidget(self.browse)
        line.addWidget(self.small("↑", "Earlier", lambda: editor.shift(self, -1)))
        line.addWidget(self.small("↓", "Later", lambda: editor.shift(self, 1)))
        line.addWidget(self.small("×", "Remove this step", lambda: editor.drop(self)))
        self.do.currentIndexChanged.connect(self.changed)
        self.changed()
        self.what.setEditText(step["what"])

    def small(self, label, tip, fn, wide=28):
        b = QPushButton(label, clicked=lambda: fn())
        b.setFixedWidth(wide); b.setToolTip(tip); b.setAutoDefault(False)
        return b

    def changed(self):
        kind, words = self.do.currentData(), self.what.currentText()
        self.what.clear()
        self.what.addItems(self.editor.names.get(kind, []))
        self.what.setEditText(words)
        self.what.lineEdit().setPlaceholderText(HINTS[kind])
        self.all.setVisible(kind == "close")
        self.folder.setVisible(kind == "path")
        self.browse.setVisible(kind in ("open", "path"))

    def start_at(self):
        """Where the window for picking begins: at what is written there now."""
        now = place(self.what.currentText())
        return now if is_file(now) and os.path.exists(now) else ""

    def pick_file(self):
        name, _ = QFileDialog.getOpenFileName(self, "What should it open?", self.start_at())
        if name:
            self.what.setEditText(os.path.normpath(name))

    def pick_folder(self):
        name = QFileDialog.getExistingDirectory(self, "Which folder should it open?", self.start_at())
        if name:
            self.what.setEditText(os.path.normpath(name))

    def step(self):
        kind, what = self.do.currentData(), self.what.currentText().strip()
        if kind == "path" or kind == "open" and is_file(place(what)):    # a path in the wrong kind of step works too
            kind, what = "path", place(what)
        return {"do": kind, "what": what, **({"all": True} if kind == "close" and self.all.isChecked() else {})}


class Editor(QDialog):
    """Makes a new shortcut, or changes one. ui is bebop_hud, shortcut is None for a new one."""

    def __init__(self, hud, ui, shortcut=None, name="", steps=()):
        super().__init__(hud)
        self.hud, self.ui, self.shortcut, self.rows, self.sure, self.gone_ok = hud, ui, shortcut, [], False, None
        self.names = {"open": [], "path": [], "close": [], "site": [actions.nice(s) for s in actions.SITES], "say": []}
        self.color = shortcut["color"] if shortcut else None
        self.setWindowTitle("Change shortcut" if shortcut else "New shortcut")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFont(ui.font(15))
        self.resize(780, 460)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 18, 20, 18); box.setSpacing(10)
        top = QHBoxLayout()
        self.name = QLineEdit(shortcut["name"] if shortcut else name[:1].upper() + name[1:])
        self.name.setMaxLength(24)
        self.name.setPlaceholderText("Its name, like: Optimize")
        top.addWidget(QLabel("Name")); top.addWidget(self.name, 1)
        self.dots = []
        for c in (None, *range(len(ui.ACCENTS))):
            b = QPushButton(clicked=lambda _=False, c=c: self.paint_dots(c))
            b.setFixedSize(26, 26); b.setAutoDefault(False)
            b.setToolTip("The panel's color" if c is None else "")
            self.dots.append((c, b)); top.addWidget(b)
        box.addLayout(top)
        box.addWidget(QLabel("What it does, from top to bottom"))
        inner = QWidget()
        self.list = QVBoxLayout(inner)
        self.list.setContentsMargins(0, 0, 6, 0); self.list.setAlignment(Qt.AlignTop)
        area = QScrollArea()
        area.setWidgetResizable(True); area.setFrameShape(QScrollArea.NoFrame); area.setWidget(inner)
        self.area = area
        box.addWidget(area, 1)
        more = QHBoxLayout()
        for k in KINDS:
            more.addWidget(self.push("+ " + LABELS[k], lambda k=k: self.add({"do": k, "what": ""}, True)))
        box.addLayout(more)
        self.wrong = QLabel("")
        self.wrong.setStyleSheet("color: #ff8fb0")
        self.wrong.setWordWrap(True)
        box.addWidget(self.wrong)
        end = QHBoxLayout()
        if shortcut:
            self.gone = self.push("Delete", self.delete)
            end.addWidget(self.gone)
        end.addStretch(1)
        end.addWidget(self.push("Cancel", self.reject))
        self.done_button = self.push("Save", self.keep)
        self.done_button.setDefault(True)
        end.addWidget(self.done_button)
        box.addLayout(end)
        for s in shortcut["steps"] if shortcut else steps:
            self.add(s)
        self.paint_dots(self.color)
        threading.Thread(target=self.look, args=(hud.usage.total("this week") if A.DATA["usage"] else [],), daemon=True).start()

    def push(self, label, fn):
        b = QPushButton(label, clicked=lambda: fn())
        b.setMinimumHeight(34); b.setAutoDefault(False)
        return b

    def paint_dots(self, chosen):
        self.color = chosen
        for c, b in self.dots:
            b.setStyleSheet(f"border-radius: 13px; border: {3 if c == chosen else 1}px solid {'#ffffff' if c == chosen else '#3a5f78'}; background: {'#123a56' if c is None else self.ui.ACCENTS[c]};")

    def look(self, used):
        """Finds the names for the lists. On a thread, since asking Windows for its programs can take a second."""
        try:
            wins = pclib.PC().windows() if actions.WIN else []
        except (OSError, AttributeError):
            wins = []
        close, seen = [], set()
        for n in [w["title"] if w["app"] == "applicationframehost.exe" else pccare.nice(w["app"]) for w in wins if w["app"]] + [n for n, _ in used]:
            if squash(n) not in seen and not NOT_LISTED.fullmatch(n):    # the open ones first, then what he used this week
                seen.add(squash(n)); close.append(n)
        names = {}
        try:
            for n in [g.name for g in games.installed()] + [p.stem for p in actions.start_menu().values()] + [n for n, _ in actions.store_apps().values()]:
                names.setdefault(n.lower(), n)
        except (OSError, ValueError):
            pass
        found = {"close": close, "open": [names[k] for k in sorted(names)]}
        self.hud.please.emit(lambda: self.fill(found))

    def fill(self, found):
        if self.hud.editor is not self:    # closed in the meantime
            return
        self.names.update(found)
        for r in self.rows:
            if r.do.currentData() in found and not r.what.view().isVisible():
                at = r.what.lineEdit().cursorPosition()
                r.changed()
                r.what.lineEdit().setCursorPosition(at)

    # ---- the steps
    def add(self, step, write=False):
        if len(self.rows) >= STEPS:
            return self.wrong.setText(f"{STEPS} steps is the most.")
        r = Row(self, step)
        self.rows.append(r)
        self.list.addWidget(r)
        if write:
            r.what.setFocus()
            self.wrong.setText("")
            self.list.activate()
            self.area.verticalScrollBar().setValue(self.area.verticalScrollBar().maximum() + r.sizeHint().height())

    def shift(self, row, by):
        i = self.rows.index(row)
        if 0 <= i + by < len(self.rows):
            self.rows.insert(i + by, self.rows.pop(i))
            self.list.removeWidget(row)
            self.list.insertWidget(i + by, row)

    def drop(self, row):
        self.rows.remove(row)
        self.list.removeWidget(row)
        row.hide()
        row.deleteLater()

    # ---- the end
    def problem(self, name, steps):
        """What still has to change before it can be saved, or ""."""
        other = find(self.hud.shortcuts, name)
        if not same(name):
            return "Give it a name first."
        if other and other is not self.shortcut:
            return f"You already have a shortcut called {other['name']}."
        if not steps:
            return "Add at least one step."
        for s in steps:
            if not s["what"]:
                return f"One step is empty: {LABELS[s['do']]}."
            if s["do"] == "site" and not address(s["what"]):
                return f"{s['what']} isn't a web address. Copy it from the top of your browser."
            if s["do"] == "path" and not is_file(s["what"]):
                return f"{s['what']} isn't a whole path. Right click the file or folder in Windows, press Copy as path, and paste it here."
        lost = next((s["what"] for s in steps if s["do"] == "path" and not os.path.exists(s["what"])), None)
        if lost and lost != self.gone_ok:    # it may be on a disk that isn't connected now
            self.gone_ok = lost
            return f"I can't find {lost}. Check it, or press Save again to keep it anyway."
        return ""

    def keep(self):
        name, steps = " ".join(self.name.text().split()), [r.step() for r in self.rows]
        wrong = self.problem(name, steps)
        if wrong:
            return self.wrong.setText(wrong)
        self.hud.keep_shortcut(self.shortcut, {"name": name, "color": self.color, "steps": steps})
        self.accept()

    def delete(self):
        if not self.sure:    # the second click counts
            self.sure = True
            return self.gone.setText("Really delete?")
        self.hud.drop_shortcut(self.shortcut)
        self.accept()


class Shortcuts:
    """The part of the window that has to do with his shortcuts. bebop_hud.Hud is built on this."""

    def shortcuts_ready(self, ui):
        self.shortcuts, self.shortcut_ui, self.editor = load(), ui, None

    def save_shortcuts(self):
        try:
            save(self.shortcuts)
        except OSError:
            self.tell("I couldn't save your shortcuts. Check that this folder isn't read-only.")
        for p in self.all_boxes:
            if p.kind == "commands":
                p.update()

    def edit_shortcut(self, shortcut=None, name="", steps=()):
        """Opens the window for a new one, or for changing one."""
        if self.editor:
            self.editor.raise_()
            return self.editor.activateWindow()
        if not shortcut and len(self.shortcuts) >= MOST:
            return self.tell(f"{MOST} shortcuts is the most. Delete one first.")
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.editor = Editor(self, self.shortcut_ui, shortcut, name, steps)
        self.editor.finished.connect(lambda _: setattr(self, "editor", None))
        self.editor.setModal(True)
        self.editor.show()
        self.editor.raise_()
        self.editor.activateWindow()
        (self.editor.name if not self.editor.name.text() else self.editor).setFocus()

    def keep_shortcut(self, old, new):
        at = next((i for i, s in enumerate(self.shortcuts) if s is old), None)
        if at is None:
            self.shortcuts.append(new)
        else:
            self.shortcuts[at] = {**new, **({"at": old["at"]} if "at" in old else {})}    # it stays where it is
        self.save_shortcuts()
        self.note(f"{'Made' if at is None else 'Changed'} the shortcut {new['name']}")

    def drop_shortcut(self, s):
        self.shortcuts[:] = [x for x in self.shortcuts if x is not s]
        self.save_shortcuts()
        self.note(f"Deleted the shortcut {s['name']}")

    def place_shortcut(self, s, to, cols):
        """Puts a button at (column, row). What was there goes to where this one came from. The others get their place now too, so none of them jumps."""
        cells = arrange(self.shortcuts, cols)
        came = next((at for at, x in cells.items() if x is s), None)
        if came is None or came == to:
            return
        there = cells.pop(to, None)
        del cells[came]
        cells[to] = s
        if there:
            cells[came] = there
        for at, x in cells.items():
            x["at"] = list(at)
        self.save_shortcuts()

    def run_shortcut(self, s):
        """What a click on its button does."""
        steps = s["steps"]
        if len(steps) == 1 and steps[0]["do"] == "say":    # the same as typing it
            self.queue = []
            return self.say(steps[0]["what"], routine=True)
        if self.playing:
            return self.tell(f"I'm in the middle of {self.game_name}. Say stop, and then press it again.")
        self.stop(quiet=True)
        self.ball_steps_back()
        self.queue = []
        for x in steps:    # what needs no words goes together, the rest is said to Bebop one by one
            if x["do"] == "say":
                self.queue.append(x["what"])
            elif self.queue and isinstance(self.queue[-1], tuple):
                self.queue[-1][1].append(x)
            else:
                self.queue.append((s["name"], [x]))
        self.note(f"Shortcut: {s['name']}")
        self.next_step.start()
        self.go_on_routine()

    def shortcut_steps(self, name, steps):
        self.begin(name, lambda task: carry_out(task, name, steps))

    def about_shortcuts(self, line):
        """True if this was about his shortcuts, and is taken care of."""
        ask = wants(line, self.shortcuts)
        if not ask:
            return False
        what, v = ask
        if what == "run":
            self.run_shortcut(v)
        elif what == "new":
            self.edit_shortcut(None, *v)
            self.answer_now("Check it and press Save." if v[1] else "Tell me what it should do, in the window I opened.")
        elif what == "list":
            self.answer_now("Your shortcuts: " + ", ".join(s["name"] for s in self.shortcuts) + "." if self.shortcuts else "You have no shortcuts yet. Press New in the Shortcuts panel.")
        else:
            self.edit_shortcut(v)
            self.answer_now(f"Here's {v['name']}." if what == "edit" else f"Here's {v['name']}. Press Delete there.")
        return True
