"""Looks on GitHub for a newer Bebop and installs it, if the person says yes. "start Bebop.bat" runs this at every start.

It only touches files that belong to Bebop: the ones listed in files.txt. Settings, keys, chats, logs and layouts are never in that list.
A character text, a guide or a sound that somebody changed stays as it is. Before anything is replaced the old files are kept in "update files",
and they come back if something goes wrong, also when the PC was switched off in the middle.
"start Bebop.bat" itself is never replaced, because it is open while this runs. As long as "update files\\running.json" is there, it doesn't start Bebop."""
import ast
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
REPO = "eladgg59/Bebop"
VERSION = f"https://raw.githubusercontent.com/{REPO}/main/version.txt"
ZIP = f"https://codeload.github.com/{REPO}/zip/refs/heads/main"
BIGGEST = 200_000_000
OWN = (".txt", ".wav")    # in app: things people may change themselves
START = "start Bebop.bat"


class Failed(Exception):
    pass


def digest(data):
    """The same for Windows' and other line ends."""
    return hashlib.sha256(data if b"\0" in data[:8000] else data.replace(b"\r\n", b"\n")).hexdigest()


def listed(text):
    """files.txt as {path: digest}. A path that leaves Bebop's folder stops everything."""
    out = {}
    for line in text.splitlines():
        mark, _, name = line.partition("  ")
        p = PurePosixPath(name)
        if not re.fullmatch(r"[0-9a-f]{64}", mark) or p.is_absolute() or ".." in p.parts or re.search(r'[\\:*?"<>|]', name):
            raise Failed("its list of files is wrong")
        out[name] = mark
    if not out:
        raise Failed("its list of files is empty")
    return out


def move(a, b):
    """Puts a in b's place. Virus scanners hold on to new files for a moment, so it tries a few times."""
    for i in range(8):
        try:
            return os.replace(a, b)
        except PermissionError:
            if i == 7:
                raise
            time.sleep(0.25)


def version(text):
    """(number, what's new) of a version.txt."""
    first, _, rest = text.strip().partition("\n")
    if not re.fullmatch(r"\d{1,6}", first.strip()):
        raise Failed("it has no version number")
    return int(first), [x.strip() for x in rest.splitlines() if x.strip()]


def get(url, seconds, most):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Bebop-updater"}), timeout=seconds) as r:
        data = r.read(most + 1)
    if len(data) > most:
        raise Failed("the download is far too big")
    return data


class Updater:
    def __init__(self, root=ROOT, fetch=get, ask=input, say=print):
        self.root, self.fetch, self.ask, self.say = Path(root), fetch, ask, say
        self.work = self.root / "update files"
        self.new, self.old, self.notes = self.work / "new", self.work / "old", self.work / "running.json"
        self.skipped = self.work / "skipped.txt"

    # ---- small things
    def setting(self):
        try:
            text = (self.root / "app" / "my settings.txt").read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            return "ask"
        m = re.search(r"(?im)^\s*updates\s*=\s*(\w+)", text)
        return m[1].lower() if m else "ask"

    def python(self, env):
        p = self.root / env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        return p if p.is_file() else None

    def mine(self, name):
        """May people change this file themselves?"""
        return name.startswith("app/") and name.endswith(OWN)

    # ---- the update
    def run(self):
        if (self.root / ".git").exists() or not (self.root / "files.txt").is_file():
            return 0    # a developer's copy
        if self.notes.is_file():
            self.say("The last update was interrupted, so I'm putting the old version back.")
            try:
                self.back()
            except (OSError, ValueError) as e:
                self.say(f"That didn't work: {e}. Close Bebop and open this file again.")
            return 0
        if self.setting() in ("off", "no", "never"):
            return 0
        try:
            here, _ = version((self.root / "version.txt").read_text(encoding="utf-8"))
            there, news = version(self.fetch(VERSION, 4, 20_000).decode("utf-8"))
        except (OSError, ValueError, Failed, http.client.HTTPException):    # no internet is no reason not to start
            return 0
        if there <= here or self.skipped.is_file() and self.skipped.read_text().strip() == str(there):
            return 0
        self.say(f"\nThere is a new version of Bebop: {there}. You have {here}.")
        for line in news[:12]:
            self.say("  " + re.sub(r"[^\x20-\x7e]", "", line)[:150])
        self.say("\nYour settings, keys, chats and layout stay as they are.")
        try:
            said = self.ask("Install it? Y = yes, N = not now, S = skip this version: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            said = "n"
        if said[:1] == "s":
            self.work.mkdir(exist_ok=True)
            self.skipped.write_text(str(there))
        if said[:1] not in ("y", ""):
            return 0
        try:
            self.say("Downloading...")
            files = self.unpack(self.fetch(ZIP, 60, BIGGEST), here)
            self.say("Installing...")
            self.install(files)
        except (Failed, OSError, ValueError, SyntaxError, subprocess.SubprocessError, zipfile.BadZipFile, http.client.HTTPException, KeyboardInterrupt) as e:
            self.say(f"The update didn't work: {str(e)[:300] or type(e).__name__}.")
            if self.notes.is_file():
                try:
                    self.back()
                    self.say("The old version is back.")
                except OSError as e2:
                    self.say(f"I couldn't put the old version back yet ({e2}). Close Bebop and open this file again, then I try once more.")
            else:
                self.say("Nothing was changed.")
            shutil.rmtree(self.new, ignore_errors=True)
            return 0
        self.say("Done. Starting the new Bebop.")
        return 0

    def unpack(self, data, here):
        """Puts the new version in "update files", and checks all of it before anything else happens."""
        shutil.rmtree(self.new, ignore_errors=True)
        self.new.mkdir(parents=True)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [i for i in z.infolist() if not i.is_dir()]
            tops = {i.filename.split("/")[0] for i in names}
            if len(tops) != 1 or sum(i.file_size for i in names) > BIGGEST:
                raise Failed("the download isn't Bebop")
            top = tops.pop() + "/"
            files = listed(z.read(top + "files.txt").decode("utf-8")) if top + "files.txt" in z.namelist() else {}
            if START in files or not {"version.txt", "update.py", "app/start.bat", "app/bebop_hud.py"} <= set(files):
                raise Failed("the download isn't complete")
            if version(z.read(top + "version.txt").decode("utf-8"))[0] <= here:
                raise Failed("GitHub still gives the old version, so try again in a few minutes")
            for name, mark in files.items():
                try:
                    body = z.read(top + name)
                except KeyError:
                    raise Failed(f"{name} is missing in the download") from None
                if digest(body) != mark:
                    raise Failed(f"{name} came broken")
                if name.endswith(".py"):
                    ast.parse(body)
                to = self.new / name
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes(body)
            (self.new / "files.txt").write_bytes(z.read(top + "files.txt"))
        return files

    def install(self, files):
        before = listed((self.root / "files.txt").read_text(encoding="utf-8"))
        put, gone, kept = [], [], []
        for name in [*files, "files.txt"]:
            now = self.root / name
            have = digest(now.read_bytes()) if now.is_file() else ""
            if have == files.get(name):
                continue
            if have and self.mine(name) and have != before.get(name):
                if files[name] != before.get(name):    # changed by both: the new one goes beside it
                    kept.append(name)
                continue
            put.append(name)
        for name, mark in before.items():
            now = self.root / name
            if name not in files and now.is_file() and (digest(now.read_bytes()) == mark or not self.mine(name)):
                gone.append(name)
        ready = self.packages(files, before)
        shutil.rmtree(self.old, ignore_errors=True)
        for name in put + gone:
            if (self.root / name).is_file():
                to = self.old / name
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(self.root / name, to)
        fresh = [n for n in put if not (self.root / n).is_file()]
        waiting = self.notes.with_suffix(".tmp")
        waiting.write_text(json.dumps({"old": [n for n in put + gone if n not in fresh], "fresh": fresh}), encoding="utf-8")
        move(waiting, self.notes)    # from here on, an interrupted update is taken back
        for name in put:
            to = self.root / name
            to.parent.mkdir(parents=True, exist_ok=True)
            move(self.new / name, to)
        for name in gone:
            (self.root / name).unlink()
        self.try_out()
        self.notes.unlink()    # it counts now
        for mark in ready:
            mark.write_text("ok")
        for name in kept:
            p = self.root / name
            try:
                shutil.copyfile(self.new / name, p.with_name(f"{p.stem} (new){p.suffix}"))
                self.say(f"You changed {p.name}, so I kept yours. The new one is beside it as \"{p.stem} (new){p.suffix}\".")
            except OSError:
                pass
        shutil.rmtree(self.new, ignore_errors=True)

    def packages(self, files, before):
        """Gets the packages the new version needs, before its files are put in place. Without its ready.txt, app\\start.bat gets
        the packages again that belong to the files that are there, so a failed update puts them right too."""
        done = []
        for name, env in (("requirements.txt", "app/env"), ("requirements-voice.txt", "env")):
            py, ready = self.python(env), self.root / env / "ready.txt"
            if not py or not ready.is_file() or name not in files or files[name] == before.get(name):
                continue
            self.say("Getting the parts that the new version needs...")
            ready.unlink()
            if subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(self.new / name)]).returncode:
                raise Failed("a part could not be downloaded")
            done.append(ready)
        return done

    def try_out(self):
        """Does the new version load? Only loading: no window, no microphone."""
        py = self.python("app/env")
        if not py:
            return
        for name in (self.root / "app").glob("__pycache__/*.pyc"):
            name.unlink(missing_ok=True)
        r = subprocess.run([str(py), "-c", "import bebop_hud"], cwd=self.root / "app", stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        if r.returncode:
            raise Failed("the new version doesn't start here: " + (r.stderr.decode(errors="replace").strip().splitlines() or ["no reason given"])[-1])

    def back(self):
        """Puts the old files back. It can be done twice without harm, so it may be interrupted too."""
        what = json.loads(self.notes.read_text(encoding="utf-8"))
        for name in what["old"]:
            to = self.root / name
            to.parent.mkdir(parents=True, exist_ok=True)
            half = to.with_name(to.name + ".old")
            shutil.copy2(self.old / name, half)
            move(half, to)
        for name in what["fresh"]:
            (self.root / name).unlink(missing_ok=True)
        self.notes.unlink()


if __name__ == "__main__":
    sys.exit(Updater().run())
