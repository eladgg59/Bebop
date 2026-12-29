"""Your own settings for Bebop: your name, your headset and where the local model is. They are in "my settings.txt" next to this file, only on your PC.

Bebop's texts say $OWNER where your name belongs and $MODELAPP where the program with the local model belongs. fill() puts them in.
"python yours.py" asks for the settings once, "start Bebop.bat" does that on the first start.
"""
import re
from pathlib import Path

FILE = Path(__file__).parent / "my settings.txt"
START = {"name": "", "pronouns": "they", "headset": "", "server": "http://127.0.0.1:1234", "country": "us", "monthly": "20", "updates": "ask"}
TEXT = """# Bebop's settings. Change what you like, save, and restart Bebop.

# What Bebop calls you.
name = {name}

# How he talks about you: they, he or she.
pronouns = {pronouns}

# Part of your headset's name in Windows' sound settings, such as hyperx or arctis. Bebop then listens and talks through it, and you can talk over him.
# Leave it empty if you use speakers or don't know.
headset = {headset}

# Where the local model answers. LM Studio uses http://127.0.0.1:1234. For its other app, Bionic, it was http://127.0.0.1:1235.
# Write 127.0.0.1 and not localhost, because localhost costs 2 seconds each time on Windows.
server = {server}

# Your country in two letters, used to look up songs.
country = {country}

# How many shekels a month Claude may cost. 20 is about 6 dollars.
monthly = {monthly}

# ask: he looks on GitHub for a new version at every start, and asks before he installs it. off: he never looks.
updates = {updates}
"""


def load():
    got = dict(START)
    try:
        for line in FILE.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            k, eq, v = line.partition("=")
            if eq and not line.lstrip().startswith("#") and k.strip().lower() in got:
                got[k.strip().lower()] = v.strip()
    except OSError:
        pass
    got["name"] = re.sub(r"[^\w' -]", "", got["name"]).strip()[:30]
    got["country"] = got["country"].lower() if re.fullmatch(r"[A-Za-z]{2}", got["country"]) else START["country"]
    got["server"] = got["server"].rstrip("/").removesuffix("/v1") if re.match(r"https?://", got["server"]) else START["server"]
    got["monthly"] = got["monthly"] if re.fullmatch(r"\d{1,5}(?:\.\d+)?", got["monthly"]) else START["monthly"]
    return got


SET = load()
NAME = SET["name"] or "friend"
HEADSET = SET["headset"].lower()
SERVER, COUNTRY, MONTHLY = SET["server"], SET["country"], float(SET["monthly"])
APP = "Bionic" if SERVER.endswith(":1235") else "LM Studio"
PROGRAM = r"%LOCALAPPDATA%\Programs\bionic\bionic.exe" if APP == "Bionic" else r"%LOCALAPPDATA%\Programs\LM Studio\LM Studio.exe"


def fill(text):
    return text.replace("$OWNER", NAME).replace("$owner", NAME.lower()).replace("$MODELAPP", APP)


def pronouns():
    """One line for the model, because the rest of its instructions says "he"."""
    p = SET["pronouns"].lower()
    if p.startswith("he"):
        return ""
    return f"\n{NAME}'s pronouns are {'she and her' if p.startswith('she') else 'they and them'}. Use those, even where this text says he, him or his."


def ask():
    got = load()
    print("\nThree questions, then Bebop is ready. You can change the answers later in \"my settings.txt\" in the app folder.\n")
    got["name"] = input("What should Bebop call you? ").strip() or got["name"]
    got["pronouns"] = (input("Pronouns: they, he or she? (Enter = they) ").strip() or got["pronouns"]).lower()
    print("\nIf you use a headset, type a part of its name, such as hyperx. It's in Windows under Settings, System, Sound.")
    got["headset"] = input("Headset (Enter = none): ").strip()
    FILE.write_text(TEXT.format(**got), encoding="utf-8")


if __name__ == "__main__" and not FILE.is_file():
    try:
        ask()
    except (EOFError, KeyboardInterrupt):
        FILE.write_text(TEXT.format(**START), encoding="utf-8")
