"""Makes Windows know Bebop as an app: in the Start menu, in search, and under Settings > Apps > Installed apps.
Bebop calls register() at every start; it only writes when something changed, all of it for this Windows user only.
"python winapp.py --uninstall" is what the Uninstall button runs. It takes the entries away and leaves Bebop's folder alone."""
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME, ID = "Bebop", "Bebop.Desktop"    # ID: the taskbar, the pinned icon and the Start entry belong together when it's the same everywhere
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall" + "\\" + ID
NOTE = HERE / "app entry.json"    # what was written last, or that it was uninstalled
ERROR = HERE / "app entry error.txt"
HIDDEN = 0x08000000
MARK = ID + ".window"


def start_entry():
    return Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs" / f"{NAME}.lnk"


def pythonw():
    return HERE / "env" / "Scripts" / "pythonw.exe"


def target():
    """(program, its words, folder) that the Start entry opens."""
    shared = HERE.parent / "start Bebop.bat"
    if (HERE.parent / "update.py").is_file() and shared.is_file():    # the shared copy looks for updates first
        return str(shared), "", str(HERE.parent)
    exe = HERE / "Bebop.exe"
    if exe.is_file():
        try:    # Windows or a virus scanner may not allow it, then the entry uses Python as before
            if subprocess.run([str(exe), "--check"], timeout=20, creationflags=HIDDEN).returncode == 77:
                return str(exe), "", str(HERE)
        except (OSError, subprocess.SubprocessError):
            pass
    return str(pythonw()), '"bebop_hud.py"', str(HERE)


def write_link(path, program, words, folder, icon):
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown, persist
    from comtypes.shelllink import IShellLinkW, ShellLink

    class Key(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", ctypes.c_ulong)]

    class Text(ctypes.Structure):    # a PROPVARIANT that holds a text
        _fields_ = [("vt", ctypes.c_ushort), ("pad", ctypes.c_ushort * 3), ("text", ctypes.c_wchar_p), ("more", ctypes.c_void_p)]

    class Store(IUnknown):
        _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        _methods_ = [COMMETHOD([], HRESULT, "GetCount", (["in"], ctypes.c_void_p)), COMMETHOD([], HRESULT, "GetAt", (["in"], ctypes.c_ulong), (["in"], ctypes.c_void_p)),
                     COMMETHOD([], HRESULT, "GetValue", (["in"], ctypes.POINTER(Key)), (["in"], ctypes.c_void_p)),
                     COMMETHOD([], HRESULT, "SetValue", (["in"], ctypes.POINTER(Key)), (["in"], ctypes.POINTER(Text))), COMMETHOD([], HRESULT, "Commit")]

    link = comtypes.CoCreateInstance(ShellLink._reg_clsid_, interface=IShellLinkW)
    link.SetPath(program)
    link.SetArguments(words)
    link.SetWorkingDirectory(folder)
    link.SetDescription("Bebop, your assistant")
    link.SetIconLocation(icon, 0)
    key, value = Key(GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5), Text(vt=31, text=ID)    # System.AppUserModel.ID
    try:
        store = link.QueryInterface(Store)
        store.SetValue(ctypes.byref(key), ctypes.byref(value))
        store.Commit()
    except (OSError, comtypes.COMError):    # then the entry still works, only pinning may show a second icon
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    link.QueryInterface(persist.IPersistFile).Save(str(path), True)


def version():
    try:
        return (HERE.parent / "version.txt").read_text(encoding="utf-8").split()[0]
    except (OSError, IndexError):
        return "1.0"


def write_entry(icon):
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL, 0, winreg.KEY_WRITE) as k:
        for name, text in (("DisplayName", NAME), ("DisplayIcon", icon), ("DisplayVersion", version()), ("Publisher", "Project Bebop"), ("InstallLocation", str(HERE)),
                           ("UninstallString", f'"{pythonw()}" "{HERE / "winapp.py"}" --uninstall')):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, text)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, 1)


def entry_there():
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL))
        return True
    except OSError:
        return False


def note():
    try:
        got = json.loads(NOTE.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def register(asked=False):
    """asked: he was started as the app, so an earlier uninstall no longer counts. Returns whether something was written."""
    old = note()
    if old.get("uninstalled") and not asked:
        return False
    program, words, folder = target()
    icon = str(HERE / "bebop.ico")
    now = {"program": program, "words": words, "folder": folder, "icon": icon, "version": version(), "format": 1}
    if old == now and start_entry().is_file() and entry_there():
        return False
    write_link(start_entry(), program, words, folder, icon)
    write_entry(icon)
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)    # so Windows draws the icon anew
    NOTE.write_text(json.dumps(now, indent=1), encoding="utf-8")
    return True


def register_quietly():
    """For a thread of its own: Bebop has to start also when this fails."""
    try:
        import comtypes
        comtypes.CoInitialize()
        try:
            register(os.environ.get("BEBOP_APP") == "1")
        finally:
            comtypes.CoUninitialize()
        ERROR.unlink(missing_ok=True)
    except Exception:
        import traceback
        try:
            ERROR.write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            pass


def unregister():
    import winreg
    start_entry().unlink(missing_ok=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL)
    except FileNotFoundError:
        pass
    NOTE.write_text(json.dumps({"uninstalled": True}), encoding="utf-8")


def uninstall():
    box = ctypes.windll.user32.MessageBoxW
    if box(None, "Take Bebop out of the Start menu and the list of installed apps?\n\nHis folder stays, with your layout, notes and settings.", NAME, 0x4 | 0x20 | 0x10000) != 6:
        return
    unregister()
    box(None, f"Done. Bebop's folder is still here:\n{HERE}\n\nDelete it yourself if you don't want him any more.", NAME, 0x40 | 0x10000)


# ---- one Bebop at a time: opening the app again brings up the one that's open

def user32():
    from ctypes import wintypes as w
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.SetPropW.argtypes, u.GetPropW.argtypes, u.RemovePropW.argtypes = (w.HWND, w.LPCWSTR, w.HANDLE), (w.HWND, w.LPCWSTR), (w.HWND, w.LPCWSTR)
    u.GetPropW.restype = u.RemovePropW.restype = w.HANDLE
    u.IsIconic.argtypes = u.SetForegroundWindow.argtypes = (w.HWND,)
    u.ShowWindow.argtypes = (w.HWND, ctypes.c_int)
    return u


def mark(hwnd, on=True):
    """Lets a second start find the main window. Taken off when he closes, so a start right after that waits and opens him anew."""
    if sys.platform != "win32":
        return
    if on:
        user32().SetPropW(hwnd, MARK, 1)
    else:
        user32().RemovePropW(hwnd, MARK)


def open_window():
    u, found = user32(), []
    kind = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

    def look(hwnd, _):
        if u.GetPropW(hwnd, MARK):
            found.append(hwnd)
            return 0
        return 1
    u.EnumWindows(kind(look), 0)
    return found[0] if found else None


def first_one(wait=20):
    """True when he may start. False when another Bebop is open; that one has been brought up."""
    if sys.platform != "win32":
        return True
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype, k.CreateMutexW.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    k.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
    first_one.lock = k.CreateMutexW(None, 0, ID + ".open")    # stays ours until he's gone
    end = time.monotonic() + wait
    while first_one.lock and k.WaitForSingleObject(first_one.lock, 0) not in (0, 0x80):    # 0x80: the other one crashed
        hwnd = open_window()
        if hwnd:
            u = user32()
            if u.IsIconic(hwnd):
                u.ShowWindow(hwnd, 9)
            u.SetForegroundWindow(hwnd)
            return False
        if time.monotonic() > end:    # hangs without a window: better two than none
            break
        time.sleep(.1)
    return True


if __name__ == "__main__" and "--uninstall" in sys.argv:
    uninstall()
