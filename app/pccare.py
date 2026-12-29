"""PC care and small Windows things for the abilities: exact volume and brightness, how the PC is doing, programs that start with Windows,
old temporary files, which programs the user used, one picture from the webcam and the text he copied. Nothing here runs without him asking,
except the count of used programs, which he can switch off on the Abilities page."""
import base64
import ctypes
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from datetime import date, timedelta
from pathlib import Path

import psutil

WIN = sys.platform == "win32"
HERE = Path(__file__).parent
QUIET = 0x08000000 if WIN else 0
OLD = 7 * 86400    # temporary files younger than a week are left alone
NAMES = {"chrome": "Google Chrome", "msedge": "Microsoft Edge", "explorer": "File Explorer", "steamwebhelper": "Steam", "steam": "Steam", "discord": "Discord", "claude": "Claude", "applemusic": "Apple Music",
         "bionic": "Bio" "nic", "lm studio": "LM Studio", "code": "VS Code", "whatsapp.root": "WhatsApp", "gamedevtycoon": "Game Dev Tycoon", "bloonstd6": "Bloons TD 6", "plagueincevolved": "Plague Inc", "applicationframehost": "a Windows app"}
SYSTEM = {"system idle process", "system", "registry", "memcompression", "memory compression", "svchost", "dwm", "csrss", "lsass", "services", "wininit", "winlogon", "audiodg", "fontdrvhost", "secure system", "interrupts"}


def nice(exe):
    exe = re.sub(r"\.exe$", "", exe, flags=re.I)
    return NAMES.get(exe.lower()) or " ".join(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", exe.replace("_", " ").replace("-", " ")).split()).title() if exe.islower() or exe.lower() in NAMES else exe


# ---------------------------------------------------------------- volume and brightness

def set_volume(n):
    """Sets the PC's volume to n percent. Returns what it really is now, or None."""
    if not WIN:
        return None
    try:
        import comtypes
        from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
        from ctypes import POINTER, c_float, c_uint, c_ulong, c_void_p
        skip = lambda name: COMMETHOD([], HRESULT, name)    # not used, but every method keeps its place

        class Volume(IUnknown):
            _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
            _methods_ = [skip(x) for x in ("RegisterControlChangeNotify", "UnregisterControlChangeNotify", "GetChannelCount", "SetMasterVolumeLevel")] + [
                COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float, "level"), (["in"], c_void_p, "who")), skip("GetMasterVolumeLevel"),
                COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["in"], POINTER(c_float), "level"))]

        class Device(IUnknown):
            _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
            _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], c_ulong, "how"), (["in"], c_void_p, "params"), (["in"], POINTER(c_void_p), "out"))]

        class Devices(IUnknown):
            _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
            _methods_ = [skip("EnumAudioEndpoints"), COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_uint, "flow"), (["in"], c_uint, "role"), (["in"], POINTER(POINTER(Device)), "out"))]
        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        device, raw, now = POINTER(Device)(), c_void_p(), c_float()
        comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), Devices).GetDefaultAudioEndpoint(0, 1, ctypes.byref(device))
        device.Activate(ctypes.byref(Volume._iid_), 23, None, ctypes.byref(raw))
        volume = ctypes.cast(raw, POINTER(Volume))
        volume.SetMasterVolumeLevelScalar(max(0, min(100, n)) / 100, None)
        volume.GetMasterVolumeLevelScalar(ctypes.byref(now))
        return round(now.value * 100)
    except Exception:
        return None


def set_brightness(n):
    """Sets every monitor that allows it, over its cable (DDC/CI). Returns (how many worked, how many there are)."""
    if not WIN:
        return 0, 0

    class Monitor(ctypes.Structure):
        _fields_ = [("handle", wintypes.HANDLE), ("name", wintypes.WCHAR * 128)]
    user, video, handles = ctypes.WinDLL("user32"), ctypes.WinDLL("dxva2"), []
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ssize_t)
    user.EnumDisplayMonitors(None, None, kind(lambda h, *_: handles.append(h) or True), ctypes.c_ssize_t(0))
    worked = 0
    for h in handles:
        count = wintypes.DWORD()
        if not video.GetNumberOfPhysicalMonitorsFromHMONITOR(ctypes.c_void_p(h), ctypes.byref(count)) or not count.value:
            continue
        found = (Monitor * count.value)()
        if not video.GetPhysicalMonitorsFromHMONITOR(ctypes.c_void_p(h), count, found):
            continue
        for m in found:
            low, now, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
            if video.GetMonitorBrightness(ctypes.c_void_p(m.handle), ctypes.byref(low), ctypes.byref(now), ctypes.byref(high)) and high.value > low.value:
                worked += bool(video.SetMonitorBrightness(ctypes.c_void_p(m.handle), wintypes.DWORD(round(low.value + (high.value - low.value) * n / 100))))
        video.DestroyPhysicalMonitors(count, found)
    return worked, len(handles)


def volume(n):
    now = set_volume(n)
    return "I couldn't change the volume." if now is None else f"Volume is at {now}%."


def brightness(n):
    worked, all_ = set_brightness(n)
    return f"Brightness is at {n}%" + ("." if worked == all_ else f" on {worked} of your {all_} monitors. The other one doesn't let me.") if worked else "Your monitors don't let me change their brightness. DDC/CI may be off in the monitor's own menu."


# ---------------------------------------------------------------- how the PC is doing

def busiest(by="ram", most=3):
    """[(program, percent)] that use the most memory or processor. All windows of a program count together."""
    use, procs = {}, []
    for p in psutil.process_iter(["name"]):
        try:
            if by == "cpu":
                p.cpu_percent()
            procs.append(p)
        except psutil.Error:
            pass
    if by == "cpu":
        time.sleep(1)
    for p in procs:
        try:
            name = p.info["name"] or ""
            if p.pid and name.lower().removesuffix(".exe") not in SYSTEM:
                n = p.cpu_percent() / (psutil.cpu_count() or 1) if by == "cpu" else p.memory_percent()
                use[nice(name)] = use.get(nice(name), 0) + n
        except psutil.Error:
            pass
    return sorted(use.items(), key=lambda u: -u[1])[:most]


def model_memory():
    """Lines for check.txt: how much memory each model server uses, how much of that is really its own, and the settings that decide it. No keys and no paths."""
    out, gb = [], lambda n: f"{(n or 0) / 2**30:.1f} GB"
    for p in psutil.process_iter(["name"]):
        try:
            if not re.search(r"llama|lms|bionic", p.info["name"] or "", re.I):
                continue
            m, line = p.memory_info(), p.cmdline()
            if m.rss < 300 * 2**20:
                continue
            said = [f"{a} {b}" if not b.startswith("-") else a for a, b in zip(line, [*line[1:], "-"])
                    if re.fullmatch(r"-c|--ctx-size|-np|--parallel|-ngl|--n-gpu-layers|--mlock|--no-mmap|--cache-ram|-cram|--ctx-checkpoints|--swa-full|--no-kv-offload|-ub|-b", a)]
            model = next((b.replace("\\", "/").rsplit("/", 1)[-1] for a, b in zip(line, line[1:]) if a in ("-m", "--model")), "")
            out.append(f"model memory: {p.info['name']} uses {gb(m.rss)}, its own {gb(getattr(m, 'private', 0))}, {model} {' '.join(said)}".rstrip())
        except (psutil.Error, OSError):
            pass
    return out or ["model memory: no model server found"]


def ram():
    """How full the PC's memory is, and what fills it."""
    m = psutil.virtual_memory()
    return f"Your PC's memory is {m.percent:.0f}% full, with {m.available / 2**30:.0f} of {m.total / 2**30:.0f} GB free. {top('ram')}"


def on_processor():
    """The name of the local model if the model program runs it on the processor instead of the graphics card, or "". On 28 December 2026 that made one answer take 30 seconds."""
    for p in psutil.process_iter(["name"]):
        try:
            if "llama" not in (p.info["name"] or "").lower():
                continue
            line = p.cmdline()
            for a, b in zip(line, line[1:]):
                if a in ("-ngl", "--n-gpu-layers", "--gpu-layers") and b == "0":
                    return next((d.replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".gguf") for c, d in zip(line, line[1:]) if c in ("-m", "--model")), "the model")
        except (psutil.Error, OSError):
            pass
    return ""


def top(by):
    rows = [(n, v) for n, v in busiest(by) if v >= .5]
    what = "processor" if by == "cpu" else "memory"
    return f"Using the most {what}: " + ", ".join(f"{n} {v:.0f}%" for n, v in rows) + "." if rows else f"Nothing uses much of your {what} right now."


def status(temps=()):
    ram, disks = psutil.virtual_memory(), []
    for part in psutil.disk_partitions(all=False):
        try:
            if "cdrom" not in part.opts and part.fstype:
                u = psutil.disk_usage(part.mountpoint)
                disks.append((part.device.rstrip("\\"), u.free / 1e9, u.percent))
        except OSError:
            pass
    cpu = psutil.cpu_percent(1)
    full = [d for d in disks if d[2] >= 90]
    mood = "Your PC is working hard" if cpu > 85 or ram.percent > 90 else "Your PC is doing fine"
    said = f"{mood}. Processor {cpu:.0f}%, memory {ram.percent:.0f}%"
    said += "".join(f", {n} {t:.0f} degrees" for n, t in temps) + ". " + ", ".join(f"{d} has {free:.0f} GB free" for d, free, _ in disks[:4]) + "."
    return said + (f" {full[0][0]} is almost full." if full else "") + " " + top("ram")


# ---------------------------------------------------------------- programs that start with Windows

RUN, STATE = r"Software\Microsoft\Windows\CurrentVersion\Run", r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"


def startup():
    """[{name, on, mine, key}] of what starts with Windows. mine: The user's own list, which can be changed without an administrator."""
    if not WIN:
        return []
    import winreg
    out = []

    def values(root, path, view=0):
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ | view) as k:
                return [winreg.EnumValue(k, i) for i in range(winreg.QueryInfoKey(k)[1])]
        except OSError:
            return []
    for root, view, state in ((winreg.HKEY_CURRENT_USER, 0, "Run"), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, "Run"), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, "Run32")):
        marks = {n: v for n, v, _ in values(root, STATE + "\\" + state, winreg.KEY_WOW64_64KEY)}
        for name, _, _ in values(root, RUN, view):
            mark = marks.get(name)
            if name and not any(o["key"] == name for o in out):
                out.append({"name": name, "key": name, "where": "Run", "mine": root == winreg.HKEY_CURRENT_USER, "on": not (isinstance(mark, bytes) and mark and mark[0] & 1)})
    folder = Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup"
    marks = {n: v for n, v, _ in values(winreg.HKEY_CURRENT_USER, STATE + r"\StartupFolder")}
    for f in folder.glob("*") if folder.is_dir() else []:
        if f.suffix.lower() != ".ini":
            mark = marks.get(f.name)
            out.append({"name": f.stem, "key": f.name, "where": "StartupFolder", "mine": True, "on": not (isinstance(mark, bytes) and mark and mark[0] & 1)})
    return out


def startup_said(rows):
    on, off = [r["name"] for r in rows if r["on"]], [r["name"] for r in rows if not r["on"]]
    if not rows:
        return "I found nothing that starts with Windows."
    return (f"{'One program starts' if len(on) == 1 else f'{len(on)} programs start'} with Windows: {', '.join(on[:12])}." if on else "Nothing starts with Windows.") + (f" Switched off: {', '.join(off[:8])}." if off else "")


def find_startup(name, rows):
    want = re.sub(r"\W", "", name.lower())
    return next((r for r in rows if want and (want in re.sub(r"\W", "", r["name"].lower()) or re.sub(r"\W", "", r["name"].lower()) in want)), None)


def set_startup(row, on):
    """The same switch as in Task Manager. The program itself stays, so this can be turned back."""
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, STATE + "\\" + row["where"], 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, row["key"], 0, winreg.REG_BINARY, bytes([2 if on else 3]) + bytes(11))


# ---------------------------------------------------------------- old temporary files

def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)    # 0x400: Windows' own kinds of links


def old_temp(folder=None, now=None):
    """[(path, size)] of files in the user's temporary folder that nobody changed for a week. Links are never followed, so nothing outside it can be in the list."""
    folder, now, out = Path(folder or tempfile.gettempdir()), now or time.time(), []
    if WIN and "temp" not in folder.name.lower() and "tmp" not in folder.name.lower():
        return []    # a strange setting: better not touch it

    def look(where):
        try:
            items = list(os.scandir(where))
        except OSError:
            return
        for item in items:
            try:
                info = os.lstat(item.path)    # not item.stat(): on Windows that can be old
            except OSError:
                continue
            if is_link(info) or item.name.startswith("_MEI"):    # _MEI: a program that runs from there right now
                continue
            if stat.S_ISDIR(info.st_mode):
                look(item.path)
            elif stat.S_ISREG(info.st_mode) and max(info.st_mtime, info.st_ctime) < now - OLD:
                out.append((item.path, info.st_size))
    look(folder)
    return out


def size(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB" if n >= 1e6 else f"{n / 1e3:.0f} KB"


def clear(files, stopped=lambda: False):
    """Deletes these files. Ones that a program still has open stay. Returns (how many, how much)."""
    n = freed = 0
    for path, much in files:
        if stopped():
            break
        try:
            os.remove(path)
            n, freed = n + 1, freed + much
        except OSError:
            pass
    return n, freed


# ---------------------------------------------------------------- which programs he used

class Usage:
    """Seconds each program was in front, for each day. Only program names, never window titles, and only on this PC. 60 days are kept."""

    def __init__(self, file):
        self.file, self.days, self.at, self.saved = Path(file), {}, None, time.time()
        try:
            got = json.loads(self.file.read_text(encoding="utf-8"))
            self.days = {d: {str(k): int(v) for k, v in apps.items()} for d, apps in got.items()}
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    @staticmethod
    def idle():
        """Seconds since he last touched the mouse or the keyboard."""
        class Last(ctypes.Structure):
            _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]
        last = Last(ctypes.sizeof(Last))
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last))
        return ((ctypes.windll.kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000

    @staticmethod
    def front():
        user, pid = ctypes.windll.user32, wintypes.DWORD()
        user.GetForegroundWindow.restype = ctypes.c_void_p
        hwnd = user.GetForegroundWindow()
        if not hwnd:
            return ""
        user.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        try:
            return psutil.Process(pid.value).name()
        except (psutil.Error, ValueError):
            return ""

    def look(self, app=None, idle=None, now=None):
        """Called every few seconds."""
        if app is None and not WIN:
            return
        now = now or time.time()
        since, self.at = now - (self.at or now), now
        try:
            if not 0 < since < 30 or (self.idle() if idle is None else idle) > 300:    # away, or the PC was asleep
                return
            app = nice(app or self.front())
        except (OSError, AttributeError):
            return
        if app and app.lower() not in ("lock app", "lockapp"):
            day = self.days.setdefault(date.today().isoformat(), {})
            day[app] = day.get(app, 0) + round(since)
        if now - self.saved > 60:
            self.save()

    def save(self):
        self.saved = time.time()
        for d in sorted(self.days)[:-60]:
            del self.days[d]
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.days, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.file)
        except OSError:
            pass

    def total(self, period="today"):
        """[(program, seconds)] of today, yesterday or the last 7 days, most used first."""
        back = {"today": (0,), "yesterday": (1,)}.get(period, range(7))
        out = {}
        for d in back:
            for app, s in self.days.get((date.today() - timedelta(days=d)).isoformat(), {}).items():
                out[app] = out.get(app, 0) + s
        return sorted(out.items(), key=lambda a: -a[1])

    def said(self, app="", period="today"):
        rows, label = self.total(period), "in the last 7 days" if period == "this week" else period
        if app:
            want = re.sub(r"\W|^the ", "", app.lower())
            hit = [(n, s) for n, s in rows if want and (want in re.sub(r"\W", "", n.lower()) or re.sub(r"\W", "", n.lower()) in want)]
            return f"You used {hit[0][0]} for {long(sum(s for _, s in hit))} {label}." if hit else f"I didn't see you use {app} {label}. I only count while I'm open."
        if not rows:
            return f"I have nothing counted for {label}."
        return f"{long(sum(s for _, s in rows))} on the PC {label}. Most used: " + ", ".join(f"{n} {long(s)}" for n, s in rows[:4]) + "."


def long(s):
    h, m = divmod(round(s / 60), 60)
    return (f"{h} h {m} min" if m else f"{h} h") if h else f"{m} min" if m else "less than a minute"


# ---------------------------------------------------------------- the webcam

LOOK = r"""
import base64, sys, time, cv2
cam = None
for way in ((cv2.CAP_MSMF, cv2.CAP_DSHOW) if sys.platform == "win32" else (cv2.CAP_ANY,)):
    cam = cv2.VideoCapture(0, way)
    if cam.isOpened():
        break
frame, end = None, time.time() + 6
got = 0
while cam and cam.isOpened() and time.time() < end and got < 12:
    ok, now = cam.read()
    if ok:
        frame, got = now, got + 1
if cam:
    cam.release()
if frame is None:
    sys.exit(3)
h, w = frame.shape[:2]
k = min(1, 960 / max(h, w))
sys.stdout.write(base64.b64encode(cv2.imencode(".jpg", cv2.resize(frame, (int(w * k), int(h * k))), [1, 85])[1].tobytes()).decode())
"""
EYES = HERE / "hand test" / "env" / "Scripts" / "python.exe"    # hand control's own Python, which has the camera part


def snapshot():
    """One picture from the webcam as a data address, or "" if there's no camera or another program has it. It is never saved. The first pictures are dark, so it takes the twelfth."""
    if not EYES.is_file():
        return ""
    try:
        got = subprocess.run([str(EYES), "-I", "-c", LOOK], capture_output=True, stdin=subprocess.DEVNULL, timeout=25, creationflags=QUIET)
        raw = got.stdout.decode("ascii", "ignore").strip()
        base64.b64decode(raw, validate=True)
        return "data:image/jpeg;base64," + raw if got.returncode == 0 and raw else ""
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
