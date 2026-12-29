"""Keeps whisper-server (speech to text on the graphics card) running while Bebop is open.

It uses the same whisper.bat and port as the Discord bots. If the bots already started it, Bebop
just uses it. He only closes a server that he started, and never while a voice bot still needs it.
"""
import json
import socket
import subprocess
import threading
import time
from pathlib import Path

import psutil

HERE = Path(__file__).parent
BAT = HERE.parent / "whisper.bat"
MARK = HERE / "whisper started by Bebop.json"    # so he still knows it's his after a crash
NAME, PORT, TRIES = "whisper-server.exe", 8080, 3


def listening():
    try:
        socket.create_connection(("127.0.0.1", PORT), .5).close()
        return True
    except OSError:
        return False


def servers():
    """{process id: start time} of every whisper-server on the PC."""
    return {p.pid: p.info["create_time"] for p in psutil.process_iter(["name", "create_time"])
            if (p.info["name"] or "").lower() == NAME}


def bots_running():
    for p in psutil.process_iter(["name", "cmdline"]):
        if (p.info["name"] or "").lower().startswith("python") and any("voice_bot.py" in c.lower() for c in p.info["cmdline"] or []):
            return True
    return False


class Speech:
    def __init__(self, report):
        self.report, self.over, self.lock = report, threading.Event(), threading.Lock()
        self.mine, self.window, self.tries = self.remembered(), None, 0

    def start(self):
        threading.Thread(target=self.watch, daemon=True).start()

    def remembered(self):
        try:
            saved = {int(k): v for k, v in json.loads(MARK.read_text()).items()}
            now = servers()
            return {k: v for k, v in saved.items() if abs(now.get(k, 0) - v) < 1}
        except (OSError, ValueError, AttributeError, TypeError):
            return {}

    def watch(self):
        """Starts it now, and again if it stops while Bebop is open."""
        while not self.over.is_set():
            try:
                if not listening() and self.tries < TRIES:
                    self.tries += 1
                    self.launch()
            except Exception as e:
                self.report(f"graphics card speech: FAILED {type(e).__name__}: {str(e)[:150]}")
            self.over.wait(10)

    def launch(self):
        if not BAT.is_file():
            self.tries = TRIES
            return self.report("graphics card speech: there is no whisper.bat, so the processor does it")
        with self.lock:
            if self.over.is_set():
                return
            before, begin = servers(), time.time()
            self.window = subprocess.Popen(["cmd", "/c", str(BAT)], cwd=str(BAT.parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, creationflags=0x08000000)
        while time.time() - begin < 60 and not self.over.wait(.5):
            new = {k: v for k, v in servers().items() if k not in before}
            if new and new != self.mine:
                self.mine = new
                try:
                    MARK.write_text(json.dumps(new))
                except OSError:
                    pass
            if listening():
                return self.report(f"graphics card speech: ready after {time.time() - begin:.0f} s" + ("" if self.mine else ", started by another program"))
        if not self.over.is_set():
            self.report("graphics card speech: didn't start within a minute, so the processor does it")

    def close(self):
        """Closes the server if it's his and no Discord bot needs it. Returns True if it's closed."""
        self.over.set()
        with self.lock:
            tree = []
            if self.window and self.window.poll() is None:
                try:
                    w = psutil.Process(self.window.pid)
                    tree = [w] + w.children(recursive=True)
                except psutil.Error:
                    pass
            now = servers()
            tree += [psutil.Process(k) for k, v in self.mine.items() if abs(now.get(k, 0) - v) < 1 and k not in {p.pid for p in tree}]
            if not tree:
                return False
            if bots_running():
                return False    # the mark stays, so he can close it another time
            for p in tree:
                try:
                    p.terminate()
                except psutil.Error:
                    pass
            MARK.unlink(missing_ok=True)
            return True
