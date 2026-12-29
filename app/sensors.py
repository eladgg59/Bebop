"""Temperatures, and how busy the graphics card is.

The graphics card's numbers come from AMD's own driver (atiadlxx.dll, part of it), the same place AMD's Adrenalin
program reads them. Windows has no true CPU temperature, so that one comes from the small reader in "cpu temperature",
which the user installs once and which uses LibreHardwareMonitor. A number that isn't known stays None: he never makes one up.
"""
import collections
import ctypes
import os
import re
import sys
import threading
import time
from pathlib import Path

EDGE, MEM_TEMP, FAN, BUSY, HOTSPOT, CPU_TEMP = 8, 9, 14, 19, 27, 32    # AMD's numbers for its sensors (ADLSensorType)
READER = Path(os.environ.get("ProgramFiles") or r"C:\Program Files", "Bebop CPU temperature")    # where the reader keeps its newest number


class Info(ctypes.Structure):
    _fields_ = [("size", ctypes.c_int), ("index", ctypes.c_int), ("udid", ctypes.c_char * 256), ("bus", ctypes.c_int), ("device", ctypes.c_int),
                ("function", ctypes.c_int), ("vendor", ctypes.c_int), ("name", ctypes.c_char * 256), ("display", ctypes.c_char * 256),
                ("present", ctypes.c_int), ("exist", ctypes.c_int), ("driver", ctypes.c_char * 256), ("driver2", ctypes.c_char * 256),
                ("pnp", ctypes.c_char * 256), ("os_display", ctypes.c_int)]


class Sensor(ctypes.Structure):
    _fields_ = [("supported", ctypes.c_int), ("value", ctypes.c_int)]


class Log(ctypes.Structure):
    _fields_ = [("size", ctypes.c_int), ("sensors", Sensor * 256)]


def warm(v):
    """A temperature that can be real, or None."""
    return float(v) if v is not None and 1 <= v <= 125 else None


class Amd:
    """AMD's driver. cards is [(index, name)] and card the one that is a real graphics card, not the small one in the processor."""

    def __init__(self):
        self.dll = ctypes.WinDLL("atiadlxx.dll")
        malloc = ctypes.cdll.msvcrt.malloc
        malloc.restype, malloc.argtypes = ctypes.c_void_p, [ctypes.c_size_t]
        self.give = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_int)(malloc)    # kept, or Python throws it away while the driver needs it
        self.at = ctypes.c_void_p()
        self.dll.ADL2_New_QueryPMLogData_Get.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        self.dll.ADL2_Adapter_NumberOfAdapters_Get.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.dll.ADL2_Adapter_AdapterInfo_Get.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        code = self.dll.ADL2_Main_Control_Create(self.give, 1, ctypes.byref(self.at))
        if code < 0:
            raise OSError(f"AMD's driver answered {code}")
        count = ctypes.c_int()
        self.dll.ADL2_Adapter_NumberOfAdapters_Get(self.at, ctypes.byref(count))
        if count.value < 1:
            raise OSError("no AMD graphics card")
        infos = (Info * count.value)()
        code = self.dll.ADL2_Adapter_AdapterInfo_Get(self.at, infos, ctypes.sizeof(infos))
        if code < 0:
            raise OSError(f"AMD's driver gave no list ({code})")
        self.cards, seen = [], set()
        for i in infos:    # one card is in the list once for every screen it can have
            if i.bus not in seen and self.read(i.index):
                seen.add(i.bus)
                self.cards.append((i.index, i.name.decode("utf-8", "replace")))
        if not self.cards:
            raise OSError("AMD's driver has no sensors for this card")
        self.card = max(self.cards, key=lambda c: real_card(c[1], self.read(c[0])))

    def read(self, index):
        """{sensor: value} of one card."""
        log = Log()
        if self.dll.ADL2_New_QueryPMLogData_Get(self.at, index, ctypes.byref(log)) != 0:
            return {}
        return {n: s.value for n, s in enumerate(log.sensors) if s.supported}


def real_card(name, sensors):
    """How much this looks like a separate graphics card: those have their own memory, fan and hot spot."""
    return 2 * bool(re.search(r"\bRX\b", name)) + sum(s in sensors for s in (MEM_TEMP, FAN, HOTSPOT))


def cpu_reading(folder=READER, now=None):
    """(the processor's temperature or None, what to say about it in check.txt)."""
    try:
        where = folder / "where.txt"
        if where.exists():
            folder = Path(where.read_text(encoding="utf-8-sig").strip())
        at, value, name = (folder / "cpu.txt").read_text(encoding="utf-8-sig").strip().split("\t")
        if value == "error":
            return None, f"the reader says: {name[:150]}"
        old = (now or time.time()) - int(at)
        if old > 15:
            return None, f"the reader stopped {old:.0f} s ago"
        return warm(float(value)), f"ok, {name}"
    except FileNotFoundError:
        return None, "the reader isn't installed"
    except (OSError, ValueError) as e:    # it's just being replaced, or it's something else entirely
        return None, f"can't read it: {type(e).__name__}"


class Sensors:
    """Reads everything on its own thread, so the window never waits for it. now is {gpu, gpu_temp, cpu_temp}."""
    EVERY = .25    # the driver's "busy" jumps around, so what he shows is the average of a second, like Task Manager

    def __init__(self, start=sys.platform == "win32"):
        self.now = {"gpu": None, "gpu_temp": None, "cpu_temp": None}
        self.seen = True    # False while the user can't see the gauges: then once a second is enough
        self.said, self.quit = "not read yet", threading.Event()    # said goes in check.txt
        self.cpu_said = "not read yet"
        if start:
            threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        try:
            amd = Amd()
            self.said = f"ok, {amd.card[1]}, cards {[n for _, n in amd.cards]}"
        except Exception as e:
            amd, self.said = None, f"not from AMD's driver: {type(e).__name__}: {str(e)[:120]}"
        busy, look, cpu = collections.deque(maxlen=round(1 / self.EVERY)), 0.0, None
        while not self.quit.wait(self.EVERY if self.seen else 1):
            if time.time() >= look:
                new, self.cpu_said = cpu_reading()
                cpu = new if new is not None or not self.cpu_said.startswith("can't") else cpu    # one missed look doesn't blink
                look = time.time() + 2
            new = {"gpu": None, "gpu_temp": None, "cpu_temp": cpu}
            if amd:
                try:
                    s = amd.read(amd.card[0])
                    if 0 <= s.get(BUSY, -1) <= 100:
                        busy.append(s[BUSY])
                        new["gpu"] = sum(busy) / len(busy)
                    new["gpu_temp"] = warm(s.get(EDGE))
                    if cpu is None:
                        new["cpu_temp"] = next((t for i, _ in amd.cards if (t := warm(amd.read(i).get(CPU_TEMP))) is not None), None)
                except OSError as e:
                    amd, self.said = None, f"AMD's driver stopped answering: {e}"
            self.now = new
