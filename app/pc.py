"""The hands: everything Bebop does to Windows itself (keys, mouse, windows, screenshots).

This file only knows HOW to do things. Whether he may do them is decided in hands.py.
All positions are real screen pixels.
"""
import base64
import ctypes
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes as w

import psutil

import actions

WIN = sys.platform == "win32"
BROWSERS = ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe", "vivaldi.exe")
VK = {"enter": 13, "tab": 9, "esc": 27, "space": 32, "backspace": 8, "delete": 46, "insert": 45, "home": 36, "end": 35,
      "pageup": 33, "pagedown": 34, "left": 37, "up": 38, "right": 39, "down": 40, "ctrl": 17, "shift": 16, "alt": 18,
      "win": 0x5B, "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE, "slash": 0xBF, "printscreen": 44,
      **{f"f{i}": 111 + i for i in range(1, 13)}, **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
SAME = {"return": "enter", "escape": "esc", "control": "ctrl", "del": "delete", "windows": "win", "super": "win", "cmd": "win",
        "meta": "win", "option": "alt", "spacebar": "space", "pgup": "pageup", "pgdn": "pagedown", "page_up": "pageup",
        "page_down": "pagedown", "arrowleft": "left", "arrowright": "right", "arrowup": "up", "arrowdown": "down"}
EXTENDED = {33, 34, 35, 36, 37, 38, 39, 40, 45, 46, 0x5B}


def key_list(combo):
    """'Ctrl + Shift+T' -> ['ctrl', 'shift', 't']. Raises ValueError for a key that doesn't exist."""
    keys = [k.strip().lower() for k in re.split(r"\s*\+\s*", combo.strip()) if k.strip()]
    keys = [SAME.get(k, k) for k in keys]
    bad = [k for k in keys if k not in VK]
    if bad or not keys:
        raise ValueError(f"unknown key: {', '.join(bad) or combo!r}")
    return keys


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", U)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


class MONITORINFOEX(ctypes.Structure):
    _fields_ = MONITORINFO._fields_ + [("device", w.WCHAR * 32)]


class DISPLAY_DEVICE(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("name", w.WCHAR * 32), ("text", w.WCHAR * 128), ("flags", w.DWORD), ("id", w.WCHAR * 128), ("key", w.WCHAR * 128)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD), ("compression", w.DWORD),
                ("image", w.DWORD), ("xppm", w.LONG), ("yppm", w.LONG), ("used", w.DWORD), ("important", w.DWORD)]


PLAYING = r"""
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-For($op, $kind) { $t = $as.MakeGenericMethod($kind).Invoke($null, @($op)); $null = $t.Wait(5000); $t.Result }
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType = WindowsRuntime]
$m = Wait-For ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
'ok'
foreach ($s in $m.GetSessions()) {
  try {
    $p = Wait-For ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
    (@($s.SourceAppUserModelId, $s.GetPlaybackInfo().PlaybackStatus, $p.Title, $p.Artist) | ForEach-Object { "$_" -replace '\s+', ' ' }) -join "`t"
  } catch {}
}
"""

# Plays, pauses or moves one video or song through Windows' own media controls, and reads back what really happened.
# It gets its values from BEBOP_... variables, so a title can never be read as a command.
MEDIA = PLAYING.split("'ok'")[0] + r"""
$inv = [Globalization.CultureInfo]::InvariantCulture
function State($s) {
  $t = $s.GetTimelineProperties(); $i = $s.GetPlaybackInfo(); $on = "$($i.PlaybackStatus)" -eq 'Playing'
  $rate = if ($i.PlaybackRate) { [double]$i.PlaybackRate } else { 0 }
  $end = $t.EndTime.TotalSeconds; $at = $t.Position.TotalSeconds
  if ($on -and $end -gt 0) {   # Windows only hears about jumps, so the time since then is added
    $age = ([DateTimeOffset]::Now - $t.LastUpdatedTime).TotalSeconds
    if ($age -gt 0 -and $age -lt 86400) { $at += $age * $(if ($rate -gt 0) { $rate } else { 1 }) }
    if ($at -gt $end) { $at = $end }
  }
  @{ on = $on; at = $at; end = $end; rate = $rate }
}
$s = $null
$want = "$env:BEBOP_TITLE"
foreach ($x in $m.GetSessions()) {
  try {
    if ($want) {
      $p = Wait-For ($x.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
      if (("$($p.Title)" -replace '\s+', ' ').Trim() -ceq $want) { $s = $x; break }
    } elseif ("$($x.GetPlaybackInfo().PlaybackStatus)" -eq 'Playing') { $s = $x; break }
  } catch {}
}
if (-not $s) { 'none'; exit }
$do = "$env:BEBOP_DO"; $was = State $s; $target = -1.0; $past = 0
if ($do -eq 'play' -and -not $was.on) { $null = Wait-For ($s.TryPlayAsync()) ([bool]) }
if ($do -eq 'pause' -and $was.on) { $null = Wait-For ($s.TryPauseAsync()) ([bool]) }
if ($do -in 'by', 'to', 'part' -and $was.end -gt 0) {
  $v = [double]::Parse("$env:BEBOP_VALUE", $inv)
  $target = if ($do -eq 'by') { $was.at + $v } elseif ($do -eq 'to') { $v } else { $was.end * $v }
  if ($do -eq 'part' -and $target -gt $was.end - 5) { $target = $was.end - 5 }
  if ($target -lt 0) { $target = 0.0 }
  if ($target -gt $was.end - 1) { $past = 1 } else { $null = Wait-For ($s.TryChangePlaybackPositionAsync([long]($target * 10000000))) ([bool]) }
}
$now = State $s; $good = 0
$near = [Math]::Min(4, [Math]::Max(0.8, [Math]::Abs($target - $was.at) / 2))   # closer to where it should be than to where it was
if (-not $past) {
  foreach ($n in 1..12) {
    $now = State $s
    $good = if ($do -eq 'play') { [int]$now.on } elseif ($do -eq 'pause') { [int](-not $now.on) } elseif ($target -ge 0) { [int]([Math]::Abs($now.at - $target) -lt $near) } else { 1 }
    if ($good) { break }
    Start-Sleep -Milliseconds 150
  }
}
'ok'
(@([int]$was.on, $was.at, $was.end, [int]$now.on, $now.at, $now.rate, $target, $good, $past) | ForEach-Object { ([double]$_).ToString($inv) }) -join "`t"
"""


MAKE_ROOM = None    # tabletfront.py puts something here: Bebop's window on the tablet steps aside for what he does there


class PC:
    """One of these is used by the worker thread that carries out a task."""

    names = set(), -99.0    # the tablet's screen, and when that was read
    page_error = ""    # why the last reading of a window failed

    def __init__(self):
        if not WIN:
            raise OSError("PC control only works on Windows")
        u, g = self.u, self.g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
        P, I = ctypes.c_void_p, ctypes.c_int
        for dll, name, res, args in (
                (u, "SendInput", w.UINT, [w.UINT, P, I]), (u, "GetForegroundWindow", P, []), (u, "SetForegroundWindow", w.BOOL, [P]),
                (u, "ShowWindow", w.BOOL, [P, I]), (u, "IsIconic", w.BOOL, [P]), (u, "IsWindowVisible", w.BOOL, [P]), (u, "IsWindow", w.BOOL, [P]),
                (u, "GetWindowTextW", I, [P, w.LPWSTR, I]), (u, "GetWindowThreadProcessId", w.DWORD, [P, P]),
                (u, "PostMessageW", w.BOOL, [P, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t]), (u, "WindowFromPoint", P, [w.POINT]),
                (u, "GetAncestor", P, [P, w.UINT]), (u, "MonitorFromWindow", P, [P, w.DWORD]), (u, "GetMonitorInfoW", w.BOOL, [P, P]),
                (u, "SetCursorPos", w.BOOL, [I, I]), (u, "GetDC", P, [P]), (u, "ReleaseDC", I, [P, P]), (u, "GetWindow", P, [P, w.UINT]), (u, "GetShellWindow", P, []),
                (g, "CreateCompatibleDC", P, [P]), (g, "CreateCompatibleBitmap", P, [P, I, I]), (g, "SelectObject", P, [P, P]),
                (g, "BitBlt", w.BOOL, [P, I, I, I, I, P, I, I, w.DWORD]), (g, "GetDIBits", I, [P, P, w.UINT, w.UINT, P, P, w.UINT]),
                (g, "DeleteObject", w.BOOL, [P]), (g, "DeleteDC", w.BOOL, [P])):
            fn = getattr(dll, name)
            fn.restype, fn.argtypes = res, args
        self.me, self._uia = os.getpid(), False

    @property
    def uia(self):
        """Reads the real name of a button before he clicks it. Started when first needed, None if it can't."""
        if self._uia is False:
            self._uia = None
            try:
                import comtypes
                import comtypes.client
                try:
                    comtypes.CoInitialize()
                except OSError:
                    pass
                comtypes.client.GetModule("UIAutomationCore.dll")
                from comtypes.gen import UIAutomationClient as lib
                self.point, self.lib = lib.tagPOINT, lib
                self._uia = comtypes.client.CreateObject(lib.CUIAutomation, interface=lib.IUIAutomation)
            except Exception:
                self._uia = None
        return self._uia

    # ---- windows
    def _info(self, hwnd):
        buf = ctypes.create_unicode_buffer(512)
        self.u.GetWindowTextW(hwnd, buf, 512)
        pid = w.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            app = psutil.Process(pid.value).name().lower()
        except (psutil.Error, ValueError):
            app = ""
        return {"id": hwnd, "title": actions.clean_name(buf.value), "app": app, "mine": pid.value == self.me, "pid": pid.value}

    @staticmethod
    def ghost(hwnd):
        """Store apps leave windows behind that Windows calls visible but doesn't show."""
        hidden = ctypes.c_int(0)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(hwnd), 14, ctypes.byref(hidden), 4)
        return bool(hidden.value)

    def helper(self, hwnd):
        """Windows that programs keep for themselves, such as Razer's. They have a title, but the user can't see them and Alt+Tab leaves them out."""
        style = self.u.GetWindowLongW(ctypes.c_void_p(hwnd), -20)
        if style & 0x80 and not style & 0x40000:    # a tool window, not shown in the taskbar
            return True
        r = w.RECT()
        self.u.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
        return not self.u.IsIconic(hwnd) and (r.right - r.left < 8 or r.bottom - r.top < 8)

    def windows(self):
        """Open windows with a title, front to back. Bebop's own windows are left out."""
        found = []
        kind = ctypes.WINFUNCTYPE(w.BOOL, ctypes.c_void_p, ctypes.c_void_p)

        def each(hwnd, _):
            if self.u.IsWindowVisible(hwnd) and not self.ghost(hwnd) and not self.u.GetWindow(hwnd, 4):    # 4 = owner: skips pop-ups of other windows
                i = self._info(hwnd)
                if i["title"] and not i["mine"] and i["title"] not in ("Program Manager", "Windows Input Experience", "RzMonitorForegroundWindow") and not self.helper(hwnd):
                    found.append(i)
            return True
        self.u.EnumWindows(kind(each), 0)
        return found

    def front(self):
        hwnd = self.u.GetForegroundWindow()
        return self._info(hwnd) if hwnd else {"id": 0, "title": "", "app": "", "mine": False}

    def focus(self, hwnd):
        self.stay()
        if self.u.IsIconic(hwnd):
            self.u.ShowWindow(hwnd, 9)
        if self.u.GetForegroundWindow() != hwnd:
            self._send([self._key(0xFF, 0), self._key(0xFF, 2)])    # an unused key: Windows then lets us switch windows
            self.u.SetForegroundWindow(hwnd)
            time.sleep(.25)
        return self.u.GetForegroundWindow() == hwnd

    def close(self, hwnd):
        """Same as clicking the X, so a program can still ask about unsaved work."""
        return bool(self.u.PostMessageW(hwnd, 0x10, 0, 0))

    def close_menu(self, hwnd):
        """The Close in a window's own menu (Alt+Space). Some programs listen only to this one."""
        return bool(self.u.PostMessageW(hwnd, 0x112, 0xF060, 0))

    def running(self, name):
        """Process ids of the programs with this name, also those without a window."""
        want = re.sub(r"[^\w]", "", name.lower())
        return [p.pid for p in psutil.process_iter(["name"]) if len(want) > 2 and p.pid != self.me
                and re.sub(r"[^\w]", "", re.sub(r"(\.root)?\.exe$", "", (p.info["name"] or "").lower())) == want]

    def force(self, pids):
        """Ends programs. Whatever wasn't saved in them is lost."""
        gone = []
        for pid in pids:
            try:
                p = psutil.Process(pid)
                p.terminate()
                gone.append(p)
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied:
                raise OSError("Windows doesn't let me end that program.") from None
        psutil.wait_procs(gone, 4)

    # ---- keyboard and mouse
    def _send(self, items):
        arr = (INPUT * len(items))(*items)
        if self.u.SendInput(len(items), arr, ctypes.sizeof(INPUT)) != len(items):
            raise OSError("Windows blocked it. That window may be running as administrator.")

    @staticmethod
    def _key(vk, flags, scan=0):
        return INPUT(type=1, ki=KEYBDINPUT(vk, scan, flags | (1 if vk in EXTENDED else 0), 0, 0))

    AT = (0, 0.0)    # the window that the keys are meant for, and since when

    def stay(self, hwnd=0):
        """From now on keys only go to this window. On 30 December the user clicked into another window while an address was being typed: it landed in a message of his and was sent. 0 ends it."""
        self.AT = (hwnd, time.time()) if hwnd else (0, 0.0)

    def still_there(self):
        hwnd, at = self.AT
        if hwnd and time.time() - at < 60:
            front = self.u.GetForegroundWindow()
            if front != hwnd and self.u.GetAncestor(front, 3) != hwnd:    # 3: a small window that belongs to it is fine
                raise PermissionError("you went to another window, so I stopped typing.")

    def keys(self, combo):
        self.still_there()
        codes = [VK[k] for k in key_list(combo)]
        try:
            self._send([self._key(c, 0) for c in codes])
        finally:
            self._send([self._key(c, 2) for c in reversed(codes)])

    def type(self, text, stopped=lambda: False):
        for ch in text:
            if stopped():
                return
            self.still_there()
            if ch == "\n":
                self.keys("enter")
            else:
                raw = ch.encode("utf-16-le")
                for i in range(0, len(raw), 2):
                    code = int.from_bytes(raw[i:i + 2], "little")
                    self._send([self._key(0, 4, code), self._key(0, 6, code)])
            time.sleep(.008)

    def room(self, x, y, sure=True):
        """Before he clicks: on the tablet his own window can be in the way. sure: raises if it still is."""
        if MAKE_ROOM and MAKE_ROOM(x, y, x + 1, y + 1) and sure:
            top = self.window_at(x, y)
            if top and self._info(top)["mine"]:
                raise PermissionError("that spot is Bebop's own window.")

    def click(self, x, y, button="left", times=1):
        self.room(x, y)
        self.u.SetCursorPos(x, y)
        time.sleep(.06)
        down, up = (8, 16) if button == "right" else (2, 4)
        for _ in range(times):
            self._send([INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, down, 0, 0)), INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, up, 0, 0))])
            time.sleep(.05)

    def mouse(self):
        """(x, y, is the left button down, or was it pressed since the last time this was asked)."""
        at = w.POINT()
        self.u.GetCursorPos(ctypes.byref(at))
        return at.x, at.y, bool(self.u.GetAsyncKeyState(1) & 0x8001)

    def cursor(self):
        """Where the mouse is."""
        at = w.POINT()
        self.u.GetCursorPos(ctypes.byref(at))
        return at.x, at.y

    def point_at(self, x, y):
        """Moves the mouse without clicking."""
        self.u.SetCursorPos(x, y)

    def pressed(self, *keys):
        """Is one of these keys down right now? "mouse" is any mouse button."""
        codes = [c for k in keys for c in ((1, 2, 4) if k == "mouse" else (VK[k],))]
        return any(self.u.GetAsyncKeyState(c) & 0x8000 for c in codes)

    def hold(self, combo, seconds=.08):
        """Presses keys the way a hand does. Games look at the keyboard once per picture, so a press without any length can get lost."""
        codes = [VK[k] for k in key_list(combo)]
        scan = [self.u.MapVirtualKeyW(c, 0) for c in codes]
        try:
            self._send([self._key(c, 0, s) for c, s in zip(codes, scan)])
            time.sleep(seconds)
        finally:
            self._send([self._key(c, 2, s) for c, s in reversed(list(zip(codes, scan)))])

    def press(self, combo, down=True):
        """Puts keys down, or lets them go. Whoever puts them down has to let them go too."""
        codes = [VK[k] for k in key_list(combo)]
        self._send([self._key(c, 0 if down else 2, self.u.MapVirtualKeyW(c, 0)) for c in (codes if down else reversed(codes))])

    def turn(self, dx, dy):
        """Moves the mouse from where it is, the way a hand does. Games that look around with the mouse only notice this."""
        self._send([INPUT(type=0, mi=MOUSEINPUT(int(dx), int(dy), 0, 1, 0, 0))])

    def button(self, down=True, right=False):
        """One mouse button, for dragging and for holding it."""
        if down:
            self.room(*self.cursor())
        self._send([INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, (8 if down else 16) if right else (2 if down else 4), 0, 0))])

    @staticmethod
    def freeze(pid, on=True):
        """Stops a whole program, or lets it go on. It's how a fast game waits while Bebop thinks. True if Windows did it."""
        k, n = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
        k.OpenProcess.restype, k.OpenProcess.argtypes, k.CloseHandle.argtypes = ctypes.c_void_p, [w.DWORD, w.BOOL, w.DWORD], [ctypes.c_void_p]
        handle = k.OpenProcess(0x0800, False, pid)
        if not handle:
            return False
        try:
            do = n.NtSuspendProcess if on else n.NtResumeProcess
            do.argtypes = [ctypes.c_void_p]
            return do(handle) == 0
        finally:
            k.CloseHandle(handle)

    @staticmethod
    def program(pid):
        """Where a program is on the disk, or ""."""
        try:
            return psutil.Process(pid).exe()
        except (psutil.Error, OSError):
            return ""

    def scroll(self, x, y, notches):
        self.room(x, y, False)
        self.u.SetCursorPos(x, y)
        self._send([INPUT(type=0, mi=MOUSEINPUT(0, 0, (notches * 120) & 0xFFFFFFFF, 0x800, 0, 0))])

    # ---- looking
    def screen_area(self):
        """(left, top, width, height) of the monitor that has the active window."""
        info = MONITORINFO(size=ctypes.sizeof(MONITORINFO))
        if not self.u.GetMonitorInfoW(self.u.MonitorFromWindow(self.u.GetForegroundWindow(), 1), ctypes.byref(info)):
            return 0, 0, self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)
        r = info.all
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def look(self, area=None):
        """(picture as a data: address, area). Without an area it's the screen with the active window. Bebop's own bar is not in the picture."""
        area = area or self.screen_area()
        return jpeg(self.pixels(area), area[2], area[3]), area

    def pixels(self, area):
        """The colors of a part of the screen, four bytes each."""
        x, y, W, H = area
        if MAKE_ROOM:
            MAKE_ROOM(x, y, x + W, y + H)
        screen = self.u.GetDC(None)
        mem = self.g.CreateCompatibleDC(screen)
        bmp = self.g.CreateCompatibleBitmap(screen, W, H)
        try:
            old = self.g.SelectObject(mem, bmp)
            ok = self.g.BitBlt(mem, 0, 0, W, H, screen, x, y, 0x00CC0020)
            self.g.SelectObject(mem, old)
            head = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
            raw = ctypes.create_string_buffer(W * H * 4)
            if not ok or not self.g.GetDIBits(mem, bmp, 0, H, raw, ctypes.byref(head), 0):
                raise OSError("couldn't take a picture of the screen")
        finally:
            self.g.DeleteObject(bmp)
            self.g.DeleteDC(mem)
            self.u.ReleaseDC(None, screen)
        return raw.raw

    def image(self, area):
        """A part of the screen as a picture that can be looked at closely."""
        from PySide6.QtGui import QImage
        return QImage(self.pixels(area), area[2], area[3], area[2] * 4, QImage.Format_RGB32).copy()

    def inside(self, hwnd):
        """(left, top, width, height) of a window's inside, without its title bar and edges."""
        r, at = w.RECT(), w.POINT(0, 0)
        self.u.GetClientRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
        self.u.ClientToScreen(ctypes.c_void_p(hwnd), ctypes.byref(at))
        return at.x, at.y, r.right, r.bottom

    def window_at(self, x, y):
        """The window that a click at this spot would go to."""
        return self.u.GetAncestor(self.u.WindowFromPoint(w.POINT(x, y)), 2)

    def under(self, x, y):
        """What is really at this spot: its name, kind, and whether it belongs to Bebop."""
        self.room(x, y, False)
        top = self.u.GetAncestor(self.u.WindowFromPoint(w.POINT(x, y)), 2)
        win = self._info(top) if top else {"title": "", "app": "", "mine": False}
        out = {"name": "", "button": False, "password": False, "window": win["title"], "app": win["app"], "mine": win["mine"],
               "blind": self.uia is None}
        if self.uia and not win["mine"]:
            try:
                out.update(self._describe(self.uia.ElementFromPoint(self.point(x, y))))
            except Exception:
                pass
        return out

    def focused(self):
        """The box or button that would get the next key press."""
        if self.uia:
            try:
                return self._describe(self.uia.GetFocusedElement())
            except Exception:
                pass
        return {"name": "", "button": False, "password": False}

    def playing(self):
        """What Windows says is playing in any program: [{app, on, title, artist}]. None if it can't tell."""
        try:
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", PLAYING],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=12, creationflags=0x08000000)
            text = r.stdout.decode("utf-8", "replace").strip("\ufeff\r\n ")
            if not text.startswith("ok"):
                self.page_error = "playing: " + " ".join(r.stderr.decode("utf-8", "replace").split())[:150]
                return None
            rows = [line.split("\t") for line in text.splitlines()[1:]]
            return [{"app": p[0], "on": p[1] == "Playing", "title": p[2].strip(), "artist": p[3].strip()} for p in rows if len(p) == 4]
        except (OSError, subprocess.SubprocessError) as e:
            self.page_error = f"playing: {type(e).__name__}"
            return None

    def media(self, do="read", title="", value=0):
        """Does one thing (read, play, pause, by, to or part) to the video or song with this title, or to whatever is playing.
        {was_on, was, end, on, at, rate, target, good, past} in seconds, {} if nothing with that title plays, None if Windows can't tell."""
        env = {**os.environ, "BEBOP_DO": do, "BEBOP_TITLE": " ".join(title.split()), "BEBOP_VALUE": repr(float(value))}
        try:
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", MEDIA], env=env,
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=15, creationflags=0x08000000)
            lines = r.stdout.decode("utf-8", "replace").strip("\ufeff\r\n ").splitlines()
            if lines and lines[0].strip() == "none":
                return {}
            n = [float(v) for v in lines[1].split("\t")] if len(lines) == 2 and lines[0].strip() == "ok" else []
            if len(n) == 9:
                return dict(was_on=bool(n[0]), was=n[1], end=n[2], on=bool(n[3]), at=n[4], rate=n[5], target=n[6], good=bool(n[7]), past=bool(n[8]))
            self.page_error = "media: " + " ".join(r.stderr.decode("utf-8", "replace").split())[:150]
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            self.page_error = f"media: {type(e).__name__}"
        return None

    def player(self, hwnd):
        """The buttons and the time bar of the video player in this window: [{name, kind, on, at, end, box, shown, e}]. kind is the
        name YouTube gives a part, such as ytp-mute-button, which is the same in every language. on is for buttons that switch."""
        self.page_error, out = "", []
        if not self.uia:
            return out
        NAME, BOX, HIDDEN, KIND, CLASS, TOGGLE, AT, END = 30005, 30001, 30022, 30003, 30012, 30086, 30047, 30050
        try:
            u = self.uia
            ask = u.CreateCacheRequest()
            for p in (NAME, BOX, HIDDEN, KIND, CLASS, TOGGLE, AT, END):
                ask.AddProperty(p)
            want = u.CreateOrCondition(u.CreatePropertyCondition(KIND, 50000), u.CreatePropertyCondition(KIND, 50015))
            found = u.ElementFromHandle(hwnd).FindAllBuildCache(4, want, ask)
            for i in range(min(found.Length, 1500)):
                e = found.GetElement(i)
                bar, r = e.CachedControlType == 50015, e.CachedBoundingRectangle
                switch = e.GetCachedPropertyValue(TOGGLE)
                out.append({"name": " ".join((e.CachedName or "").split()), "kind": e.CachedClassName or "", "e": e, "box": (r.left, r.top, r.right, r.bottom),
                            "shown": not e.CachedIsOffscreen and r.right > r.left and r.bottom > r.top, "on": bool(switch) if switch in (0, 1) else None,
                            "at": e.GetCachedPropertyValue(AT) if bar else None, "end": e.GetCachedPropertyValue(END) if bar else None})
        except Exception as e:
            self.page_error = f"{type(e).__name__}: {e}"[:200]
        return out

    def page(self, hwnd, buttons=False):
        """Every link and piece of text in a window, as the browser itself describes them to screen readers, also what is
        further down the page. [{name, url, link, box, shown, e}] with box in screen pixels. Empty if it can't be read."""
        self.page_error = ""
        if not self.uia:
            self.page_error = "no UI Automation"
            return []
        NAME, BOX, HIDDEN, KIND, VALUE, OLD_VALUE, LINK, TEXT = 30005, 30001, 30022, 30003, 30045, 30093, 50005, 50020
        out = []
        try:
            u = self.uia
            ask = u.CreateCacheRequest()    # everything in one go: asking one by one would take minutes
            for p in (NAME, BOX, HIDDEN, KIND, VALUE, OLD_VALUE):
                ask.AddProperty(p)
            want = u.CreateOrCondition(u.CreatePropertyCondition(KIND, LINK), u.CreatePropertyCondition(KIND, TEXT))
            if buttons:
                want = u.CreateOrCondition(want, u.CreatePropertyCondition(KIND, 50000))
            found = u.ElementFromHandle(hwnd).FindAllBuildCache(4, want, ask)
            for i in range(min(found.Length, 6000)):
                e = found.GetElement(i)
                link, url = e.CachedControlType == LINK, ""
                if link:
                    for p in (VALUE, OLD_VALUE):
                        v = e.GetCachedPropertyValue(p)
                        if isinstance(v, str) and v:
                            url = v
                            break
                r = e.CachedBoundingRectangle
                out.append({"name": " ".join((e.CachedName or "").split()), "url": url, "link": link, "button": e.CachedControlType == 50000, "e": e,
                            "box": (r.left, r.top, r.right, r.bottom), "shown": not e.CachedIsOffscreen and r.right > r.left and r.bottom > r.top})
        except Exception as e:
            self.page_error = f"{type(e).__name__}: {e}"[:200]    # goes in the log
        return out

    KINDS = {50000: "button", 50002: "checkbox", 50003: "list box", 50004: "box", 50005: "link", 50007: "item", 50011: "menu", 50013: "choice", 50019: "tab", 50024: "item", 50031: "button"}

    def controls(self, hwnd):
        """Everything in a window that can be clicked or typed in and is on the screen: [{name, kind, box}]. For Skydive mode."""
        self.page_error, out = "", []
        if not self.uia:
            return out
        NAME, BOX, HIDDEN, KIND = 30005, 30001, 30022, 30003
        try:
            u = self.uia
            ask = u.CreateCacheRequest()
            for p in (NAME, BOX, HIDDEN, KIND):
                ask.AddProperty(p)
            want = None
            for k in self.KINDS:
                one = u.CreatePropertyCondition(KIND, k)
                want = u.CreateOrCondition(want, one) if want else one
            want = u.CreateAndCondition(want, u.CreatePropertyCondition(HIDDEN, False))
            found = u.ElementFromHandle(hwnd).FindAllBuildCache(4, want, ask)
            for i in range(min(found.Length, 2500)):
                e = found.GetElement(i)
                r = e.CachedBoundingRectangle
                if r.right > r.left and r.bottom > r.top:
                    out.append({"name": " ".join((e.CachedName or "").split()), "kind": self.KINDS.get(e.CachedControlType, "item"), "box": (r.left, r.top, r.right, r.bottom)})
        except Exception as e:
            self.page_error = f"{type(e).__name__}: {e}"[:200]
        return out

    def size(self, hwnd):
        """"maximized", "minimized" or "normal"."""
        h = ctypes.c_void_p(hwnd)
        return "minimized" if self.u.IsIconic(h) else "maximized" if self.u.IsZoomed(h) else "normal"

    def resize(self, hwnd, how):
        """What the buttons at the top right of a window do: maximize (the square), minimize (the line) or restore."""
        self.u.ShowWindowAsync(ctypes.c_void_p(hwnd), {"maximize": 3, "minimize": 6, "restore": 9}[how])

    def tablets(self):
        """The names of the screens that spacedesk makes, such as \\\\.\\DISPLAY58. That's the user's tablet."""
        def each(of):
            i, d = 0, DISPLAY_DEVICE(size=ctypes.sizeof(DISPLAY_DEVICE))
            while self.u.EnumDisplayDevicesW(of, i, ctypes.byref(d), 0):
                yield d.name, d.flags, f"{d.text} {d.id}".lower()
                i += 1
        # flag 1: it's on. The graphics card's name tells it, and the monitor's name in case that changes
        return {name for name, flags, about in list(each(None)) if flags & 1 and ("spacedesk" in about or any("spacedesk" in x for _, _, x in each(name)))}

    def screens(self):
        """Every monitor that is on: [{id, name, area, work, main, tablet}] with (left, top, width, height)."""
        out, tablets = [], self.tablets()

        def each(handle, _dc, _rect, _):
            info = MONITORINFOEX(size=ctypes.sizeof(MONITORINFOEX))
            if self.u.GetMonitorInfoW(handle, ctypes.byref(info)):
                box = lambda r: (r.left, r.top, r.right - r.left, r.bottom - r.top)
                out.append({"id": handle, "name": info.device, "area": box(info.all), "work": box(info.work), "main": bool(info.flags & 1), "tablet": info.device in tablets})
            return True
        kind = ctypes.WINFUNCTYPE(w.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ssize_t)
        self.u.EnumDisplayMonitors(None, None, kind(each), ctypes.c_ssize_t(0))
        return out

    def screen_of(self, hwnd):
        """The id of the monitor that has most of this window."""
        return self.u.MonitorFromWindow(ctypes.c_void_p(hwnd), 2)

    def on_tablet(self, hwnd):
        """Is most of this window on the user's tablet?"""
        info = MONITORINFOEX(size=ctypes.sizeof(MONITORINFOEX))
        if not self.u.GetMonitorInfoW(self.screen_of(hwnd), ctypes.byref(info)):
            return False
        if time.monotonic() - self.names[1] > 10:    # reading them takes 2 ms, too much for every step of a drag
            self.names = self.tablets(), time.monotonic()
        return info.device in self.names[0]

    def work_area(self, hwnd):
        """(left, top, width, height) of this window's monitor without the taskbar."""
        info = MONITORINFO(size=ctypes.sizeof(MONITORINFO))
        self.u.GetMonitorInfoW(self.u.MonitorFromWindow(ctypes.c_void_p(hwnd), 2), ctypes.byref(info))
        r = info.work
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def seen(self, hwnd):
        """(left, top, width, height) of what one sees of a window. Windows adds a few invisible pixels around most of them."""
        r = w.RECT()
        if ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(ctypes.c_void_p(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)):
            self.u.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def move(self, hwnd, box):
        """Moves and sizes a window, so that what one sees of it is exactly this box."""
        real, (x, y, W, H), seen = w.RECT(), box, self.seen(hwnd)
        self.u.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(real))
        left, top = seen[0] - real.left, seen[1] - real.top
        right, bottom = real.right - seen[0] - seen[2], real.bottom - seen[1] - seen[3]
        # 0x4014: don't change which window is on top, don't activate, and don't wait for a program that hangs
        self.u.SetWindowPos(ctypes.c_void_p(hwnd), None, x - left, y - top, W + left + right, H + top + bottom, 0x4014)

    def fullscreen(self, hwnd):
        """Does this window fill the whole monitor, without a title bar?"""
        r, info = w.RECT(), MONITORINFO(size=ctypes.sizeof(MONITORINFO))
        self.u.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
        self.u.GetMonitorInfoW(self.u.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
        m = info.all
        return (r.left, r.top, r.right, r.bottom) == (m.left, m.top, m.right, m.bottom) and self.u.GetWindowLongW(ctypes.c_void_p(hwnd), -16) & 0xC00000 != 0xC00000

    def tabs(self, hwnd):
        """The tabs of a browser window, in order, also those behind the open one: [{name, e}]. Empty if they can't be read."""
        self.page_error, out = "", []
        if not self.uia:
            return out
        NAME, BOX, KIND, CLASS = 30005, 30001, 30003, 30012
        try:
            u = self.uia
            ask = u.CreateCacheRequest()
            for p in (NAME, BOX, KIND, CLASS):
                ask.AddProperty(p)
            top = u.ElementFromHandle(hwnd)
            found = top.FindAllBuildCache(4, u.CreatePropertyCondition(KIND, 50019), ask)
            for i in range(min(found.Length, 500)):
                e = found.GetElement(i)
                r = e.CachedBoundingRectangle
                out.append({"name": " ".join((e.CachedName or "").split()), "kind": e.CachedClassName or "", "box": (r.left, r.top, r.right, r.bottom), "e": e})
            own = [t for t in out if t["kind"] in ("Tab", "EdgeTab")]    # web pages can have things called tabs too
            if own or not out:
                return own
            page = top.FindFirst(4, u.CreatePropertyCondition(KIND, 50030))
            r = page.CurrentBoundingRectangle if page else None
            return [t for t in out if not r or r.right <= r.left or not (r.left <= t["box"][0] and r.top <= t["box"][1])]
        except Exception as e:
            self.page_error = f"{type(e).__name__}: {e}"[:200]
            return []

    def pick_tab(self, e):
        """Opens this tab, like a click on it. False if the browser doesn't offer that."""
        for kind, name, do in ((10010, "IUIAutomationSelectionItemPattern", "Select"), (10018, "IUIAutomationLegacyIAccessiblePattern", "DoDefaultAction")):
            try:
                p = e.GetCurrentPattern(kind)
                if p:
                    getattr(p.QueryInterface(getattr(self.lib, name)), do)()
                    return True
            except Exception as err:
                self.page_error = f"{type(err).__name__}: {err}"[:200]
        return False

    def onto_page(self, hwnd):
        """Takes the cursor out of any text box, so a letter works as a shortcut. False if a text box still has it."""
        if not self.uia:
            return False
        try:
            u = self.uia
            page = u.ElementFromHandle(hwnd).FindFirst(4, u.CreatePropertyCondition(30003, 50030))
            if page:
                page.SetFocus()
                time.sleep(.2)
            return u.GetFocusedElement().CurrentControlType not in (50003, 50004)
        except Exception as e:
            self.page_error = f"{type(e).__name__}: {e}"[:200]
            return False

    def search_box(self, hwnd):
        """Puts the cursor in the search box at the top of the page in this browser window. False if there is none."""
        if not self.uia:
            return False
        try:
            u, KIND = self.uia, 30003
            page = u.ElementFromHandle(hwnd).FindFirst(4, u.CreatePropertyCondition(KIND, 50030))    # the page itself, without the address bar
            if not page:
                return False
            top = page.CurrentBoundingRectangle.top
            boxes = page.FindAll(4, u.CreateOrCondition(u.CreatePropertyCondition(KIND, 50004), u.CreatePropertyCondition(KIND, 50003)))
            for i in range(min(boxes.Length, 10)):
                e = boxes.GetElement(i)
                r = e.CurrentBoundingRectangle
                if not e.CurrentIsPassword and r.right > r.left and 0 <= r.top - top < 200:
                    e.SetFocus()
                    time.sleep(.2)
                    now = u.GetFocusedElement()
                    return now.CurrentControlType in (50003, 50004) and 0 <= now.CurrentBoundingRectangle.top - top < 200
        except Exception as e:
            self.page_error = f"{type(e).__name__}: {e}"[:200]
        return False

    def bring(self, e):
        """Scrolls the page until this link can be seen. Returns where it is now."""
        try:
            p = e.GetCurrentPattern(10017)
            if p:
                p.QueryInterface(self.lib.IUIAutomationScrollItemPattern).ScrollIntoView()
                time.sleep(.5)
            r = e.CurrentBoundingRectangle
            return r.left, r.top, r.right, r.bottom
        except Exception:
            return None

    def press_link(self, e):
        """Opens a link without the mouse."""
        try:
            p = e.GetCurrentPattern(10000)
            if p:
                p.QueryInterface(self.lib.IUIAutomationInvokePattern).Invoke()
                return True
        except Exception:
            pass
        return False

    @staticmethod
    def _describe(e):
        # 50000 button, 50005 link, 50011 menu item, 50031 split button
        name = (e.CurrentName or "").strip()
        return {"name": "" if name == "Chrome Legacy Window" else name, "button": e.CurrentControlType in (50000, 50005, 50011, 50031),
                "password": bool(e.CurrentIsPassword)}

    # ---- the rest
    def open(self, name):
        return actions.open_app(name)

    def power(self, what):
        if what == "sleep":
            return ctypes.WinDLL("powrprof").SetSuspendState(0, 0, 0)
        subprocess.Popen(["shutdown", "/s" if what == "shut down" else "/r", "/t", "15"], creationflags=0x08000000)


def jpeg(bgra, W, H, longest=1280):
    from PySide6.QtGui import QImage
    return jpeg_of(QImage(bgra, W, H, W * 4, QImage.Format_RGB32), longest)


def jpeg_of(img, longest=1280):
    """A picture as a data: address, for a model."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    if max(img.width(), img.height()) > longest:
        img = img.scaled(longest, longest, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPG", 82)
    return "data:image/jpeg;base64," + base64.b64encode(bytes(buf.data())).decode()


def watch_stop_key(callback):
    """Runs callback whenever Ctrl+Alt+X is pressed, whatever program is open. Blocks, so use a thread."""
    if not WIN:
        return False
    u = ctypes.WinDLL("user32")
    if not u.RegisterHotKey(None, 1, 0x4000 | 1 | 2, ord("X")):
        return False
    msg = w.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x312:
            callback()
    return True


def watch_key(key, wanted, callback):
    """Runs callback when Alt and this letter are pressed, whatever program is open. The other programs only lose this shortcut while wanted() is true.
    Blocks, so use a thread. Stops and returns False if another program has it."""
    if not WIN:
        return False
    u, mine, msg = ctypes.WinDLL("user32"), False, w.MSG()
    while True:
        want = bool(wanted())
        if want and not mine:
            if not u.RegisterHotKey(None, 2, 0x4000 | 1, ord(key)):
                return False
            mine = True
        elif mine and not want:
            u.UnregisterHotKey(None, 2)
            mine = False
        while u.PeekMessageW(ctypes.byref(msg), None, 0x312, 0x312, 1):
            if mine:
                callback()
        time.sleep(.04 if mine else .2)


def left_over(rect, tops):
    """The parts of a rectangle (left, top, right, bottom) that none of the others cover."""
    parts = [rect]
    for l, t, r, b in tops:
        new = []
        for a, c, d, e in parts:
            if l >= d or r <= a or t >= e or b <= c:
                new.append((a, c, d, e))
                continue
            if t > c: new.append((a, c, d, t))
            if b < e: new.append((a, b, d, e))
            if l > a: new.append((a, max(c, t), l, min(e, b)))
            if r < d: new.append((r, max(c, t), d, min(e, b)))
        parts = new
    return parts


def in_sight(hwnd):
    """Can the user see any of this window, or do other windows, such as a game, cover all of it? True when that isn't sure."""
    if not WIN:
        return True
    try:
        u, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
        u.GetWindow.restype, u.GetWindow.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint]
        dwm.DwmGetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong]
        for f in (u.IsWindowVisible, u.IsIconic):
            f.argtypes = [ctypes.c_void_p]
        u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u.GetWindowRgnBox.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

        def box(h):
            r = w.RECT()
            return (r.left, r.top, r.right, r.bottom) if dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)) == 0 else None    # without its shadow
        hwnd = int(hwnd)
        if u.IsIconic(hwnd):
            return False
        mine = box(hwnd)
        if not mine:
            return True
        tops, h = [], hwnd
        for _ in range(1000):    # from his window up to the front one
            h = u.GetWindow(h, 3)
            if not h:
                break
            if not u.IsWindowVisible(h) or u.IsIconic(h):
                continue
            hidden, pid, shape = ctypes.c_int(0), w.DWORD(), w.RECT()
            dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(hidden), 4)    # on another desktop, or a sleeping app
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            # what can be see-through doesn't count: layered, click-through and odd shaped windows, and Bebop's own bar and drawings
            if hidden.value or pid.value == os.getpid() or u.GetWindowLongW(h, -20) & (0x80000 | 0x20 | 0x200000) or u.GetWindowRgnBox(h, ctypes.byref(shape)):
                continue
            top = box(h)
            if top:
                tops.append(top)
        return bool(left_over((mine[0] + 2, mine[1] + 2, mine[2] - 2, mine[3] - 2), tops))
    except (OSError, AttributeError, ValueError, ctypes.ArgumentError):
        return True


def hide_from_pictures(hwnd, hide=True):
    """Keeps a window out of screenshots, so Bebop can't mistake his own window for part of a program. True if Windows did it."""
    return WIN and bool(ctypes.WinDLL("user32").SetWindowDisplayAffinity(ctypes.c_void_p(int(hwnd)), 0x11 if hide else 0))


def keep_on_top(hwnd, on):
    """Puts one of Bebop's own windows above all others, or lets others come in front of it again. It doesn't move and takes no keyboard."""
    if WIN:
        u = ctypes.WinDLL("user32")
        u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u.SetWindowPos(int(hwnd), -1 if on else -2, 0, 0, 0, 0, 0x1 | 0x2 | 0x10)


def put_behind(hwnd, other):
    """Puts one of Bebop's own windows right behind another one, or behind all if other is None. Takes no keyboard."""
    if WIN:
        u = ctypes.WinDLL("user32")
        u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u.SetWindowPos(int(hwnd), 1 if other is None else other, 0, 0, 0, 0, 0x1 | 0x2 | 0x10)


def is_on_top(hwnd):
    """Is this one of the windows that stay above all others?"""
    return WIN and bool(ctypes.WinDLL("user32").GetWindowLongW(ctypes.c_void_p(int(hwnd)), -20) & 0x8)


def show_quietly(hwnd):
    """Brings back a minimized window as it was. A maximized one still gets the keyboard from Windows."""
    if WIN:
        u = ctypes.WinDLL("user32")
        u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u.ShowWindow(int(hwnd), 4)


def on_top(hwnd, x, y):
    """Can this spot of a window be seen, or is another window over it? x and y are real pixels from its top left corner."""
    u = ctypes.WinDLL("user32")
    u.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.POINT)]
    u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [w.POINT], ctypes.c_void_p
    u.GetAncestor.argtypes, u.GetAncestor.restype = [ctypes.c_void_p, w.UINT], ctypes.c_void_p
    at = w.POINT(x, y)
    if not u.ClientToScreen(hwnd, ctypes.byref(at)):
        return False
    return u.GetAncestor(u.WindowFromPoint(at), 2) == hwnd    # 2: the whole window that a part belongs to
