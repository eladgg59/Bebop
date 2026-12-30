"""Bebop's ears and voice for the desktop app.

Runs as a helper with a Python of its own, which has the speech packages.
Sound from the microphone is turned into text on this PC and is never saved. Only sentences
that start with "Hey Bebop" are passed on, or every sentence in hands-free mode while the PC is quiet. What he says out loud is spoken by Microsoft's free
Edge voice, so that text does go to Microsoft.

Talks to bebop_hud.py in lines of JSON: orders come in on stdin, events go out on stdout.
"""
import yours
import collections
import ctypes
import difflib
import faulthandler
import io
import json
import os
import queue
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import wave
from pathlib import Path

HEADSET = yours.HEADSET    # The user's headset: used for listening and speaking whenever it's connected
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ears log.txt")
NOW = {"headset": False}
OPEN = threading.Event()    # set once the microphone is open for the first time    # is he listening through the headset at this moment?
SOUND = threading.Lock()    # sound devices are opened and closed one at a time
RATE, FRAME = 16000, 480    # 30 ms
QUIETEST = 50.0    # some headsets have a very quiet microphone: 187 was the loudest moment of a whole minute, silence is 4
SURE = 90.0    # quieter than this could be friends leaking out of the headset, or breathing
WHISPER_SERVER = "http://127.0.0.1:8080"
CPU_MODEL = "small.en"
VOICES = ["en-US-GuyNeural", "en-US-ChristopherNeural"]    # his Discord voice, and the spare one
FOLLOW_UP = 7    # seconds to say the request after a bare "Hey Bebop"
# Only his own name, so it gets spelled right. Never put a sentence, a command or more names in here: over a faint noise, Whisper
# writes down this text as if the user had said it. That once opened Apple Music by itself.
HINT = "Bebop."
FAINT = 150.0    # quieter than this gets checked a second time, without the hint


def send(**event):
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def end(code):
    """Ends the helper at once. A normal exit can hang on Windows while a sound driver is stuck."""
    if os.name == "nt":
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype, k.TerminateProcess.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint]
        k.TerminateProcess(k.GetCurrentProcess(), code)
    os._exit(code)


def waiting():
    """How many bytes of orders are waiting, or -1 when Bebop was closed."""
    import msvcrt
    k, n = ctypes.windll.kernel32, ctypes.c_ulong(0)
    k.PeekNamedPipe.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    return n.value if k.PeekNamedPipe(msvcrt.get_osfhandle(0), None, 0, None, ctypes.byref(n), None) else -1


def order_lines(look=None, read=os.read):
    """The orders from Bebop, one line at a time. It must never sit waiting inside a read: on Windows, loading any
    library then freezes until the next order comes (Python issue 34780), and he goes deaf until a button is clicked."""
    look, rest = look or (waiting if os.name == "nt" else lambda: 65536), b""
    while True:
        n = look()
        if n == 0:
            time.sleep(.02)
            continue
        got = read(0, min(n, 65536)) if n > 0 else b""
        if not got:
            return
        *lines, rest = (rest + got).split(b"\n")
        for line in lines:
            yield line.decode("utf-8", "replace")


class Health:
    """Notices when hearing gets stuck. A stuck Windows sound call can't be cancelled from inside, so the
    helper then ends itself and Bebop starts it again, which takes a few seconds.
    It also writes "ears log.txt": numbers and reasons, never what was said."""
    MIC, OPENING, SPEECH, VOICE = 8, 90, 45, 90    # seconds each part may stand still. A silent microphone is opened again long before MIC is over

    def __init__(self, end=end):
        self.end, self.lock = end, threading.Lock()
        self.beat, self.limit = time.time(), self.OPENING
        self.writing = self.talking = None    # since when he's turning speech into text, or speaking
        self.loudest, self.frames, self.zero, self.muted = 0.0, 0, 0, False
        self.some = self.clear = self.sentences = 0
        self.noise = 0.0

    def heard(self, level, noise):
        """One piece of sound came in from the microphone."""
        self.beat, self.limit = time.time(), self.MIC
        self.frames, self.loudest, self.noise = self.frames + 1, max(self.loudest, level), noise
        self.some, self.clear = self.some + (level > QUIETEST), self.clear + (level > 220)
        self.zero = self.zero + 1 if level == 0 else 0
        muted = self.zero > 330    # 10 s of perfect silence: real microphones always have some noise
        if muted != self.muted:
            self.muted = muted
            self.log("microphone gives only silence" if muted else "microphone gives sound again")
            send(event="muted", on=muted)

    def wait(self, seconds):
        self.beat, self.limit = time.time(), seconds

    def stuck(self):
        now = time.time()
        if now - self.beat > self.limit:
            return "the microphone stopped sending sound"
        if self.writing and now - self.writing > self.SPEECH:
            return "turning speech into text got stuck"
        if self.talking and now - self.talking > self.VOICE:
            return "his voice got stuck"
        return ""

    def watch(self, note=lambda: ""):
        last = time.time()
        while True:
            time.sleep(1)
            why = self.stuck()
            if why:
                self.log("RESTART: " + why)
                send(event="stuck", text=why)
                try:
                    faulthandler.dump_traceback()    # "ears error.txt" then says where each part was: lines of code, never what was said
                except Exception:
                    pass
                time.sleep(.2)
                return self.end(7)
            if time.time() - last > 60:
                last = time.time()
                self.log(f"ok: {self.frames} pieces of sound, loudest {self.loudest:.0f}, room noise {self.noise:.0f}, "
                         f"{self.some} quiet or louder, {self.clear} loud, {self.sentences} sentences {note()}")
                self.frames, self.loudest, self.some, self.clear, self.sentences = 0, 0.0, 0, 0, 0

    def log(self, line):
        with self.lock:
            try:
                old = []
                if os.path.isfile(LOG):
                    with open(LOG, encoding="utf-8") as f:
                        old = f.read().splitlines()[-300:]
                with open(LOG, "w", encoding="utf-8") as f:
                    f.write("\n".join(old + [time.strftime("%H:%M:%S ") + line]))
            except OSError:
                pass


HEALTH = Health()


def discord_voices():
    """The voice Discord Bebop is set to right now, so both always sound the same. Reads no tokens."""
    try:
        sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import botconfig
        me = next(b for b in botconfig.all_bots() if b["name"].lower() == "bebop")
        return [v for v in (me.get("voice"), me.get("backup_voice")) if v] or VOICES
    except Exception:
        return VOICES


def after_wake(text):
    """What was said after "Hey Bebop", '' if nothing was, or None if he wasn't called."""
    words = re.findall(r"[^\s]+", text.strip())
    clean = [re.sub(r"[^a-z]", "", w.lower()) for w in words]
    for start in range(min(3, len(clean))):
        if clean[start] not in ("hey", "hay", "hi", "ok", "okay", "yo", "a", "hé"):
            continue
        for n in (1, 2, 3):
            name = "".join(clean[start + 1:start + 1 + n])
            if len(name) >= 4 and difflib.SequenceMatcher(None, name, "bebop").ratio() >= .8:
                return " ".join(words[start + 1 + n:]).strip(" ,.!?-")
    return None


def wants_stop(text):
    t = re.sub(r"[^a-z ]", "", text.lower()).strip()
    return t in ("stop", "stop it", "stop that", "cancel", "cancel that", "never mind", "nevermind", "abort")


SHORT_OK = {"pause", "play", "resume", "next", "skip", "previous", "mute", "unmute", "louder", "quieter", "hello", "hey", "hi",
            "yes", "yep", "yup", "sure", "no", "nope", "maximize", "minimize", "fullscreen", "refresh", "rewind", "faster", "slower"}
MADE_UP = {"thank you", "thanks", "thank you very much", "thanks for watching", "thank you for watching", "bye", "bye bye", "you", "okay", "ok", "so",
           "please subscribe", "subscribe", "yeah", "oh", "um", "uh", "hmm", "the end"}    # what Whisper writes for breathing and noise


def only_hint(text):
    """Is this nothing but the hint, which Whisper repeats when there is no real speech?"""
    squash = lambda s: re.sub(r"[\W_]+", "", s.lower())
    return len(text.split()) >= 2 and squash(text) in squash(HINT + HINT)


def same_words(a, b):
    a, b = (re.sub(r"[^a-z0-9 ]", "", t.lower()).split() for t in (a, b))
    return difflib.SequenceMatcher(None, " ".join(a), " ".join(b), autojunk=False).ratio() >= .5


def not_english(text):
    """True if Whisper wrote it in Hebrew letters or another alphabet. It's told that everything is English, but does this anyway when someone really speaks Hebrew."""
    return len(re.findall(r"[\u0400-\u06ff\u0900-\u0dff\u0e00-\u0e7f\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\ufb1d-\ufb4f]", text)) > 1


def worth_it(text):
    """In hands-free mode: is this a real sentence, and not noise that Whisper turned into words?"""
    t = " ".join(re.sub(r"[^\w' ]", " ", re.sub(r"[\[(*].*?[\])*]", " ", text)).lower().split())
    if not t or t in MADE_UP:
        return False
    return len(t.split()) >= 2 or t in SHORT_OK


def mic_users(me):
    """Programs other than this one that are using the microphone right now, as Windows lists them."""
    import winreg
    root = r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    out = []

    def look(path):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                name = winreg.EnumKey(k, i)
                if name == "NonPackaged":
                    look(path + "\\" + name)
                    continue
                with winreg.OpenKey(k, name) as app:
                    try:
                        started, ended = (winreg.QueryValueEx(app, v)[0] for v in ("LastUsedTimeStart", "LastUsedTimeStop"))
                    except OSError:
                        continue
                if started and not ended and name.lower() != me:
                    out.append(re.sub(r"\.exe$", "", name.split("#")[-1], flags=re.I) if "#" in name else name.split("_")[0].split(".")[-1])
    look(root)
    return out


def my_name():
    buf = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetModuleFileNameW(None, buf, 1024)
    return buf.value.replace("\\", "#").lower()


def headset(name):
    return bool(HEADSET) and HEADSET in name.lower()


def output_name(ident):
    """The name Windows shows for a sound output, such as "Speakers (My Headset)"."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\%s\Properties"
                            % ident.split(".")[-1], 0, winreg.KEY_READ | 0x100) as k:
            names = []
            for v in ("{a45c254e-df1c-4efd-8020-67d146a850e0},2", "{b3f8fa53-0004-438e-9003-51a46e139bfc},6"):
                try:
                    names.append(str(winreg.QueryValueEx(k, v)[0]))
                except OSError:
                    pass
            return " ".join(names)
    except OSError:
        return ""


def speaker_meter():
    """A function that says how loud the PC is playing right now, from 0 to 1, on anything but the headset.
    What plays in the headset can't reach its microphone, so it doesn't count."""
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    from ctypes import POINTER, c_float, c_int, c_void_p, c_ulong, c_wchar_p
    try:
        comtypes.CoInitialize()
    except OSError:
        pass

    class Meter(IUnknown):
        _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
        _methods_ = [COMMETHOD([], HRESULT, "GetPeakValue", (["out"], POINTER(c_float), "peak"))]

    class Device(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], c_ulong, "ctx"), (["in"], c_void_p, "params"),
                               (["out"], POINTER(POINTER(IUnknown)), "thing")),
                     COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], c_ulong, "mode"), (["out"], POINTER(c_void_p), "store")),
                     COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(c_void_p), "ident"))]

    class Several(IUnknown):
        _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
        _methods_ = [COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_ulong), "count")),
                     COMMETHOD([], HRESULT, "Item", (["in"], c_ulong, "n"), (["out"], POINTER(POINTER(Device)), "device"))]

    class Devices(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_int, "flow"), (["in"], c_ulong, "state"),
                               (["out"], POINTER(POINTER(Several)), "all"))]
    devices = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), interface=Devices)
    free = ctypes.windll.ole32.CoTaskMemFree
    free.argtypes = [c_void_p]
    kept = {"at": 0.0, "all": {}}

    def look():
        """Adds outputs that are new and drops the ones that are gone. The rest stay as they are."""
        found, now = devices.EnumAudioEndpoints(0, 1), {}
        for i in range(found.GetCount()):
            d = found.Item(i)
            p = d.GetId()
            ident = ctypes.cast(p, c_wchar_p).value or ""
            free(p)
            if ident in kept["all"]:
                now[ident] = kept["all"][ident]
            else:
                now[ident] = None if headset(output_name(ident)) else d.Activate(Meter._iid_, 23, None).QueryInterface(Meter)
        kept.update(at=time.time(), all=now)

    def loudest():
        if time.time() - kept["at"] > 10:
            look()
        try:
            return max((m.GetPeakValue() for m in kept["all"].values() if m), default=0.0)
        except OSError:    # an output was just unplugged
            kept["all"] = {}
            look()
            return 1.0
    return loudest


class Guard:
    """Hands-free mode only counts while nobody else can be heard: no other program is using the
    microphone (a call), and the PC isn't playing sound. Otherwise he needs "Hey Bebop" again.
    With "calls too" on, a call is fine as long as he listens through the headset: friends are only heard
    in the user's ears then. If this can't be checked, he needs the name too."""

    def __init__(self, mouth, meter=speaker_meter, users=None):
        self.mouth, self.meter, self.users = mouth, meter, users
        self.on, self.calls, self.why, self.sound, self.call = False, False, "", time.time(), 0.0
        self.others = 0.0    # when another program last used the microphone: friends may be talking
        threading.Thread(target=self.watch, daemon=True).start()

    def watch(self):
        told, peak, users, step = None, None, self.users, 0
        while True:
            time.sleep(.05)
            if not self.on:
                told, self.sound = None, time.time()
                continue
            now, step = time.time(), step + 1
            try:
                peak = peak or self.meter()
                if not self.mouth.busy() and peak() > .004:
                    self.sound, self.why = now, "the PC is playing sound"
                if step % 10 == 1:
                    users = users or (lambda me=my_name(): mic_users(me))
                    names = users()
                    self.others = now if names else self.others
                    if names and not (self.calls and NOW["headset"]):
                        self.call = now
                        self.why = f"{names[0]} is using your mic" + (" and your headset isn't connected" if self.calls else "")
            except Exception as e:
                peak, self.sound, self.why = None, now, f"I can't check for other sound ({type(e).__name__})"
                time.sleep(1)
            state = self.why if now - max(self.sound, self.call) < 2 else ""
            if state != told:
                told = state
                send(event="free", why=state)

    def clear(self, start):
        """True if nothing else could be heard from a moment before this sentence until now."""
        return self.on and max(self.sound, self.call) < start - .4


class Cutter:
    """Cuts the microphone stream into sentences, by loudness against the room's own noise."""

    def __init__(self):
        self.noise, self.pre, self.now = 150.0, collections.deque(maxlen=12), []
        self.loud, self.quiet, self.voiced, self.strong = 0, 0, 0, 0

    def reset(self):
        self.pre.clear()
        self.now, self.loud, self.quiet, self.voiced, self.strong = [], 0, 0, 0, 0

    def feed(self, frame, level):
        """Give it one frame and its loudness. Returns a whole sentence when one has just ended."""
        hot = level > max(QUIETEST, self.noise * 2.8)
        self.strong = self.strong + 1 if level > max(SURE, self.noise * 2.8) else max(0, self.strong - 1)
        if not self.now:
            if not hot:
                self.noise += (level - self.noise) * (.03 if level > self.noise else .1)    # quick to trust a quiet room again
            self.pre.append(frame)
            self.loud = self.loud + 1 if hot else 0
            if self.loud >= 3:
                self.now, self.quiet = list(self.pre), 0
                self.pre.clear()
            return None
        self.now.append(frame)
        self.quiet = 0 if hot else self.quiet + 1
        self.voiced += hot
        if self.quiet < 20 and len(self.now) < 500:    # 0.6 s of silence ends it, 15 s is the most
            return None
        if len(self.now) >= 500:
            self.noise = min(900.0, max(self.noise, level * .5))    # steady noise: get used to it
        done, spoken = self.now, len(self.now) - self.quiet
        self.reset()
        return b"".join(done) if spoken >= 14 else None


def loudness(pcm):
    """The loudest moment of a sentence, measured like the microphone level."""
    import numpy as np
    s = np.frombuffer(pcm[:len(pcm) // (FRAME * 2) * FRAME * 2], dtype=np.int16).astype(np.float32).reshape(-1, FRAME)
    return float(np.sqrt((s * s).mean(axis=1)).max()) if len(s) else 0.0


def louder(pcm):
    """Turns a quiet sentence up, at most 12 times and never so far that it distorts."""
    import numpy as np
    s = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    gain = min(12.0, 20000 / max(1.0, float(np.abs(s).max()))) if len(s) else 1.0
    return (s * gain).astype(np.int16).tobytes() if gain > 1 else pcm


class Writer:
    """Speech to text: whisper-server on the graphics card if it's running, otherwise the processor."""

    def __init__(self):
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.cpu, self.up, self.on = None, False, "processor"
        self.lock = threading.Lock()
        threading.Thread(target=self.watch, daemon=True).start()

    def watch(self):
        """Looks for whisper-server in the background. A closed port takes Windows a second or two to
        report, so that must not happen between the user's sentence and the answer."""
        self.up = self.server()
        OPEN.wait(30)    # loading the processor's model is heavy, and must not hold up the microphone
        while True:
            self.up = self.server()
            if not self.up and self.cpu is None:
                try:
                    self.load()    # ready before the first sentence
                except Exception as e:
                    send(event="problem", text=f"hearing: {type(e).__name__}: {e}")
            time.sleep(10)

    def load(self):
        with self.lock:
            if self.cpu is None:
                from faster_whisper import WhisperModel
                self.cpu = WhisperModel(CPU_MODEL, device="cpu", compute_type="int8", cpu_threads=min(8, os.cpu_count() or 4))

    def server(self):
        try:
            with self.http.open(WHISPER_SERVER + "/health", timeout=1) as r:
                return b'"ok"' in r.read()
        except Exception:
            return False

    def __call__(self, pcm, hint=HINT):
        pcm = louder(pcm)
        if self.up:
            try:
                self.on = "graphics card"
                return self.ask_server(pcm, hint)
            except Exception as e:
                self.up = False
                HEALTH.log(f"graphics card speech failed ({type(e).__name__}), using the processor")
        self.on = "processor"
        import numpy as np
        self.load()
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
        parts, _ = self.cpu.transcribe(audio, language="en", beam_size=1, vad_filter=True, initial_prompt=hint or None,
                                       condition_on_previous_text=False)
        return " ".join(p.text.strip() for p in parts if p.no_speech_prob < .7)

    def ask_server(self, pcm, hint=HINT):
        f = io.BytesIO()
        with wave.open(f, "wb") as out:
            out.setnchannels(1); out.setsampwidth(2); out.setframerate(RATE); out.writeframes(pcm)
        mark, body = uuid.uuid4().hex, b""
        for k, v in (("response_format", "json"), ("language", "en"), ("temperature", "0.0"), ("prompt", hint)):
            body += f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        body += f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()
        body += f.getvalue() + f"\r\n--{mark}--\r\n".encode()
        req = urllib.request.Request(WHISPER_SERVER + "/inference", body, {"Content-Type": f"multipart/form-data; boundary={mark}"})
        with self.http.open(req, timeout=8) as r:    # if it hangs, the processor does this sentence
            return " ".join(json.load(r).get("text", "").split())


class DirectHeadset:
    """The headset's sound, open for as long as the with block takes. name is None if it isn't connected."""
    name = audio = stream = None

    def __enter__(self):
        import pyaudiowpatch as pyaudio
        try:
            with SOUND:
                self.audio = pyaudio.PyAudio()
                number, name = pick(self.audio, "Output")
                if number is not None:
                    self.stream = self.audio.open(format=pyaudio.paInt16, channels=2, rate=48000, output=True, output_device_index=number)
                    self.name = name
        except Exception:
            self.__exit__()
            raise
        return self

    def write(self, sound):
        self.stream.write(sound)

    def __exit__(self, *_):
        with SOUND:
            if self.stream: self.stream.close()
            if self.audio: self.audio.terminate()


OPEN_IT, CLOSE_IT = 0xFFFFFFFF, 0    # orders to the player. Any other number is how many bytes of sound follow


def player(read=None, answer=None, headset=DirectHeadset):
    """The helper's own helper ("ears.py --play"): only plays sound in the headset. The microphone used to stop
    when his voice was opened in the same process, so the two are kept apart."""
    if read is None:
        import pyaudiowpatch    # noqa: F401  loaded before the first wait on orders
        orders = os.fdopen(os.dup(0), "rb")
        nothing = os.open(os.devnull, os.O_RDONLY)
        os.dup2(nothing, 0)    # waiting on the real stdin would freeze every library that loads meanwhile (Python issue 34780)
        read = orders.read
    answer = answer or send
    out = None
    try:
        while True:
            head = read(4)
            if len(head) < 4:
                return    # the ears were closed
            order = struct.unpack("<I", head)[0]
            sound = read(order) if order not in (OPEN_IT, CLOSE_IT) else b""
            try:
                if order == OPEN_IT:
                    out = headset().__enter__()
                    answer(name=out.name)
                elif order == CLOSE_IT:
                    out, old = None, out
                    if old:
                        old.__exit__()
                    answer(ok=True)
                else:
                    out.write(sound)
                    answer(ok=True)
            except Exception as e:
                answer(error=f"{type(e).__name__}: {e}")
    finally:
        if out:
            out.__exit__()


class Player:
    """Keeps the player process running, and starts a new one when it stops or hangs."""
    WAIT = 6    # seconds it may take to answer

    def __init__(self, command=None):
        self.command = command or [sys.executable, "-u", os.path.abspath(__file__), "--play"]
        self.proc, self.answers, self.lock, self.bad = None, None, threading.Lock(), 0

    def start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                return
            self.proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=0x08000000 if os.name == "nt" else 0)
            self.answers = queue.Queue()
            threading.Thread(target=self.listen, args=(self.proc, self.answers), daemon=True).start()

    @staticmethod
    def listen(proc, answers):
        for line in proc.stdout:
            try:
                answers.put(json.loads(line))
            except ValueError:
                pass
        answers.put({"error": "the player stopped"})

    def ask(self, order, sound=b""):
        self.start()
        try:
            self.proc.stdin.write(struct.pack("<I", order) + sound)
            self.proc.stdin.flush()
            got = self.answers.get(timeout=self.WAIT)
        except (OSError, ValueError, queue.Empty) as e:
            self.drop()
            raise OSError(f"the player doesn't answer ({type(e).__name__})") from e
        if got.get("error"):
            self.drop()    # a fresh one next time
            raise OSError(got["error"])
        return got

    def drop(self):
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()


PLAYER = Player()


class Headset:
    """The headset's sound, open for as long as the with block takes. name is None if it isn't connected.
    Plays in the player process. If that one doesn't work here, it plays in this process like before."""
    name = direct = None

    def __enter__(self):
        if PLAYER.bad < 2:
            try:
                self.name = PLAYER.ask(OPEN_IT)["name"]
                PLAYER.bad = 0
                return self
            except Exception as e:
                PLAYER.bad += 1
                HEALTH.log(f"the voice's own process didn't work: {type(e).__name__}: {e}")
        self.direct = DirectHeadset().__enter__()
        self.name = self.direct.name
        return self

    def write(self, sound):
        self.direct.write(sound) if self.direct else PLAYER.ask(len(sound), sound)

    def __exit__(self, *_):
        if self.direct:
            return self.direct.__exit__()
        if PLAYER.proc:    # gone already if it failed halfway
            try:
                PLAYER.ask(CLOSE_IT)
            except OSError as e:
                HEALTH.log(f"the voice's own process didn't close: {e}")


class NoLine(Exception):
    """No line to the voice is open, so it opens its own like before."""


class Line:
    """The connection to the voice's server. It's opened when the user starts asking something, so it's there when the answer is.
    Opening it sends no text. If this doesn't work, the voice opens its own connection like before."""
    FAR = "https://speech.platform.bing.com/"
    REST = 20    # seconds that a quiet line is trusted

    def __init__(self):
        self.loop, self.kept, self.lock, self.busy, self.said = None, None, threading.Lock(), False, False
        self.spare, self.dialing = None, None    # (session, socket, when): a line to the voice that waits only for the words

    def run(self, work):
        import asyncio
        with self.lock:
            if not self.loop:
                self.loop = asyncio.new_event_loop()
                threading.Thread(target=self.loop.run_forever, daemon=True).start()
        return asyncio.run_coroutine_threadsafe(work, self.loop)

    @staticmethod
    def lock_on():
        """The encryption settings of edge_tts. A connection is only used again by requests with the very same ones."""
        import edge_tts
        inside = getattr(edge_tts, "communicate", None)
        return getattr(inside, "_SSL_CTX", None) or getattr(inside, "SSL_CTX", None)

    def share(self):
        """What edge_tts needs to use the open connection. Only call it on the loop."""
        if not self.lock_on():
            return {}
        if not self.kept:
            import asyncio
            import aiohttp

            class Kept(aiohttp.TCPConnector):
                def close(self, **_):    # edge_tts closes what it's given after each sentence
                    return asyncio.sleep(0)
            self.kept = Kept(keepalive_timeout=60)
        return {"connector": self.kept}

    def ready(self):
        """Opens the connection in the background, or keeps the open one awake."""
        if not self.busy:
            self.busy = True
            try:
                self.run(self.open())
            except Exception:
                self.busy = False

    async def open(self):
        try:
            await self.get_line()
        finally:
            self.busy = False

    async def get_line(self):
        try:
            if self.fit():
                return
            if self.lock_on():
                import asyncio
                self.dialing = self.dialing or asyncio.ensure_future(self.dial())
                return await asyncio.shield(self.dialing)
        except Exception as e:
            self.tell(e)
        try:    # no line: then at least the connection, like before
            share = self.share()
            if share:
                import aiohttp
                async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=5), **share) as s:
                    async with s.get(self.FAR, ssl=self.lock_on(), allow_redirects=False) as r:
                        await r.read()    # otherwise the connection isn't kept
        except Exception as e:
            self.tell(e)

    def tell(self, e):
        if not self.said:
            self.said = True
            HEALTH.log(f"the voice's connection didn't open early: {type(e).__name__}: {e}")

    def fit(self):
        """Is the spare line still good? The server hangs up on a line where nothing is said for long."""
        return bool(self.spare) and not self.spare[1].closed and time.time() - self.spare[2] < self.REST

    async def dial(self):
        """Opens a line and says which sound is wanted. That's what edge_tts does as well, only before there are words."""
        import aiohttp
        from edge_tts import communicate as c
        old, self.spare, session = self.spare, None, None
        try:
            if old:
                import asyncio
                asyncio.ensure_future(self.hang_up(old))    # nobody waits for that
            session = aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=None, sock_connect=5), **self.share())
            socket = await session.ws_connect(f"{c.WSS_URL}&ConnectionId={c.connect_id()}&Sec-MS-GEC={c.DRM.generate_sec_ms_gec()}&Sec-MS-GEC-Version={c.SEC_MS_GEC_VERSION}",
                                              compress=15, headers=c.DRM.headers_with_muid(c.WSS_HEADERS), ssl=self.lock_on())
            await socket.send_str(f"X-Timestamp:{c.date_to_string()}\r\nContent-Type:application/json; charset=utf-8\r\nPath:speech.config\r\n\r\n"
                                  '{"context":{"synthesis":{"audio":{"metadataoptions":{"sentenceBoundaryEnabled":"false","wordBoundaryEnabled":"false"},"outputFormat":"audio-24khz-48kbitrate-mono-mp3"}}}}\r\n')
            self.spare = session, socket, time.time()
        except Exception:
            if session:
                await session.close()
            raise
        finally:
            self.dialing = None

    @staticmethod
    async def hang_up(line):
        for one in (line[1], line[0]):
            try:
                await one.close()
            except Exception:
                pass

    async def say(self, text, voice, rate):
        """The sound of these words, piece by piece, over the line that waits already. Raises NoLine if there is none or if it's dead, and then nothing came yet."""
        import asyncio
        if self.dialing:
            try:
                await asyncio.wait_for(asyncio.shield(self.dialing), 3)    # nearly there: quicker than a new one
            except Exception:
                pass
        line, self.spare = (self.spare if self.fit() else None), None
        if not line:
            raise NoLine
        came = done = False
        try:
            from edge_tts import communicate as c
            pieces = in_pieces(text)
            for piece, asked, part in [(p, a, x) for p in pieces for a in [c.Communicate(p, voice, rate=rate)] for x in a.texts]:
                held, less = b"", 0 if piece == pieces[-1] else 144 * (10 if piece.rstrip("\"'”’)")[-1:] in (".", "!", "?") else 25)    # each piece ends with .8 s of silence, 24 ms in 144 bytes
                await line[1].send_str(c.ssml_headers_plus_data(c.connect_id(), c.date_to_string(), c.mkssml(asked.tts_config, part)))
                while True:
                    got = await line[1].receive(timeout=20 if came else 2.5)
                    if isinstance(got.data, bytes):
                        size = int.from_bytes(got.data[:2], "big") + 2
                        if b"Path:audio" in got.data[:size] and len(got.data) > size:
                            came, held = True, held + got.data[size:]
                            now = (len(held) - less) // 144 * 144 if less else len(held)
                            if now > 0:
                                yield held[:now]
                                held = held[now:]
                    elif isinstance(got.data, str) and got.type.name == "TEXT":
                        if "Path:turn.end" in got.data.partition("\r\n\r\n")[0]:
                            break
                    else:
                        raise ConnectionError(f"the line ended: {got.type.name}")
            done = came
        except Exception as e:
            if came:
                raise
            raise NoLine(f"{type(e).__name__}: {e}") from e
        finally:
            if done and not self.spare and not self.dialing:    # good for what he says next
                self.spare = line[0], line[1], time.time()
            else:
                asyncio.ensure_future(self.hang_up(line))


LINE = Line()


def in_pieces(text):
    """The first words on their own, and then the rest: the server starts sooner on a short sentence, and makes the rest while that one is heard."""
    text = text.strip()
    if len(text) < 70:
        return [text]
    ends = [m.end() for m in re.finditer(r"([.!?:])[\"'”’)]*\s+(?=\S)", text) if 24 <= m.end() <= 110]
    if not ends:    # a long first sentence
        ends = [m.end() for m in re.finditer(r"([,;])\s+(?=\S)", text) if 30 <= m.end() <= 110]
    if not ends or len(text) - ends[0] < 20:
        return [text]
    return [text[:ends[0]].strip(), text[ends[0]:].strip()]


def whole(text, most=600):
    """The start of a long answer, up to the end of a sentence. It used to stop in the middle of a word."""
    if len(text) <= most:
        return text
    end = max(text.rfind(c, 0, most) for c in (". ", "! ", "? ", "\n"))
    return text[:end + 1] if end > most // 3 else text[:most].rsplit(" ", 1)[0]


class Mouth:
    """Says things out loud, one at a time."""
    KEPT = Path(__file__).parent / "voice kept"
    SHORT = 120    # letters: answers up to this long are kept, because many of them come back

    def __init__(self):
        self.todo, self.round, self.until = queue.Queue(), 0, 0.0
        self.talking, self.voices, self.worked = False, discord_voices(), False
        self.kept = {}    # the sound of short answers he already gave, such as "Paused."
        self.loud = 1.0    # how loud his voice is, set with the bar in the window. The alarm isn't his voice
        self.warmth = []    # was the connection to the voice open already, for the log
        self.early = None    # the sound of what he says next, made while he still talks: (what, thread, [sound])
        self.private, self.saying = False, ""    # private: only the headset plays it, so the mic can't hear it
        threading.Thread(target=self.work, daemon=True).start()
        threading.Thread(target=self.warm, daemon=True).start()

    @staticmethod
    def warm():
        """Loads what his voice needs before the first answer, so that one isn't slower."""
        OPEN.wait(30)
        try:
            PLAYER.start()
        except Exception as e:
            HEALTH.log(f"the voice's own process didn't start: {type(e).__name__}: {e}")
        for part in ("edge_tts", "av"):
            try:
                __import__(part)
            except Exception as e:
                HEALTH.log(f"{part} didn't load: {type(e).__name__}: {e}")
        LINE.ready()

    def volume(self, percent):
        """0 to 100. Works in the middle of a sentence too. Squared, because ears hear half the power as nearly as loud."""
        self.loud = (max(0, min(100, float(percent))) / 100) ** 2

    def at_volume(self, sound):
        if self.loud >= 1:
            return bytes(sound)
        import numpy as np
        return (np.frombuffer(bytes(sound), np.int16) * self.loud).astype(np.int16).tobytes()

    @staticmethod
    def silence(sound):
        """How many bytes of silence are in front, without the last 20 ms of it, so the first letter isn't cut."""
        import numpy as np
        there = np.flatnonzero(np.abs(np.frombuffer(bytes(sound), np.int16).astype(np.int32)) > 120)
        return max(0, (int(there[0]) // 2 * 4 if len(there) else len(sound) // 4 * 4) - 3840)

    def busy(self):
        return self.talking or time.time() < self.until

    def say(self, text, tag=""):
        """With a tag, the window hears when this starts ("saying") and when it's over or dropped ("said")."""
        self.todo.put((self.round, text, "", tag))

    def chime(self, path):
        """A small sound, as loud as his voice. Only while he's silent, and it never waits: a late one would tell the wrong thing."""
        if not self.talking and self.todo.empty() and self.loud > 0:
            self.todo.put((None, "", path, ""))

    def ring(self, path):
        """Plays a sound file in the same place as his voice. What he says next waits until it's over."""
        self.todo.put((self.round, "", path, ""))

    def stop(self):
        """Ends what he's saying and drops what was waiting. Anything said after this still plays."""
        self.round += 1

    @staticmethod
    def sayable(text):
        """Without words in Hebrew letters and the like: an English voice gives no sound at all for those, and then an error. Empty if nothing is left."""
        text = " ".join(re.sub(r"[\u0400-\u06ff\u0900-\u0dff\u0e00-\u0e7f\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\ufb1d-\ufb4f]+", " ", text).split())
        return text if re.search(r"[A-Za-z0-9]", text) else ""

    def fetch(self, text, path):
        import asyncio
        import edge_tts
        for i, voice in enumerate(self.voices):
            try:
                asyncio.run(edge_tts.Communicate(text[:600], voice, rate="+8%").save(path))
                return voice
            except Exception:
                if i == len(self.voices) - 1:
                    raise

    def stream(self, text, turn, tag=""):
        """Says it while the voice is still being made, instead of waiting for the whole sound. Returns (voice, headset) or None if it has to go the slower way.
        Once a sound was heard it never starts over."""
        begun, parts, over, voice, warm = time.time(), queue.Queue(), threading.Event(), self.voices[0], self.warmth
        warm.clear()

        async def get():
            coming = None
            try:
                import edge_tts
                coming = LINE.say(whole(text), voice, "+8%")
                try:
                    async for data in coming:
                        if over.is_set():
                            return
                        if not warm:
                            warm.append(True)    # for the log
                        parts.put(data)
                    return parts.put(None)
                except NoLine:
                    warm.append(False)
                share = LINE.share()
                coming = edge_tts.Communicate(whole(text), voice, rate="+8%", **share).stream()
                async for c in coming:
                    if over.is_set():
                        return
                    if c["type"] == "audio":
                        parts.put(c["data"])
                parts.put(None)
            except Exception as e:
                parts.put(e)
            finally:
                if coming:
                    await coming.aclose()    # hangs up properly when he's stopped halfway

        making = LINE.run(get())    # asked for first, so the headset opens while the voice is on its way
        try:
            with Headset() as out:
                return (voice, out.name) if out.name and self.play_parts(out, text, turn, parts, begun, tag) else None
        finally:
            over.set()
            making.cancel()

    def play_parts(self, out, text, turn, parts, begun, tag=""):
        """Plays the sound as it comes in. False if there was nothing to hear, so it has to go the slower way."""
        import av
        opened, first, cut = time.time(), None, 0
        codec, change = av.CodecContext.create("mp3", "r"), av.AudioResampler(format="s16", layout="stereo", rate=48000)
        sound, wait, playing = bytearray(), bytearray(), False
        while turn == self.round:
            try:
                got = parts.get(timeout=.05)
            except queue.Empty:
                if time.time() - begun > 10 and not playing:
                    return False
                if time.time() - begun > 60:
                    break
                continue
            if isinstance(got, Exception):
                if not playing:
                    return False
                break
            if got:
                first = first or time.time()
                sound += got
            for packet in codec.parse(got or b"") + ([None] if got is None else []):
                try:
                    frames = codec.decode(packet)
                except (av.error.InvalidDataError, av.error.EOFError):    # a title or the like in front of the sound
                    continue
                for frame in frames:
                    for piece in change.resample(frame):
                        wait += bytes(piece.planes[0])[:piece.samples * 4]
            if not playing:
                quiet = self.silence(wait)    # the voice comes with a silent moment in front
                cut += quiet
                del wait[:quiet]
            if not playing and (len(wait) >= 28800 or got is None and wait):    # 150 ms ahead, so it doesn't stutter
                playing = True
                send(event="voiced", took=round((time.time() - begun) * 1000), kept=False, headset=round((opened - begun) * 1000),
                     first=round((first - begun) * 1000), cut=round(cut / 192), warm=any(self.warmth))
                self.saying, self.talking, self.private, HEALTH.talking = text, True, True, time.time()
                if tag:
                    send(event="saying", tag=tag)
                    self.ahead()
            while playing and turn == self.round and wait:
                out.write(self.at_volume(wait[:9600]))
                del wait[:9600]
                if len(wait) < 9600 and got is not None:
                    break    # look for more first
            if got is None:
                if not playing:
                    return False
                if len(text) <= self.SHORT and turn == self.round:
                    self.keep(text, self.voices[0], bytes(sound))
                break
        return True

    def keep(self, text, voice, sound):
        self.kept[text] = voice, sound
        while len(self.kept) > 80:
            self.kept.pop(next(iter(self.kept)))
        if len(text) > 70:
            return
        try:    # also after a restart: "Overdrive.", "Okay, I stopped."
            self.KEPT.mkdir(exist_ok=True)
            self.place(text).write_bytes(sound)
            for old in sorted(self.KEPT.glob("*.mp3"), key=lambda f: f.stat().st_mtime)[:-150]:
                old.unlink()
        except OSError:
            pass

    def place(self, text):
        """The file with the sound of a short answer. Its name doesn't tell the words, and another voice has other files."""
        import hashlib
        return self.KEPT / (hashlib.sha1(f"{self.voices[0]}|+8%|{text}".encode()).hexdigest()[:20] + ".mp3")

    def known(self, text):
        """(voice, sound) of an answer he gave before, or None."""
        if text not in self.kept and len(text) <= 70:
            try:
                sound = self.place(text).read_bytes()
                if len(sound) > 1000:
                    self.kept[text] = self.voices[0], sound
                    os.utime(self.place(text))    # used, so it stays longer
            except OSError:
                pass
        return self.kept.get(text)

    def work(self):
        while True:
            turn, text, sound, tag = self.todo.get()
            if sound:
                if turn is None:
                    self.play_chime(sound)
                elif turn == self.round:
                    self.play_sound(sound, turn)
                continue
            if turn == self.round and text.strip():
                self.say_now(turn, text, tag)
            if tag:
                send(event="said", tag=tag)

    def ahead(self):
        """Makes the sound of the next part while he still says this one, so a longer story has no gaps."""
        with self.todo.mutex:
            turn, text, sound, tag = self.todo.queue[0] if self.todo.queue else (None, "", "", "")
        text = self.sayable(text) if tag and turn == self.round else ""
        if not text or self.early and self.early[0] == text:
            return
        out = []

        def go():
            try:
                fd, path = tempfile.mkstemp(".mp3", "bebop_")
                os.close(fd)
                try:
                    voice = self.fetch(text, path)
                    with open(path, "rb") as f:
                        out.append((voice, f.read()))
                finally:
                    os.remove(path)
            except Exception as e:
                HEALTH.log(f"the next part couldn't be made early: {type(e).__name__}: {e}")
        t = threading.Thread(target=go, daemon=True)
        self.early = text, t, out
        t.start()

    def was_early(self, text):
        """What ahead() made for this text, or None."""
        early, self.early = self.early, None
        if not early or early[0] != text:
            return None
        early[1].join(12)
        return early[2][0] if early[2] else None

    def play_chime(self, path):
        self.saying, self.talking, HEALTH.talking = "", True, time.time()
        try:
            if not self.play_headset(path, self.round):
                self.play(path, self.round)
        except Exception as e:
            HEALTH.log(f"a small sound didn't play: {type(e).__name__}: {e}")
        finally:
            HEALTH.talking = None
            self.talking, self.private, self.until = False, False, time.time() + .2

    def say_now(self, turn, text, tag):
        path, text = None, self.sayable(text)
        if not text:
            return
        try:
            early = self.was_early(text) if tag else None
            fd, path = tempfile.mkstemp(".mp3", "bebop_")
            os.close(fd)
            start, old, live = time.time(), early or self.known(text), None
            if not old:
                try:
                    live = self.stream(text, turn, tag)
                except Exception as e:
                    HEALTH.log(f"his voice couldn't be streamed: {type(e).__name__}: {e}")
                    if self.talking:    # he said a part already
                        return
            if live or turn != self.round:
                if live and not self.worked:
                    self.worked = True
                    send(event="spoke", voice=live[0], where=live[1])
                return
            if old:
                voice = old[0]
                with open(path, "wb") as f:
                    f.write(old[1])
            else:
                voice = self.fetch(text, path)
                if len(text) <= self.SHORT:
                    with open(path, "rb") as f:
                        self.keep(text, voice, f.read())
            send(event="voiced", took=round((time.time() - start) * 1000), kept=bool(old))
            if turn != self.round:
                return
            self.saying, self.talking, HEALTH.talking = text, True, time.time()
            if tag:
                send(event="saying", tag=tag)
                self.ahead()
            try:
                where = self.play_headset(path, turn)
            except Exception:
                where = None
            if not where:
                self.play(path, turn)
            if not self.worked:
                self.worked = True
                send(event="spoke", voice=voice, where=where or "the normal speakers")
        except Exception as e:
            send(event="problem", text=f"voice: {type(e).__name__}: {e}")
        finally:
            HEALTH.talking = None
            if self.talking:
                self.talking, self.private, self.until = False, False, time.time() + .35    # don't hear the end of his own voice
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

    RING = 15    # seconds: The user's own alarm can be a whole song

    def play_sound(self, path, turn):
        self.saying, self.talking, HEALTH.talking = "", True, time.time()
        try:
            try:
                where = self.play_headset(path, turn, self.RING)
            except Exception:
                where = None
            if not where:
                self.play(path, turn, self.RING)
        except Exception as e:
            send(event="problem", text=f"alarm: {type(e).__name__}: {e}")
        finally:
            HEALTH.talking = None
            self.talking, self.private, self.until = False, False, time.time() + .35

    def play_headset(self, path, turn, most=None):
        """Plays through the headset. Returns its name, or None if it isn't connected."""
        import av
        sound, change = bytearray(), av.AudioResampler(format="s16", layout="stereo", rate=48000)
        with av.open(path) as f:
            for part in f.decode(audio=0):
                for piece in change.resample(part):
                    sound += bytes(piece.planes[0])[:piece.samples * 4]
                if most and len(sound) >= most * 192000:
                    del sound[most * 192000:]
                    break
        if not most:
            del sound[:self.silence(sound)]
        with Headset() as out:
            if not out.name:
                return None
            self.private = True
            for i in range(0, len(sound), 9600):    # 50 ms at a time, so Stop works at once
                if turn != self.round:
                    break
                out.write(bytes(sound[i:i + 9600]) if most else self.at_volume(sound[i:i + 9600]))
            return out.name

    def play(self, path, turn, most=None):
        mci = ctypes.windll.winmm.mciSendStringW
        if mci(f'open "{path}" type mpegvideo alias bebop', None, 0, None):
            raise OSError("couldn't play the sound")
        try:
            loud = None
            if not most:
                loud = self.loud
                mci(f"setaudio bebop volume to {loud * 1000:.0f}", None, 0, None)
            mci("play bebop", None, 0, None)
            state, start = ctypes.create_unicode_buffer(64), time.time()
            while turn == self.round and not (most and time.time() - start > most):
                if not most and loud != self.loud:    # the bar was moved
                    loud = self.loud
                    mci(f"setaudio bebop volume to {loud * 1000:.0f}", None, 0, None)
                mci("status bebop mode", state, 64, None)
                if state.value != "playing":
                    break
                time.sleep(.05)
        finally:
            mci("close bebop", None, 0, None)


def pick(audio, way):
    """(number, name) of the headset's microphone or speaker, or (None, name of the normal one). way: Input or Output."""
    api = next(audio.get_host_api_info_by_index(i) for i in range(audio.get_host_api_count())
               if audio.get_host_api_info_by_index(i)["name"] == "MME")    # this one accepts any sound format
    every = [audio.get_device_info_by_index(i) for i in range(audio.get_device_count())]
    mine = [d for d in every if d["hostApi"] == api["index"] and d[f"max{way}Channels"] > 0 and headset(d["name"])]
    if mine:
        best = min(mine, key=lambda d: "virtual" in d["name"].lower())
        return best["index"], best["name"]
    return None, str(every[api[f"default{way}Device"]]["name"]) if api[f"default{way}Device"] >= 0 else "normal device"


def headset_here():
    """True if the headset's microphone is connected right now. Windows answers this fresh each time."""
    class Caps(ctypes.Structure):
        _fields_ = [("mid", ctypes.c_ushort), ("pid", ctypes.c_ushort), ("ver", ctypes.c_uint), ("name", ctypes.c_wchar * 32),
                    ("formats", ctypes.c_uint), ("channels", ctypes.c_ushort), ("extra", ctypes.c_ushort)]
    mm, c = ctypes.windll.winmm, Caps()
    mm.waveInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.c_void_p, ctypes.c_uint]
    return any(not mm.waveInGetDevCapsW(i, ctypes.byref(c), ctypes.sizeof(c)) and headset(c.name) for i in range(mm.waveInGetNumDevs()))


def own_words(text, saying):
    """True if this is just him, picked up by the microphone."""
    a, b = (re.sub(r"[^a-z0-9 ]", "", t.lower()).split() for t in (text, saying))
    return len(a) >= 3 and bool(b) and sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()) >= .75 * len(a)


class Stalled(Exception):
    """The microphone is open but sends nothing."""


STALL = 1.0    # seconds without sound before the microphone is opened again. It normally sends some every 0.03 s


def next_frame(stream):
    """The next 30 ms of sound. It only reads what is already there: a read that waits can hang for ever when the microphone stops."""
    got, since = b"", time.time()
    while len(got) < FRAME * 2:
        ready = min(stream.get_read_available(), FRAME - len(got) // 2)
        if ready > 0:
            got += stream.read(ready, exception_on_overflow=False)
            since = time.time()
        elif time.time() - since > STALL:
            raise Stalled()
        else:
            time.sleep(.01)
    return got


def listener(heard, mouth, on, guard):
    """Reads the microphone for ever: the headset's if it's there, otherwise the normal one.
    If the headset is connected later, it switches to it. If the microphone is unplugged, it keeps trying."""
    import numpy as np
    import pyaudiowpatch as pyaudio
    told, cut, stalls = None, None, 0
    while True:
        audio = stream = None
        HEALTH.wait(20 if stalls else HEALTH.OPENING)
        try:
            before = time.time()
            with SOUND:
                audio = pyaudio.PyAudio()
                ready = time.time()
                number, name = pick(audio, "Input")
                stream = audio.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True, input_device_index=number, frames_per_buffer=FRAME)
            cut = cut if stalls else Cutter()    # after a short stop, a half sentence goes on where it was
            frames, NOW["headset"] = 0, number is not None
            HEALTH.log(f"listening with {name} (sound system {ready - before:.1f} s, microphone {time.time() - ready:.1f} s)")
            OPEN.set()
            if told != name:
                told = name
                send(event="mic", ok=True, name=name, headset=number is not None)
            while True:
                frame = next_frame(stream)
                frames += 1
                stalls = 0
                if number is None and frames % 330 == 0 and not cut.now and headset_here():    # about every 10 s
                    break
                s = np.frombuffer(frame, dtype=np.int16).astype(np.float32)
                level = float(np.sqrt((s * s).mean()))
                HEALTH.heard(level, cut.noise)
                over = NOW["headset"] and (mouth.private or not mouth.talking)    # with the headset, the user can talk over him
                if not on.is_set() or (mouth.busy() and not over):
                    cut.reset()
                    continue
                said = cut.feed(frame, level)
                if mouth.talking and cut.strong >= 10 and guard.clear(time.time() - len(cut.now) * FRAME / RATE):
                    mouth.stop()    # 0.3 s of real talking: he goes quiet and listens. Otherwise he waits for "Hey Bebop"
                if said:
                    HEALTH.sentences += 1
                    if heard.qsize() < 3:
                        heard.put((time.time() - len(said) / RATE / 2, said))
                    else:
                        HEALTH.log("skipped a sentence: too many are waiting")
        except Stalled:
            stalls += 1
            HEALTH.log(f"the microphone went still{' while he was talking' if mouth.busy() else ''}, opening it again")
            HEALTH.wait(HEALTH.MIC)    # closing it can hang
            if stalls >= 4:    # opening it again doesn't help, so the whole helper starts over
                HEALTH.wait(0)
                time.sleep(5)
        except Exception as e:
            stalls = 0
            HEALTH.log(f"microphone problem: {type(e).__name__}: {e}")
            HEALTH.wait(HEALTH.OPENING)
            if told != "":
                send(event="mic", ok=False, text=f"{type(e).__name__}: {e}")
                told = ""
            time.sleep(5)
        finally:
            try:
                with SOUND:
                    if stream: stream.close()
                    if audio: audio.terminate()
            except Exception:
                pass


def main():
    faulthandler.enable()    # if this ever crashes, "ears error.txt" says where
    sys.stdout.reconfigure(encoding="utf-8")
    HEALTH.log("started")
    for part in ("numpy", "comtypes", "pyaudiowpatch"):    # one after another, before anything else runs
        before = time.time()
        try:
            __import__(part)
        except Exception as e:
            HEALTH.log(f"{part} didn't load: {type(e).__name__}: {e}")
        else:
            HEALTH.log(f"loaded {part} in {time.time() - before:.1f} s")
    heard, mouth, on, write = queue.Queue(), Mouth(), threading.Event(), Writer()
    on.set()
    guard = Guard(mouth)
    threading.Thread(target=HEALTH.watch, args=(lambda: f"| hands-free {guard.on}, calls {guard.calls}, headset {NOW['headset']}, "
                                                f"mic on {on.is_set()}, needs his name: {guard.why if guard.on and not guard.clear(time.time()) else 'no'}",),
                     daemon=True).start()

    def orders():
        for line in order_lines():
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("do") == "say": mouth.say(o.get("text", ""), o.get("tag", ""))
            elif o.get("do") == "ring": mouth.ring(o.get("file", ""))
            elif o.get("do") == "hush": mouth.stop()
            elif o.get("do") == "volume": mouth.volume(o.get("at", 100))
            elif o.get("do") == "chime": mouth.chime(o.get("file", ""))
            elif o.get("do") == "ready": LINE.ready()    # an answer is coming soon
            elif o.get("do") == "free": guard.on, guard.calls = bool(o.get("on")), bool(o.get("calls"))
            elif o.get("do") == "listen": on.set() if o.get("on") else on.clear()
        end(0)    # Bebop was closed

    threading.Thread(target=orders, daemon=True).start()
    threading.Thread(target=listener, args=(heard, mouth, on, guard), daemon=True).start()
    open_until = 0.0
    while True:
        began, pcm = heard.get()
        start = HEALTH.writing = time.time()
        if on.is_set():
            LINE.ready()    # The user said something: open the voice's connection while the words are written down
        try:
            text = write(pcm)
        except Exception as e:
            HEALTH.log(f"speech to text failed: {type(e).__name__}: {e}")
            send(event="problem", text=f"hearing: {type(e).__name__}: {e}")
            continue
        finally:
            HEALTH.writing = None
        level = loudness(pcm)
        took = f"loudness {level:.0f}, {len(pcm) / RATE / 2:.1f} s of sound, {len(text.split())} words, {(time.time() - start) * 1000:.0f} ms on the {write.on}"
        if not on.is_set():
            continue
        if (mouth.talking or began < mouth.until) and own_words(text, mouth.saying):
            HEALTH.log(f"ignored: his own voice ({took})")
            continue
        if not_english(text):    # The user wants him to understand only English
            HEALTH.log(f"ignored: not English ({took})")
            continue
        rest = after_wake(text)
        if rest is None and time.time() < open_until and text.strip():
            rest = text.strip(" ,.!?-")
        called = rest is not None    # he said the name, now or a moment ago
        faint = level < SURE and guard.others > began - 2    # in a call: it could be a friend, so it needs the name
        if rest is None and not faint and guard.clear(began) and (worth_it(text) or wants_stop(text)):
            rest = text.strip(" ,.!?-")
        if rest is not None and only_hint(text):
            HEALTH.log(f"ignored: only the hint ({took})")
            continue
        if rest is not None and level < FAINT:
            HEALTH.writing = time.time()
            try:
                again = write(pcm, "")
            except Exception:
                again = ""
            finally:
                HEALTH.writing = None
            if not same_words(text, again):    # real speech gives the same words without the hint
                HEALTH.log(f"ignored: quiet, and different words the second time ({took})")
                continue
        if rest is None:
            why = "noise" if not (worth_it(text) or wants_stop(text)) else "needs his name" + (", too quiet during a call" if faint else f", {guard.why}" if guard.on and guard.why else "")
            HEALTH.log(f"ignored: {why} ({took})")
            if why != "noise" and guard.on:
                send(event="ignored", why="that was very quiet" if faint else guard.why)
            continue
        HEALTH.log(f"passed on ({took})")
        open_until = 0.0
        if wants_stop(rest):
            mouth.stop()
            send(event="stop")
        elif rest:
            send(event="heard", text=rest, named=called, took=round((time.time() - start) * 1000), long=round(len(pcm) / RATE / 2, 1), on=write.on)
        else:
            mouth.stop()
            open_until = time.time() + FOLLOW_UP + 2
            send(event="called")


if __name__ == "__main__":
    if "--play" in sys.argv:
        try:
            player()
        finally:
            end(0)
    main()
