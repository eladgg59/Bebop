"""Bebop's three small sounds: heard, done and failed. ears.py plays them as loud as his voice, and only while he's silent.

The files in the folder "sounds" were made with "python sounds.py". The user may put other .wav files with the same names there."""
import math
import pathlib
import re
import struct
import wave

FOLDER = pathlib.Path(__file__).resolve().parent / "sounds"
# each note: when it starts, how long it takes to fade, how high, how loud
NOTES = {"heard": [(0, .09, 1175, .34)], "done": [(0, .10, 784, .30), (.075, .17, 1175, .34)], "failed": [(0, .12, 392, .40), (.10, .20, 294, .42)]}
WAIT = 450    # ms: "heard" only comes if he needs longer than this, otherwise the answer is the sign
SAID = re.compile(r"(?:(?:turn|switch) (on|off) (?:(?:the |your |my )?(?:small |little |bebop )?(?:sounds?(?: effects?)|chimes?|beeps?)|(?:your|the small|the little|your small|your little) sounds)|(?:turn|switch) (?:the |your )?(?:small |little )?(?:sound effects?|chimes?|beeps?) (on|off)|(?:the |your )?(?:small |little )?(?:sound effects?|chimes?|beeps?) (on|off)|(stop|no more) (?:the |your )?(?:sound effects?|chimes?|chiming|beeps?|beeping))")


def wants(line):
    """"on", "off" or "". "Sound off" stays what it was: the PC's own sound."""
    import actions
    m = SAID.fullmatch(actions.plain(line).strip(" ?!."))
    return "" if not m else "off" if m[4] else next(g for g in m.groups()[:3] if g)


def make(folder=FOLDER, rate=48000):
    folder.mkdir(exist_ok=True)
    for name, notes in NOTES.items():
        long = max(at + fade * 1.6 for at, fade, _, _ in notes)
        out = bytearray()
        for i in range(int(long * rate)):
            v = 0.0
            for at, fade, high, loud in notes:
                t = i / rate - at
                if t >= 0:
                    v += loud * min(1, t / .004) * math.exp(-t / fade * 3.2) * (math.sin(math.tau * high * t) + .18 * math.sin(math.tau * 2 * high * t))
            v *= min(1, (long - i / rate) / .02)
            out += struct.pack("<hh", *[round(max(-1, min(1, v)) * 32000)] * 2)
        with wave.open(str(folder / f"{name}.wav"), "wb") as f:
            f.setnchannels(2); f.setsampwidth(2); f.setframerate(rate); f.writeframes(out)


if __name__ == "__main__":
    make()
