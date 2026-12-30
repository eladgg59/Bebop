"""What Bebop can do on the PC, and how he understands typed commands.

Every action here is instant and needs no AI model. Anything else goes
to the local Qwen model, which can chat or use the tools in hands.py.
Nothing here deletes, sends, buys, installs or shuts anything down.
"""
import yours
import ctypes
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

import places
import player

WIN = sys.platform == "win32"
# 127.0.0.1 and not "localhost": Windows tries localhost over IPv6 first, which costs about 2 s on every request
LOCAL_URL = yours.SERVER + "/v1/chat/completions"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))    # straight to this PC, no proxy lookup
MODEL_FILES = [Path(__file__).parent.parent / "model.txt"]

SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "github": "https://github.com",
    "claude": "https://claude.ai", "chatgpt": "https://chatgpt.com",
    "twitch": "https://www.twitch.tv", "reddit": "https://www.reddit.com",
}
# what the title of a tab looks like when one of these sites is in it
TITLES = {"youtube": r"(?:^|[-–—] )YouTube(?= [-–—] |$)(?!.*\bGoogle\b)", "google": r"^Google(?= [-–—] |$)", "gmail": r"[-–—] Gmail\b|^Gmail\b", "github": r"\bGitHub\b(?!.*\bGoogle\b)",
          "claude": r"(?:^|[-–—] )Claude(?= [-–—] |$)", "chatgpt": r"\bChatGPT\b(?!.*(?:Google|YouTube))", "twitch": r"(?:^|[-–—] )Twitch(?= [-–—] |$)",
          "reddit": r"^Reddit\b|[-–—:] Reddit\b| : r/\w", "apple music": r"\bApple\W{1,2}Music\b(?!.*(?:Google|YouTube))"}
# Windows key codes for the media and volume keys
KEYS = {"mute": 0xAD, "down": 0xAE, "up": 0xAF, "next": 0xB0, "previous": 0xB1, "play": 0xB3}


MUSIC = "https://music.apple.com"
MUSIC_NAMES = ("music", "apple music", "spotify", "my music", "some music", "apple music on google", "apple music on chrome",
               "apple music in chrome")    # The user uses Apple Music, so "Spotify" means that too


def chrome():
    """Where Google Chrome is, or None."""
    if not WIN:
        return None
    import winreg
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe").strip('"')
            if Path(path).is_file():
                return path
        except OSError:
            pass
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        path = Path(os.environ.get(var) or "?", "Google", "Chrome", "Application", "chrome.exe")
        if path.is_file():
            return str(path)
    return None


def first_video(search):
    """(address, title) of YouTube's first result, or None. Then the results page is opened instead."""
    import urllib.parse
    req = urllib.request.Request("https://www.youtube.com/results?search_query=" + urllib.parse.quote(search),
                                 headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=4) as r:
            page = r.read(3_000_000).decode("utf-8", "ignore")
    except (OSError, ValueError):
        return None
    m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
    if not m:
        return None
    t = re.search(r'"title":\{"runs":\[\{"text":("(?:[^"\\]|\\.)*")', page[m.end():m.end() + 6000])
    try:
        title = json.loads(t[1]) if t else search
    except ValueError:
        title = search
    return "https://www.youtube.com/watch?v=" + m[1], title


def find_song(search, country=yours.COUNTRY):
    """{title, artist, url} of the song that fits best in Apple's own catalogue, or None."""
    import urllib.parse
    import videos
    url = "https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": search, "entity": "song", "limit": 10, "country": country})
    try:
        with urllib.request.urlopen(url, timeout=6) as r:
            found = json.load(r).get("results") or []
    except (OSError, ValueError):
        return None
    found = [s for s in found if s.get("trackId") and s.get("trackName")]
    fits = lambda s: videos.score(search, f"{s['trackName']} {s.get('artistName', '')}")
    best = max(found, key=fits, default=None)    # the first of equals, and Apple puts the best known first
    if not best or fits(best) < .7:
        return None
    return {"title": best["trackName"], "artist": best.get("artistName", ""), "url": f"{MUSIC}/{country}/song/{best['trackId']}"}


def open_music(search=""):
    """Opens Apple Music, on a search if there is one."""
    import urllib.parse
    return in_chrome(MUSIC + ("/search?term=" + urllib.parse.quote(search) if search else ""))


def site_of(name):
    """The site that a name means: "the YouTube tab" is youtube, "spotify" is apple music. Empty if it's none he knows."""
    name = re.sub(r"^(?:the|my) | (?:tab|page|site|website)$", "", re.sub(r"\byou tube\b", "youtube", " ".join(str(name).lower().split()).strip(" .!?")))
    name = re.sub(r"^(?:the|my) | (?:on|in) (?:google )?chrome$", "", name)
    return "apple music" if name in MUSIC_NAMES else name if name in SITES else ""


def site_url(site):
    return MUSIC if site == "apple music" else SITES[site]


def nice(site):
    return {"youtube": "YouTube", "github": "GitHub", "chatgpt": "ChatGPT", "apple music": "Apple Music"}.get(site, site.capitalize())


def in_tab(site, title):
    """True if a tab with this title has the site in it."""
    title = re.sub(r"^\W*(?:\(\d[\d,.]*\+?\)\s*)?[\u200e\u200f]*", "", title)
    return bool(re.search(TITLES[site], title))


def in_chrome(url):
    """Opens a page in Google Chrome. Without Chrome it uses the normal browser."""
    import subprocess
    about("browser")
    try:
        path = chrome()
        if path:
            subprocess.Popen([path, url])
            return True
    except OSError:
        pass
    return webbrowser.open(url)


def set_mute(on):
    """Turns the PC's sound off or on. The mute key only switches, so "unmute" could mute it. Returns False if it didn't work."""
    if not WIN:
        return False
    try:
        import comtypes
        from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
        from ctypes import POINTER, c_int, c_uint, c_ulong, c_void_p
        skip = lambda name: COMMETHOD([], HRESULT, name)    # not used, but every method before the ones we need must keep its place

        class Volume(IUnknown):
            _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
            _methods_ = [skip(n) for n in ("RegisterControlChangeNotify", "UnregisterControlChangeNotify", "GetChannelCount", "SetMasterVolumeLevel", "SetMasterVolumeLevelScalar", "GetMasterVolumeLevel",
                                           "GetMasterVolumeLevelScalar", "SetChannelVolumeLevel", "SetChannelVolumeLevelScalar", "GetChannelVolumeLevel", "GetChannelVolumeLevelScalar")] + [
                COMMETHOD([], HRESULT, "SetMute", (["in"], c_int, "on"), (["in"], c_void_p, "who")),
                COMMETHOD([], HRESULT, "GetMute", (["in"], POINTER(c_int), "on"))]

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
        device, raw, now = POINTER(Device)(), c_void_p(), c_int()
        comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), Devices).GetDefaultAudioEndpoint(0, 1, ctypes.byref(device))
        device.Activate(ctypes.byref(Volume._iid_), 23, None, ctypes.byref(raw))
        volume = ctypes.cast(raw, POINTER(Volume))
        volume.SetMute(int(on), None)
        volume.GetMute(ctypes.byref(now))
        return bool(now.value) == bool(on)
    except Exception:
        return False


def press(key, times=1):
    if not WIN:
        return False
    for _ in range(times):
        ctypes.windll.user32.keybd_event(KEYS[key], 0, 0, 0)
        ctypes.windll.user32.keybd_event(KEYS[key], 0, 2, 0)
    return True


# "open the game" is something he sees or just talked about, not a program with that word in its name, like Windows' Game Bar
VAGUE = re.compile(r"(?:(?:the|this|that|my|a|an) )?(?:(?:first|second|third|fourth|last|top|bottom|next|other|same|new|big|small) .*|(?:(?:first|second|third|last|top|bottom|next|other|same) )?(?:games?(?! ?(?:bar|pass)\b)|apps?|programs?|application|pages?|files?|folder|"
                   r"thing|one|it|this|that|link|picture|image|photo|message|library|menu|button|results?|post|profile)(?: .*)?)")


def steam_search(q):
    """Searches the store inside the Steam program."""
    return steam_page("https://store.steampowered.com/search/?term=" + urllib.parse.quote(q))


def steam_library():
    """Shows his games inside the Steam program."""
    return steam_page("", "steam://nav/games")


def steam_page(address, url=""):
    """Opens a page of the store inside the Steam program, and starts Steam if it's closed."""
    url = url or "steam://openurl/" + address
    try:
        if not WIN:
            return False
        os.startfile(url)
        return True
    except OSError:
        return False


def start_menu():
    """Every program shortcut in the Start menu, by lower-case name."""
    found = {}
    for var in ("PROGRAMDATA", "APPDATA"):
        base = os.environ.get(var)
        if not base:
            continue
        for link in Path(base, "Microsoft", "Windows", "Start Menu", "Programs").rglob("*.lnk"):
            name = link.stem.lower()
            if "uninstall" not in name:
                found.setdefault(name, link)
    return found


def open_app(name, by_sound=False):
    """Opens a site or an installed program. Returns its name, or None."""
    name = name.lower().strip(" .!?")
    if name in MUSIC_NAMES:
        return "Apple Music" if open_music() else None
    if name in SITES:
        about("browser")
        webbrowser.open(SITES[name])
        return {"youtube": "YouTube", "github": "GitHub", "chatgpt": "ChatGPT"}.get(name, name.capitalize())
    if not WIN or not name:
        return None
    simple = {"calculator": "calc.exe", "notepad": "notepad.exe", "settings": "ms-settings:",
              "task manager": "taskmgr.exe", "files": "explorer.exe", "file explorer": "explorer.exe",
              "downloads": str(Path.home() / "Downloads")}
    try:
        if name in simple:
            about(name)
            os.startfile(simple[name])
            return name.capitalize()
        for fresh in (False, True):    # not found: look again, it may have just been installed
            apps = {**store_apps(fresh), **start_menu()}
            hit = best_app(name, apps)
            if not hit and name == "claude code":    # part of the Claude app
                hit = best_app("claude", apps)
                if not hit:
                    webbrowser.open(SITES["claude"])
                    return "Claude"
            if hit:
                about(hit)
                if isinstance(apps[hit], Path):
                    os.startfile(str(apps[hit]))
                    return apps[hit].stem
                import subprocess
                subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + apps[hit][1]])
                return apps[hit][0]
    except OSError:
        return None
    if name in WEB_TOO:
        about("browser")
        webbrowser.open(WEB_TOO[name])
        return name.capitalize() + " in the browser"
    alike = None if by_sound else sounds_like(name, [*SITES, "claude code", "apple music", *simple, *WEB_TOO, *apps])
    return open_app(alike, True) if alike else None


def sounds_like(name, known):
    """The program or site whose name sounds the same: speech recognition writes "Crud Code" for Claude Code."""
    import videos
    if len(name) < 4:
        return None
    if name == "bonic":    # what speech recognition makes of it
        name = "bionic"
    ok = [k for k in set(known) if not re.search(r"install|setup|remove|update|repair|reset|recovery", k, re.I) and len(k) >= 4]
    best = sorted(((videos.alike(name, k), k) for k in ok), reverse=True)[:2]
    if not best or best[0][0] < .75 or (len(best) > 1 and best[0][0] - best[1][0] < .04):
        return None    # nothing close, or two that are just as close
    return best[0][1]


WEB_TOO = {"whatsapp": "https://web.whatsapp.com", "telegram": "https://web.telegram.org", "discord": "https://discord.com/app"}
STORE = {"apps": None, "at": 0.0}


def clean_name(name):
    """Store apps can have invisible marks in their names, like WhatsApp does."""
    return " ".join(re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]", "", name).split())


def store_apps(fresh=False):
    """Everything in the Start menu's full list, Microsoft Store apps too: {lower-case name: (name, app id)}."""
    if STORE["apps"] is not None and (not fresh or time.time() - STORE["at"] < 300):    # asking Windows again takes over a second
        return STORE["apps"]
    if not WIN:
        return {}
    import subprocess
    found = {}
    try:
        out = subprocess.run(["powershell.exe", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                              "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"], capture_output=True, encoding="utf-8",
                             errors="replace", stdin=subprocess.DEVNULL, timeout=20, creationflags=0x08000000).stdout
        got = json.loads(out.strip().lstrip("\ufeff") or "[]")
        for a in got if isinstance(got, list) else [got]:
            name, ident = clean_name(str(a.get("Name") or "")), str(a.get("AppID") or "")
            if name and ident and "uninstall" not in name.lower() and not re.match(r"https?:", ident):
                found.setdefault(name.lower(), (name, ident))
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    STORE["at"] = time.time()
    if found or STORE["apps"] is None:
        STORE["apps"] = found
    return STORE["apps"]


COMMON = {"settings", "store", "home", "files", "downloads", "photos", "camera", "mail", "clock", "maps", "weather", "phone", "news", "music", "movies", "people", "calendar", "search", "menu", "page", "list"}
NAMED_APP = re.compile(r"\b(?:go(?: back)? to|open(?: up)?|start(?: up)?|launch|switch to|use|in|into|on|inside|from) (?:the |my )?")


def named_program(text):
    """A program on this PC that a sentence sends him to, by its exact name: "steam" in "go to Steam and click library". "" without one."""
    t, apps = " ".join(re.sub(r"[^\w ]", " ", text.lower()).split()), None
    for m in NAMED_APP.finditer(t):
        words = t[m.end():].split()[:3]
        for n in range(len(words), 0, -1):
            name = " ".join(words[:n])
            if len(name) < 3 or name in COMMON or site_of(name):
                continue
            if name in ("notepad", "calculator", "task manager", "file explorer"):
                return name
            if apps is None:
                apps = {**store_apps(), **start_menu()}
            if name in apps or f"google {name}" in apps:
                return name
    return ""


def installed(name):
    """Is there a program with this name on the PC?"""
    return name.lower() in ("notepad", "calculator", "task manager", "file explorer") or bool(best_app(name.lower(), {**store_apps(), **start_menu()}))


def best_app(name, apps):
    """The app he means: the exact name, then one that starts with it, has it as a word, or sounds the same."""
    squash = lambda s: re.sub(r"[\W_]+", "", s)
    want = squash(name)
    if not want:
        return None
    for fits in (lambda a: a == name, lambda a: squash(a) == want, lambda a: a.startswith(name),
                 lambda a: re.search(rf"\b{re.escape(name)}\b", a), lambda a: len(want) > 3 and squash(a).startswith(want)):
        hits = sorted(filter(fits, apps), key=len)
        if hits:
            return hits[0]
    import difflib
    near = difflib.get_close_matches(want, [squash(a) for a in apps], 1, .84) if len(want) > 4 else []
    return next((a for a in apps if near and squash(a) == near[0]), None)


UNITS = {"s": 1, "m": 60, "h": 3600}


ANSWERED = {}    # the model we asked for -> the model that the server says answered


def current_model():
    """The exact name of the model he runs on."""
    name = model_name()
    return ANSWERED.get(name, name)


MORE = re.compile(r"(?:\b(?:and|then)\b|,)\s+(?:then |also )?(?:open|close|click|play|pause|turn|make|type|write|put|set|search|switch|scroll|"
                  r"press|go|find|look|lower|raise|mute|unmute|skip|start|stop|add|lock|take|remind|tell|show)\b")


def just_stop(text):
    t = re.sub(r"^(hey |ok |okay )?bebop[, ]+", "", text.lower().strip()).strip(" .!?")
    if t in ("stop", "stop it", "stop that", "cancel", "cancel that"):
        return True
    return bool(re.fullmatch(r"(?:stop|cancel)(?: (?:it|that|this|now|already|doing that|what you're doing|whatever you're doing))*", re.sub(r"^you ", "", plain(text))))    # "Can you stop?" once turned the sound on


def hush(text):
    """"Shut up": he should only be quiet. The model once wanted to close a program for it."""
    t = " ".join(re.sub(r"[^a-z' ]", " ", text.lower()).split())
    return bool(re.fullmatch(r"(?:(?:hey|ok|okay|bebop|oh|just|please|can you|will you|god|man|dude|bro)\s+)*(?:(?:shut up|shut it|be quiet|hush|silence|zip it|shush|stop talking|quit talking|enough talking)(?:\s+(?:please|now|already|bebop|man|dude|bro))*\s*)+", t))


CHATTER = set("yeah yes yep yup no nope nah well that's thats it okay ok good great nice cool fine right alright all thanks thank you ty bud buddy man bro dude lol haha ha heh hmm hm mm mhm uh huh um oh wow damn "
              "god so really need worries problem love perfect awesome sweet bye goodnight night and but then just is that's exactly true wait bebop breh bruh".split())


def chatter(text, before=""):
    """Only small words, such as "yeah, well, that's it" or "no no no need": nothing to do on the PC. Not after a question of his: then "yes" is an answer."""
    words = re.findall(r"[a-z']+", text.lower().replace("’", "'"))
    return bool(words) and set(words) <= CHATTER and not before.rstrip().endswith("?")


FILLER = re.compile(r"^(?:eh|uh|um|umm|er|hmm|no|nah|actually|okay|ok|hey|hi|hello|yo|so|well|alright|please|bebop|can you|could you|can u|would you|will you|i want you to|i need you to|i'd like you to|now|just|go ahead and|try to|look at (?:my|the) screen(?: and)?)\b[,.! ]*", re.I)


# a sentence that breaks off: "Okay, so I think I'm like". He was thinking, or talking to somebody else
CUT_OFF = re.compile(r"\b(?:(?:i'm|i am|was|were|be|just|it's|is|are|and|so) like|(?<!think )(?<!hope )(?<!guess )(?<!said )(?<!told you )(?<!even )so|such as|and|but|because|cause"
                     r"|(?<!want )(?<!have )(?<!need )(?<!love )(?<!like )(?<!going )(?<!used )(?<!got )(?<!able )(?<!supposed )to|the|a|an|i'm|i am|if|or|my|your|than|we're|they're)$")
BARE = re.compile(r"(?:(?:can|could|will|would) you|tell me|show me|give me|i want(?: to| you to)?|i need(?: to| you to)?|let me|let's)")
ASKING = re.compile(r"(?:what|who|whose|where|when|why|how|which|is|are|am|was|were|do|does|did|can|could|will|would|should|have|has|tell|explain|show|give|let|remind|help|say|read|check|roast|i want|i need|i'd like)\b")


def unfinished(text):
    """Did this spoken sentence break off before it asked for anything? Then he stays quiet instead of guessing."""
    t = " ".join(re.sub(r"[^\w' ]", " ", text.lower().replace("’", "'")).split())
    if re.search(r"\bbebop\b", t) or text.rstrip().endswith("?"):
        return False
    t = plain(t)
    return bool(BARE.fullmatch(t)) or bool(CUT_OFF.search(t)) and len(t.split()) > 2 and not ASKING.match(t) and not parse(text)


# words that say it isn't something to look for on the web: talk ("open your mouth"), his own files and places on this PC
NOT_WEB = re.compile(r"\b(?:you|your|yours|me|my|mine|i|i'm|we|us|our|he|she|him|her|them|they|it|this|that|these|those|up|here|there|where|which|who|what|when|if|because|mouth|eyes|door|window|windows|tabs?|files?|folders?|documents?|settings?|chats?|channel|server|dms?|messages?|mails?|emails?|calls?|password|passwords)\b")


def on_web(line, name):
    """What to search on Google when nothing on this PC is called that ("open venom dunking on spiderman"), or ""."""
    said = re.sub(r"^(?:open|launch)(?: up)? ", "", plain(line).replace("’", "'"))
    if NOT_WEB.search(said) or NOT_WEB.search(name.lower()) or MORE.search(said):
        return ""
    return meant(re.sub(r"^google (?:search )?(?:for )?(?!(?:drive|docs|maps|earth|play|photos|translate|calendar|sheets|slides|meet|home|classroom|account|search)\b)", "", name, flags=re.I).strip())


def asks_him(text):
    """Is it a question or a request, and not just something he says? Right after "shut up" only these get an answer."""
    t = plain(text).replace("’", "'")
    return "?" in text or bool(re.search(r"\bbebop\b", text, re.I)) or bool(ASKING.match(t)) or bool(hello(text) or new_chat(text) or parse(text))


def plain(text):
    """The request without the polite words around it: "Okay, can you go to Discord?" becomes "go to discord"."""
    t = " ".join(text.lower().split()).strip(" .!?,")
    while True:
        rest = FILLER.sub("", t, count=1)
        if not rest or rest == t:
            return re.sub(r"[ ,]+(?:please|for me|bebop)$", "", t)
        t = rest


FOREIGN = re.compile(r"[\u0400-\u06ff\u0900-\u0dff\u0e00-\u0e7f\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\ufb1d-\ufb4f]")    # Hebrew, Arabic, Russian, Chinese and so on


NOT_ENGLISH = {
    "Dutch": "nee dat niet het een ik je jij wij van voor maar ook wel goed heb hebt naar wat hoe zijn deze",
    "German": "nein das nicht ist und ich du wir für aber auch habe der eine mit kein was wie sind sehr",
    "French": "non je ne pas est les des une vous nous pour avec mais oui c'est ça très suis dans que",
    "Portuguese": "não vou você seu sua para uma que da é está meu minha muito obrigado isso sair eu entendido mas",
    "Spanish": "el los las que está para pero muy también gracias una por como estoy eso qué sí bien"}


def other_language(text):
    """Did he answer in Dutch, German, French or Spanish? It happened after "was dat hard". Names and titles in quotes don't count."""
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.sub(r"[\"“][^\"”]*[\"”]", " ", text.lower()))
    english = sum(w in ("the", "is", "are", "you", "it", "to", "and", "of", "i", "that", "in", "it's", "i'm", "for", "your", "on", "a", "with") for w in words)
    hits = max(sum(w in own.split() for w in words) for own in NOT_ENGLISH.values())
    return hits >= 2 and hits > english and hits >= len(words) * .35


def not_english(text):
    """True if it's more in Hebrew letters (or another alphabet) than in English ones. A Hebrew name in an English sentence is fine."""
    return len(FOREIGN.findall(text)) > len(re.findall(r"[a-z]", re.sub(r"\bbebop\b|https?://\S+", "", text.lower())))


def small_talk(text):
    """Things people say while he's busy, which are no new request."""
    t = " ".join(re.sub(r"[^a-z' ]", " ", text.lower()).split())
    return bool(hello(text)) or bool(re.fullmatch(r"(?:(?:hello|hey|hi|yo|ok|okay|yes|yeah|yep|nice|cool|wow|thanks|thank you|good|great|bebop|please|hurry up|come on|"
                                                  r"what are you doing|well) ?)+", t))


def hello(text):
    """The answer to "can you hear me?" and the like, which need no model. Empty for anything else."""
    t = re.sub(r"^(hey |ok |okay )?bebop\s+", "", " ".join(re.sub(r"[.!?,]+", " ", text.lower()).split()))
    t = re.sub(r"^(hey|hi|hello|yo|ok|okay|so)\s+(?=\w)", "", re.sub(r"\s+(now|bebop|or not|right now)$", "", t))
    if re.fullmatch(r"(?:can|could|do) (?:you|u|ya) hear me|you hear me|are (?:you|u) (?:there|here|listening|awake)|you there", t):
        return "Yep, I hear you."
    return ""


def new_chat(text):
    """True if he asks to start the conversation over. Only whole sentences count, so "delete the chat with Dan" doesn't."""
    t = re.sub(r"^(hey |ok |okay )?bebop[, ]+", "", re.sub(r"[.!?,]+", " ", text.lower()).strip())
    t = re.sub(r"^(please|can you|could you|can u|ok|okay)\s+", "", re.sub(r"\s+(please|now|bebop)$", "", " ".join(t.split())))
    what = r"(?:the |this |your |our |my )?(?:chat|conversation|context|memory|chat memory|chat context|chat history)"
    return bool(re.fullmatch(rf"(?:reset|clear|refresh|restart|wipe|forget) {what}|(?:start |open |make |create |begin )?(?:me )?(?:a )?(?:brand )?new (?:chat|conversation)|reset|start over|"
                             r"reset yourself|forget (?:everything|all of that|all that|what we talked about|what i said)", t))


TAB = r"(?:(?:this|that|the|my|current|the current) )?"


def meant(words):
    """Claude sounds just like cloud, so "cloud api" was Claude. "Google cloud api" stays."""
    return re.sub(r"(?<!google )\bcloud(?='?s? (?:api|ai|code|haiku|sonnet|opus|fable|console|desktop app)\b)", "claude", words)


def browser(t):
    """(what to do, site) for simple things in the browser, or None."""
    t = re.sub(r"\bhome ?page\b|\bmain page\b", "home", t.replace("you tube", "youtube"))
    t = re.sub(r"(?: in| on| of)? (?:the |my )?(?:browser|chrome|google chrome)$", "", t)
    sites = "|".join(SITES)
    f = re.sub(r"\bfull ?-?screen\b", "fullscreen", t)
    what = rf"(?: (?:the|this|that|my))?(?: (?:{sites}))?(?: (?:video|player|it|this|that|page|tab|window))?"
    if re.fullmatch(rf"(?:exit|leave|close|quit|stop|end|undo|get out of|go out of|turn off|un)(?: the)? ?fullscreen{what}|(?:minimi[sz]e|shrink) (?:the |this )?(?:youtube )?video"
                    rf"|make (?:the |this )?(?:youtube )?(?:video|player) (?:smaller|small|normal)(?: again)?|(?:take|get){what} out of fullscreen", f):
        return "exit_fullscreen", ""
    if re.fullmatch(rf"(?:(?:go|make|put|turn|set|open|play|watch|enter|do|show|maximi[sz]e)\b{what} ?(?:to |in |into |on )?)?fullscreen{what}(?: mode)?|(?:maximi[sz]e|enlarge)(?: the| this| my)?(?: youtube)? (?:video|player)"
                    rf"|make (?:the |this )?(?:youtube )?(?:video|player) (?:bigger|big|larger)", f):
        return "fullscreen", ""
    if re.fullmatch(rf"close {TAB}(?:(?:{sites}) )?(?:tab|page|stab|stub|tub|tap)(?: again| too| as well)?|close (?:the )?tabs", t) or \
            (re.fullmatch(r"close(?: it| this| that)?(?: one)? (?:again|too|as well)|close (?:another|one more)(?: one)?", t) and OPENED["name"] == "browser" and time.time() - OPENED["at"] < 60):
        return "close_tab", ""
    m = re.fullmatch(rf"(?:open |make |start )?(?:up )?(?:a |another )?new (?:({sites}) )?tab(?: (?:with|for|on|of|to|in) ({sites}))?", t) \
        or re.fullmatch(rf"open (?:up )?({sites})(?: home)? in (?:a |another )?new (tab)", t)
    if m:
        return "new_tab", m[1] or m[2] or ""
    if re.fullmatch(rf"(?:reopen|restore|bring back) {TAB}(?:last |closed )*tab|undo (?:the )?close(?: tab)?", t):
        return "reopen_tab", ""
    m = re.fullmatch(r"(?:go to |switch to |open )?(?:the )?(next|previous|last|other) tab", t)
    if m:
        return ("previous_tab" if m[1] in ("previous", "last") else "next_tab"), ""
    if re.fullmatch(r"(?:go |click )?back(?: a page| one page)?|go to the (?:previous|last) page|previous page", t):
        return "back", ""
    if re.fullmatch(r"go forward(?: a page| one page)?|next page|go to the next page", t):
        return "forward", ""
    if re.fullmatch(rf"(?:refresh|reload)(?: {TAB}(?:page|tab|site|website|youtube))?", t):
        return "refresh", ""
    m = re.fullmatch(rf"(?:(?:go|get|take me|bring me)(?: back)? (?:to )?|open )?(?:the |my )?(?:({sites})(?:'s)? )?home(?: (?:of|on) ({sites}))?", t)
    if m and (m[1] or m[2] or t != "home"):
        return "home", m[1] or m[2] or ""
    if re.fullmatch(rf"(?:delete|clear|erase|remove|empty)(?: (?:what's|what is|the text|everything|what i (?:wrote|typed)) (?:in|on|from))? (?:the |my |this )?(?:(?:{sites}) )?"
                    r"search(?: ?(?:bar|box|text|field|query))?", t):
        return "clear_search", ""
    return None


def new_favorite(text):
    """"My favorite playlist is Gym" -> "Gym", otherwise ""."""
    m = re.match(r"(?:.*\b)?my (?:fav(?:ou?rite)? )?playlist(?:'s name| name)? is (?:called |named )?(.+?)[ .!]*$", " ".join(text.split()), re.I)
    return m[1] if m and len(m[1]) <= 60 else ""


def copy_chat(text):
    """Does he want the text of the Conversation panel on the clipboard?"""
    where = r"(?:the |our |this |your )?(?:whole |entire )?(?:conversation|chat)"
    return bool(re.fullmatch(rf"copy (?:(?:the |all the |all )?(?:text|everything|messages?|words)(?: that's| that is)? (?:in|inside|from|of|inside of) )?{where}(?: panel| box)?", plain(text)))


def asks_favorite(text):
    """"Do you know my playlist?" """
    t = plain(text).replace("’", "'")
    return bool(re.fullmatch(r"(?:do you (?:know|remember|have)|what(?:'s| is| was)|which(?: one)? is|tell me)(?: (?:what|which))?(?: (?:the )?name of)? my (?:fav(?:ou?rite)? )?playlist(?:'s name| name| is| called)?", t))


ENDS = "com|net|org|io|ai|co|gov|edu|tv|gg|me|dev|app|info|biz|il|uk|de|fr|eu|us|ca|xyz|shop|store|online|site|live|news|wiki|fm|be|to|cc"
ADDRESS = re.compile(rf"(?:open(?: up)?|go to|visit|take me to|bring me to|navigate to|load|show me)(?: the)?(?: (?:web ?site|web ?page|site|page|address|link|url))? ((?:https?://)?(?:[a-z0-9-]+\.)+(?:{ENDS})(?::\d+)?(?:[/?#]\S*)?)(?: (?:in|on|with) (?:the |my )?(?:google |web )?(?:chrome|browser|google|internet)| in a new tab)?", re.I)


def web_address(text):
    """The address in "open myaccount.google.com/apppasswords", with its capitals, or ""."""
    line = re.sub(r"^([Oo]pen|[Vv]isit)(?!AI|Table|Sea|Source|Street)(?=[A-Z][\w-]*(?:\.| dot )\w)", r"\1 ", " ".join(text.split()).strip(" .!?,"))    # "OpenChess.com"
    line = re.sub(r"\b(?:ch[aeu]s+ts?|ches|jess|chass)(?=(?:\.| dot )com\b)", "chess", line, flags=re.I)    # how his ears write chess.com
    spoken = re.sub(rf"(?<=\w) dot (?=(?:\w+ dot )*(?:{ENDS})\b)", ".", line, flags=re.I)
    spoken = re.sub(rf"(?<=\w) dot (?=[\w-]+\.)", ".", re.sub(rf"(\.(?:{ENDS})) slash (?=\w)", r"\1/", spoken, flags=re.I), flags=re.I)
    while True:    # the polite words in front
        rest = FILLER.sub("", spoken, count=1)
        if not rest or rest == spoken:
            break
        spoken = rest
    m = ADDRESS.fullmatch(re.sub(r"[ ,]+(?:please|for me|bebop)$", "", spoken, flags=re.I))
    return m[1] if m else ""


TO_WATCH = r"(?:something|anything|whatever|(?:a|some|any|one|another)(?: \w+)? (?:youtube )?videos?|one|another(?: one)?|a \w+ one)(?: else)?(?: (?:good|nice|fun|funny|cool|random|new|interesting))*(?: (?:you (?:like|want|think)|i(?:'d| would|'ll)? (?:like|enjoy)))?"
FROM_HOME = r"(?: (?:on|from|for|off|in|at)(?: (?:the|my|this))?(?: youtube(?:'s)?)?(?: (?:main|home|front|start)(?: ?page)?| homepage| recommendations?| recommended| feed| page| youtube))"
PICKS = re.compile(rf"(?:pick|choose|find|put(?: on)?|play|show|get|give|recommend|suggest|open|start)(?: me)?(?: on)? {TO_WATCH}(?P<more>(?: (?:for (?:me|us)|to watch|on)| to play)*{FROM_HOME}?(?: (?:for (?:me|us)|to watch))*)|(?:what|which video) should (?:i|we) watch(?P<watch>(?: now| today| next| on youtube)*)")


ANOTHER = re.compile(r"(?:(?:pick|choose|put on|play|show me) )?(?:another|a different|something else|the next)(?: one| video)?|not (?:this|that) one|(?:no )?i don'?t (?:like|want) (?:it|this|that)(?: one)?")


def pick_video(text, earlier=()):
    """Should he choose a video himself: "put something from my main page", or "put whatever" right after talk about YouTube?"""
    t = " ".join(re.sub(r"[^\w' ]", " ", plain(text).replace("’", "'").replace("you tube", "youtube")).split())
    t = re.sub(r"^(?:(?:no|here|okay|ok|so|then|and|well|just|yeah|can you|please)\s+)+", "", t)
    m = PICKS.fullmatch(re.sub(r" (?:please|now|then|bebop)$", "", t))
    if not m or re.search(r"\b(?:song|music|playlist|game|netflix|movie)\b", t):
        return False
    return m["watch"] is not None or bool(re.search(r"\b(?:youtube|video|watch|main ?page|home ?page|front ?page|feed|recommend\w*)\b", t)) \
        or any(re.search(r"\b(?:youtube|watch|videos?)\b", str(e), re.I) for e in list(earlier)[-4:])


OPENED = {"name": "", "at": 0.0}    # what he opened or used last, for "maximize it"


def about(name):
    """Remembers which window "it" is: "browser", or the name of a program."""
    OPENED.update(name=name, at=time.time())


def window(t):
    """(maximize, minimize or restore, which window) for the size of a window, or None. The window is "" for "it"."""
    t = t.replace("you tube", "youtube").replace("minimise", "minimize").replace("maximise", "maximize")
    way = name = None
    m = re.fullmatch(r"(?:click|press|hit|tap|use|push)(?: on)? (?:the |that )?(?:little |small |big )?(square|maximize|line|minus|dash|minimize)(?: (?:button|icon|sign|thing))*(?: (?:at|in|on) the (?:top|corner|top right|right)(?: corner)?)?"
                     r"(?:,? (?:and |to |so you )(?:maximize|minimize|make|can maximize)(?: (.+?))?(?: (?:bigger|big|smaller|full))?|(?: (?:on|of|in|for) (.+))?)", t)
    if m:
        way, name = "maximize" if m[1] in ("square", "maximize") else "minimize", m[2] or m[3] or ""
    m = m or re.fullmatch(r"(maximize|enlarge|expand|minimize|restore|unmaximize|un-maximize)(?: (.+?))?(?: (?:to|with|using) .+)?", t)
    if m and not way:
        way, name = {"enlarge": "maximize", "expand": "maximize", "unmaximize": "restore", "un-maximize": "restore"}.get(m[1], m[1]), m[2] or ""
    if not m:
        m = re.fullmatch(r"(?:make|get|put|have) (.+?) (?:(bigger|big|larger|as big as (?:possible|it can|you can)|fill the (?:whole )?screen|on the whole screen|maximized)|(smaller|small|normal|normal size|back to normal(?: size)?)|(minimized))(?: again)?", t)
        if not m:
            return None
        way, name = "maximize" if m[2] else "restore" if m[3] else "minimize", m[1]
    name = None if MORE.search(t.replace(", make", "")) else window_name(name)
    return None if name is None else (way, name)


def window_name(name):
    """The window the user means: "browser", "" for "it", or a program's name. None if it can't be a window."""
    name = re.sub(r"^(?:up )?(?:the|this|that|my|a) ", "", name.strip())
    page = bool(re.search(r"\b(?:tab|page|browser)$", name))
    name = re.sub(r"(?:^| )(?:tab|page|window|app|application|program|screen|one|now)$", "", re.sub(r"^(?:whole|entire|current|open) ", "", name)).strip()
    if len(name.split()) > 4 or re.search(r"\b(?:video|player|text|font|volume|sound|music|list|note|panel|picture|image)\b", name.replace("apple music", "")):
        return None
    if name in ("google", "chrome", "google chrome", "browser", "internet", "web") or (page and name in ("", "it", "this", "that")):
        return "browser"
    return "" if name in ("", "it", "this", "that", "window", "everything here") else name


def show(t):
    """The window to bring back: "reopen the google tab" after it was minimized, "open the browser". None for anything else."""
    m = re.fullmatch(r"(?:reopen|re-open|unminimize|un-minimize|show(?: me)?|bring(?: me)?(?: back| up)?) (.+?)(?: (?:back|up|again))*", t) \
        or re.fullmatch(r"open (?:up )?((?:the |my |a )?(?:browser|internet|(?:google|chrome|google chrome|youtube) (?:tab|window|browser)))(?: (?:back|up|again))*", t) \
        or re.fullmatch(r"open (?:up )?(.+? (?:tab|window)) (?:back up|again|back)", t)
    if not m or not re.match(r"(?:reopen|re-|un|open)", t) and not re.search(r"\b(?:tab|window|browser|app)\b|^bring(?! me (?:a|some)\b)|\b(?:back|again)$", t) or re.search(r"\b(?:last|closed|new|next|previous|other|me)\b", m[1]):
        return None
    name = window_name(m[1])
    return name if name or m[1] in ("it", "the window", "that", "this", "that window") else None


BALL = r"(?:the |my )?(?:3d )?(?:files? ?ball|ball of files|files? globe)"


AIR = r"(?:the |my )?(?:(?:hand|hands|air)[ -]?(?:controls?|mode|tracking|motion(?: capture| tracking| control)?|gestures?)|motion (?:capture|control|tracking)|hands)"


TIMER = re.compile(r"(?:(?:delete|remove|cancel|stop|clear|end|close|turn off|kill|dismiss|get rid of|silence|quiet)(?: all| both)?(?: of)?|(?:click|press|hit)(?: on)? (?:the )?x (?:to|and) (?:delete|remove|cancel|close|stop)|(?:click|press|hit)(?: on)? (?:the )?x (?:on|of|for|next to))"
                   r"(?: (?:the|my|this|that|these|those))*(?: (.+?))??(?: (timers|alarms|timer|alarm)(?:'s sound)?)(?: (?:called|named|for) (.+))?")
CAMERA = re.compile(r"(open|turn on|start|enable|put on|show|close|turn off|stop|disable|hide)(?: up)? (?:my |the )?(?:camera|cam|webcam)|(?:turn|switch|put) (?:my |the )?(?:camera|cam|webcam) (on|off)")


def timer_question(t):
    """Which timer he asks about in "how much time do I have left on my timer": a name, "" for all of them, or None if it's no such question. t is without the polite words."""
    t = re.sub(r"^(?:(?:and|tell me|do you know|say|give me|so)\b[, ]*)+", "", t.replace("'s", " is"))
    if re.fullmatch(r"(?:how much (?:more )?time|how long|how many minutes)(?: (?:do|have) i(?: still)?(?: have| got)?| is)?(?: still)? (?:left|remaining)|(?:(?:what is )?the )?(?:time left|remaining time)", t):
        return ""
    m = re.search(r"(?:\b([\w-]+(?: \w+)?) )?\b(?:timers?|alarms?|countdown)\b", t)
    if not m or len(t.split()) > 14 or re.search(r"\b(?:set|start|make|create|add|put|new|cancel|delete|remove|stop|pause|clear|app|another)\b|\bhow (?:do|can|to)\b|\bwhat is an?\b|\bsounds?\b", t):
        return None
    asks = re.match(r"(?:how (?:much|long|many|is|are)|when|what|which|where|is|are|do i|did i|have i|check|show|read|time left|remaining|i have)\b", t)
    about = re.search(r"\b(?:left|remaining|longer|until|till|before|ends?|ending|go(?:es|ing)? off|rings?|running|still|done|over|finish(?:ed|es)?|up|at|status|time|have|on|active|there|doing|how much|how long|check|show|read)\b", t)
    if not asks or not about:
        return None
    small = r"(?:the|my|this|that|your|a|an|any|is|are|on|in|of|for|until|till|before|does|will|do|did|have|has|got|i|all|there|running|current|last|first|next|other|left|which|what|many|check|show|me|read|when|still)"
    name = (m[1] or "").split()
    while name and re.fullmatch(small, name[0]):
        name.pop(0)
    return "" if any(re.fullmatch(small, w) for w in name) else " ".join(name)


def close_himself(text):
    """True for "close Bebop" and "close yourself". "Bebop, close" can't be told apart by speech, so he asks first."""
    t = re.sub(r"^(?:(?:hey|ok|okay|please|can you|could you|now|just)\b[, ]*)+(?=\w)", "", " ".join(text.lower().split()).strip(" .!?,"))
    return bool(re.fullmatch(r"(?:bebop,? )?(?:close|quit|exit|shut down|turn off)(?: down)? (?:the )?(?:bebop(?: (?:app|window|program))?|yourself|your (?:app|window|program))(?: (?:now|please))*", t))


HIM = r"(?:bebop(?:'s)?(?: (?:app|window|screen))?|yourself|your (?:app|window|screen))"
FULL_HIM = re.compile(rf"(?:fullscreen {HIM}|(?:make|put|get|turn|set|have|open|show) {HIM}(?: go)?(?: (?:in|into|on|to|as))?(?: a)? fullscreen)(?: mode)?")
BACK_HIM = re.compile(rf"(?:exit|leave|close|quit|stop|end|undo|get out of|turn off|un)(?: the)? ?fullscreen(?: (?:of|on|for|with|in|from))? {HIM}|(?:take|get|bring) {HIM} (?:out of|off|from) fullscreen"
                      rf"|(?:make|get|put) {HIM} (?:back to )?(?:normal(?: size)?|small|smaller|not fullscreen)|un-?maximi[sz]e {HIM}")


def his_size(t):
    """"full", "back", "big" or "hide" for the size of Bebop's own window, or "". His name has to come after the command: "Bebop, full screen" and "full screen, Bebop" only call him."""
    t = re.sub(r"\bfull[ -]?screen\b", "fullscreen", re.sub(r"(?:,? (?:again|now|please))+$", "", t))
    return "full" if FULL_HIM.fullmatch(t) else "back" if BACK_HIM.fullmatch(t) else "big" if re.fullmatch(rf"make {HIM} (?:bigger|big|larger|maximi[sz]ed)", t) else "hide" if re.fullmatch(rf"make {HIM} minimi[sz]ed", t) else ""


def himself(text):
    """"show" for "open Bebop" or "show yourself", "hide" for "minimize Bebop", or "". Also what his_size says."""
    t = re.sub(r"^(?:(?:hey|ok|okay|bebop|please|can you|could you|now|just)\b[, ]*)+(?=\w)", "", " ".join(text.lower().split()).strip(" .!?,"))
    if his_size(t):
        return his_size(t)
    m = re.fullmatch(r"(open|show(?: me)?|bring(?: up| back)?|go(?: back)? to|switch(?: back)? to|maximize|restore|minimize|hide)(?: up)? (?:the )?(?:bebop(?:'s)?(?: (?:app|window|desktop|screen))?|yourself|your (?:app|window|screen))(?: (?:back|up|again|please))*", t)
    return "" if not m else "hide" if m[1] in ("minimize", "hide") else "show"


THE_PC = r"(?:(?:the|my|this|your) )?(?:pc|computer|machine|laptop|system)"


JUST_FULL = re.compile(r"(?:(?:go|make it|and|now|in|to) )*full[ -]?screen(?: mode)?")


def no_him(text):
    """Is it "No, not the browser, Bebop" or "I meant you"? Only asked right after the browser went full screen."""
    t = " ".join(re.sub(r"[^\w' ]", " ", text.lower().replace("’", "'")).split())
    him = r"(?:bebop(?:'s)?(?: (?:app|window|screen))?|you|yourself|your(?: own)? (?:app|window|screen))"
    not_it = r"not (?:(?:the|my|this|that) )?(?:browser|chrome|google|video|youtube|twitch|tab|website|page|that|this|it)"
    return bool(re.fullmatch(rf"(?:(?:no|nah|bro|dude|wait) )*(?:{not_it} (?:(?:but|i (?:meant|mean|said)) )*{him}|i (?:meant|mean|said) {him}|{him} {not_it}|{him} i (?:meant|mean|said))(?: full ?screen)?", t))


def where_else(text):
    """google or youtube for "On Google" and "search it on YouTube", which is about what he wanted just before. Otherwise ""."""
    t = plain(text).replace("you tube", "youtube")
    m = re.fullmatch(r"(?:(?:no|then|so|just|try|i mean|i meant)[, ]+)*(?:(?:(?:open|search|look|find|show|google|check|try)(?: (?:for )?(?:it|that|this|me))*(?: up)? )?(?:on|in|with) (?:the )?(google|youtube)|(google) (?:it|that|this))", t)
    return (m[1] or m[2]) if m else ""


def heard_right(text):
    """What speech recognition makes of "full screen" when it's said quickly: "Full-Skin"."""
    if re.fullmatch(r"\W*say mo[eoa]?\W*", text, re.I):    # "Say more"
        return "Say more"
    return "Full screen" if re.fullmatch(r"\W*(?:full|fool)[ -]?(?:skin|skins|scream|screens|scre+n|spring)\W*", text, re.I) else text


def mumbled(text):
    """Are there letters in it that English doesn't have, and is it no order? Then it was another language that got written down as English."""
    return bool(re.search(r"[À-ÖØ-öø-ɏ]", text)) and not re.search(r"\b(?:pok[eé]mon|caf[eé]|beyonc[eé]|fianc[eé]e?|d[eé]j[aà])\b", text, re.I) and not asks_him(text)


def shut_down(t):
    """"shut down", "restart" or "sleep" if he asks that of the whole PC, otherwise "". The model once said that it can't, although it can."""
    if re.fullmatch(rf"(?:shut ?down|shutdown|turn off|power off|switch off|power down) {THE_PC}|(?:shut|turn|switch|power) {THE_PC} (?:down|off)|shut ?down windows", t):
        return "shut down"
    if re.fullmatch(rf"(?:restart|reboot) (?:{THE_PC}|windows)", t):
        return "restart"
    return "sleep" if re.fullmatch(rf"(?:put|send) {THE_PC} to (?:sleep|bed)|(?:sleep|hibernate) {THE_PC}|make {THE_PC} (?:go to )?sleep", t) else ""


LIBRARY = re.compile(r"(?:(?:go|switch|take me)(?: back)? to|open(?: up)?|show(?: me)?) (?:my |the )?(?:steam(?:'s)? library|library(?: (?:in|on) steam)?)")


def parse(text):
    """Turns text into (action, value), or None if the model should handle it."""
    if close_himself(text):
        return "bye", None
    if himself(text):
        return "me", himself(text)
    parts = [p for p in re.split(r"\.{2,}|…", text) if p.strip()]
    if len(parts) > 1 and len(parts[-1].split()) > 1:    # "Can you search... Can you go to homepage": he started over
        again = parse(parts[-1])
        if again:
            return again
    if web_address(text):
        return "site", web_address(text)
    t = re.sub(r" \((on|in|from) (steam|epic(?: games)?)\)", r" \1 \2", plain(text))
    if LIBRARY.fullmatch(t) and ("steam" in t or OPENED["name"] == "steam" and time.time() - OPENED["at"] < 600):
        return "steam_library", None
    asked = timer_question(t)
    if asked is not None:
        return "time_left", asked
    m = TIMER.fullmatch(t)
    if m:
        return "no_timer", ("all" if m[2].endswith("s") and not (m[1] or m[3]) else re.sub(r"^(?:running|current|last)$", "", (m[1] or m[3] or "").strip()))
    at = re.sub(r" (?:on|in|for) (?:the )?(?:discord|call)(?: call)?$", "", t)
    m = CAMERA.fullmatch(at) if at != t else None
    if m:
        return "camera", (m[2] or m[1]) in ("on", "open", "turn on", "start", "enable", "put on", "show")
    m = re.fullmatch(r"(mute|unmute)(?: (?:the |my )?(?:pc|computer|sound|audio|volume|everything|it|speakers?|headphones?|headset))?(?: again| back)?|(?:turn|switch|put) (on|off) (?:the |my )?(?:pc |pc's |computer's )?(?:sound|audio)|(?:turn|switch|put) (?:the |my )?(?:pc |pc's |computer's )?(?:sound|audio)(?: back)? (on|off)(?: again)?", t)
    if m:
        return "sound", (m[1] == "unmute") or "on" in (m[2], m[3])
    m = re.fullmatch(rf"(?:turn|switch|put) (on|off) {BALL}|(?:turn|switch|put) {BALL} (on|off)|{BALL} (on|off)|(show|open|hide|close|remove)(?: me)? {BALL}", t)
    if m:
        return "files", next(g for g in m.groups() if g) in ("on", "show", "open")
    m = re.fullmatch(rf"(?:turn|switch|put) (on|off) {AIR}|(?:turn|switch|put) {AIR} (on|off)|{AIR} (on|off)|(start|enable|use|stop|disable) {AIR}", t)
    if m:
        return "air", next(g for g in m.groups() if g) in ("on", "start", "enable", "use")
    m = re.fullmatch(rf"(?:show|make|turn|switch|change|use|put)(?: me)?(?: (?:the |my )?(?:{BALL}|files?|ball|it|look|view))?(?: (?:look like|like|as|to|into|with))?(?: the)? (constellations?|stars?|neurons?|brain cells|nerve cells|all(?: the| my)? files)(?: (?:look|view|mode))?", t)
    if m and (re.search(r"ball|files|look|view|mode", t) or re.match(r"constel|neuron|brain|nerve", m[1])):
        return "look", "neurons" if re.match(r"neuron|brain|nerve", m[1]) else "all" if m[1].startswith("all") else "stars"
    if re.fullmatch(rf"(?:show|open|give)(?: me)? (?:all )?(?:of )?my games(?: (?:on|in) {BALL})?", t):
        return "look", "games"
    if re.fullmatch(r"(?:let me |i want to )?(?:control|move|spin|turn|use) (?:the |my )?(?:file )?ball with (?:my )?hands?", t):
        return "air", True
    m = re.fullmatch(r"scroll(?: the page| it)? (down|up)(?: (?:the|this) page| here)?(?: (a (?:little|bit|little bit)|a lot|more|again|further))?", t)
    if m:
        return "scroll", (m[1], 3 if "bit" in (m[2] or "") or "little" in (m[2] or "") else 15 if m[2] == "a lot" else 7)
    m = re.fullmatch(r"(?:scroll|go)(?: all the way| back)?(?: (?:down|up))? to the (?:very )?(top|bottom)(?: of (?:the|this) page)?", t)
    if m:
        return "scroll", ("up" if m[1] == "top" else "down", "end")
    if re.fullmatch(r"(?:show|have|bring|pull|get|put|give|open|see|view)(?: me)?(?: up)? (?:the |my )?desktop(?: up)?|go (?:back )?to (?:the |my )?desktop|minimi[sz]e (?:everything|all|all (?:the )?windows)", t):
        return "desktop", None
    v = player.parse(t)
    if v:
        return "player", v
    b = browser(t)
    if b:
        return "browser", b
    m = re.fullmatch(r"(?:(?:go|switch|get|take me|bring me)(?: back)?(?: over)? to|open(?: up)?|show me|bring up|find) ((?:the |my )?(?:open )?[\w ]+? tab)", t)
    if m and site_of(m[1].replace("open ", "")) not in ("", "google"):
        return "open", site_of(m[1].replace("open ", ""))
    about_them = places.about_screens(t)
    if about_them and (about_them[0] != "where" or window_name(about_them[1]) is not None):
        return "screens", about_them if about_them[0] != "where" else ("where", window_name(about_them[1]))
    where = places.parse(t)
    if where:
        where = [w._replace(name=window_name(w.name)) for w in where]
        if all(w.name is not None for w in where):
            return "place", where
    m = re.fullmatch(r"(?:open(?: up)?|search(?: up)?(?: for)?|look(?: up)?(?: for)?|find(?: me)?|show me|google|type|put|write) (?!(?:on|in) google)(.+?) (?:on|in|with|using|into) (?:the )?google(?: search| chrome| tab)?", t) \
        or re.fullmatch(r"(?:search|look|find|go|open)(?: up)?(?: (?:on|in|to))? google (?:and (?:search(?: up)?(?: for)?|look up|look for|find|type(?: in)?)|for) (.+)|search (?:on|in) google (.+)", t)
    what = next((g for g in m.groups() if g), "") if m else ""
    if not m:    # "open venom dunking on spiderman google", without "on"
        m = re.fullmatch(r"(?:open(?: up)?|show me|find(?: me)?|look up) (?!(?:up|google)\b)(.+?) (google|youtube|you tube)", t)
        if m and (MORE.search(m[1]) or re.search(r"(?:^|\b)(?:the|my|a|an|new|another|up|your|this|that|and|or|to|with|from|about|for|in|on|of|no|not|hey|okay)$", m[1])):
            m = None
        if m and m[2] != "google":
            return "tool", ("open_youtube", {"search": m[1], "play": t.startswith("open")})
        what = m[1] if m else ""
    if what and not MORE.search(what):
        if t.startswith("open") and site_of(what):
            return "open", site_of(what)
        if not VAGUE.fullmatch(what) and not re.fullmatch(r"(?:it|this|that|them|something|(?:a |the |my )?(?:new )?(?:tabs?|windows?|pages?|browser))", what):
            return "search", meant(what)
    size = window(t)
    if size:
        return "window", size
    back = show(t)
    if back is not None:
        return "window", ("show", back)
    if re.fullmatch(r"(?:what(?:'s| is| are) |tell me |check |show me )?(?:the |my )?(?:cpu|gpu|pc|computer|processor|graphics card)?(?:'s)?(?: and (?:the )?(?:cpu|gpu))? ?(?:temps?|temperatures?)(?: of (?:the |my )?(?:cpu|gpu|pc|computer|processor|graphics card)(?: and (?:the )?(?:cpu|gpu))?)?"
                    r"|how (?:hot|warm) (?:is|are) (?:the |my )?(?:cpu|gpu|pc|computer|processor|graphics card)(?: and (?:the )?(?:cpu|gpu))?", t):
        return "temps", None
    m = re.match(r"(open|play|put on|watch|show me|find|look up|search(?: for)?) (?:up )?(?:the (?:song|video) )?(.+?) (?:on|in|from) (?:youtube|you tube)$", t) \
        or re.match(r"(?:open|go to|search) (?:on )?(?:youtube|you tube) (?:for|and (search for|search|play|open|find|put on)) (.+)$", t)
    if not m:    # "search on youtube cats" once searched Google for "on youtube cats"
        m = re.match(r"()(?:(?:search|look|find)(?: up| for)? (?:on |in )?(?:youtube|you tube)|(?:on |in )(?:youtube|you tube),? (?:search(?: up| for)?|look up|find))(?: for)? (?!and\b|then\b)(.+)$", t)
    if m and not MORE.search(m[2]) and not re.fullmatch(r"(?:a |some |any |another )?(?:it|this|that|something|videos?|songs?|music)", m[2]):
        return "tool", ("open_youtube", {"search": m[2], "play": not (m[1] or "search").startswith(("search", "find", "look"))})
    m = re.fullmatch(r"(?:open|launch|start|run|play|boot|load|fire)(?: up)? (?:me )?(?:the |a |my )?(?:video ?|steam |epic )?game (?:called |named )?((?!that\b|i\b|on\b|in\b|we\b|you\b|from\b|for\b|again\b|please\b|right\b|now\b|with\b|which\b|bar\b|pass\b).+)", t) \
        or re.fullmatch(r"(?:launch|start(?: up)?|run|(?:boot|load|fire) up) (?!(?:a|an|over|again|recording|listening|talking|playing|typing|the (?:video|music|song|movie|timer|call|stream)|my (?:playlist|music))\b)(?:the |my )?(.+)", t)
    if m and not MORE.search(t) and not VAGUE.fullmatch(m[1]) and len(m[1].split()) <= 7 and not re.search(r"\b(?:timer|alarm|playlist|song|video|call|chat|conversation|updates?|new)\b", m[1]):
        name = re.fullmatch(r"(.+?) (?:on|in|from|with) (?:the )?(steam|epic(?: games?)?(?: store| launcher)?)", m[1])
        return "game", (name[1], "Steam" if name[2] == "steam" else "Epic Games") if name else (m[1], "")
    m = re.fullmatch(r"(?:open(?: up)?|play) (?:the )?(.+?) (?:on|in|from|with) (?:the )?epic(?: games?)?(?: store| launcher)?", t)
    if m and not MORE.search(t) and not VAGUE.fullmatch(m[1]):
        return "game", (m[1], "Epic Games")
    m = re.fullmatch(r"play (?:the )?(.+?) (?:on|in|from|with) steam", t)
    if m and not MORE.search(t) and not VAGUE.fullmatch(m[1]):
        return "game", (m[1], "Steam")
    m = re.fullmatch(r"(?:search|look|find)(?: up)? (?:on |in )?steam (?:store )?for (.+)|(?:search(?: for)?|look for|look up|find)(?: me)? (.+?) (?:on|in) (?:the )?steam(?: store| app)?", t)
    if m and not MORE.search(t) and not VAGUE.fullmatch(m[1] or m[2]):
        return "steam", re.sub(r"^(?:the )?(?:game )?(?:called |named )?", "", m[1] or m[2])
    m = re.fullmatch(r"(?:open(?: up)?|go to|show me|launch) (.+?)(?:'s)?(?: (?:page|game))? (?:on|in) (?:the )?steam(?: store| app)?", t)
    if m and not MORE.search(t) and not VAGUE.fullmatch(m[1]):
        return "thing", (re.sub(r"^the ", "", m[1]), True)
    m = re.fullmatch(r"(?:click|tap|press)(?: on)? (?:the |my )?(.+?)(?: (?:on|in) (?:the |my )?(?:steam|screen|page|list|discord|window|menu))?", t)
    if m and not MORE.search(t) and not re.search(r"\bvideos?\b|\bkeys?\b", t) and len(m[1].split()) <= 7 and m[1] not in ("it", "this", "that", "there", "here", "on it", "on that", "square", "x", "line") \
            and (not t.startswith("press ") or t.startswith("press on ") or "button" in m[1]):
        return "click", re.sub(r" button$", "", m[1])
    m = re.match(r"(click|press|tap|open|play|watch|put on|start|find|look for|search for)(?: on)?(?: up)? (?:the |a |that )?(?:(.+?)(?:'s)? video|(?:youtube )?video (?:about|from|by|of|with|called|named|that says|where) (.+?))"
                 r"(?: on (?:the|my) (?:screen|page)| on (?:the )?(?:youtube|you tube) page| please)*$", t)
    if m and not MORE.search(t) and not re.fullmatch(r"(?:first|second|third|last|next|previous|top|bottom|other|same|new|this|that|a|my|\d+(?:st|nd|rd|th))(?: one| youtube)?", m[2] or m[3]):
        return "video", (m[2] or m[3], m[1] in ("click", "press", "tap") or bool(re.search(r"on (?:the|my) (?:screen|page)", t)))
    if re.fullmatch(r"(?:delete|erase|clear|remove) (?:(?:what|everything|all|the text|the message)(?: that)? (?:i|you|i've|you've)(?: just)? (?:wrote|typed|written|put)"
                    r"|the (?:text|draft|typing box|message box))(?: in| on| from)? (?:the |this |my )?(?:chat|discord|box|message box|discord chat)(?: box)?", t):
        return "tool", ("clear_typing", {})
    if MORE.search(t):
        return None    # several things in one go: the model does them in order
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*(s|sec|secs|seconds?|m|min|mins|minutes?|h|hr|hrs|hours?)\b", t)
    if m and re.search(r"\b(timer|remind me|alarm)\b", t):
        secs = int(float(m[1]) * UNITS[m[2][0]])
        rest = (t[:m.start()] + " " + t[m.end():])
        label = re.sub(r"\b(set|start|a|an|the|timer|alarm|remind me|for|in|of|to|called)\b", " ", rest)
        label = " ".join(label.split())
        return ("timer", (secs, label.capitalize() or "Timer")) if 0 < secs <= 86400 else None
    m = re.match(r"add (.+?) to (?:my |the )?(?:to-?do|list|tasks?)(?: list)?$", t)
    if m:
        return "todo", m[1].capitalize()
    if re.search(r"\b(screenshot|screen shot)\b", t) and len(t.split()) <= 5:
        return "screenshot", None
    power = shut_down(t)
    if power:
        return "tool", ("power", {"action": power})    # it asks for a click on Allow first
    if t in ("lock", "lock the pc", "lock my pc", "lock pc", "lock the computer"):
        return "lock", None
    m = re.match(r"(?:turn )?(?:the )?(?:volume|sound|it) (up|down)|turn (up|down) (?:the )?(?:volume|sound|music)", t)
    if m or t in ("louder", "quieter"):
        way = (m[1] or m[2]) if m else ("up" if t == "louder" else "down")
        return "key", (way, 5)
    if re.fullmatch(r"(?:play|pause|resume|unpause|continue)(?: it| this)?|(?:play|pause|stop|resume|continue) (?:the )?(?:music|song|playlist)|(?:stop|continue|keep) playing(?: music| it)?", t):
        return "key", ("play", 1)
    if t in ("next", "next song", "skip", "skip song", "skip this song", "skip it", "skip the song", "next one", "play the next song", "play the next one") \
            or re.fullmatch(r"(?:play|put on|go to|skip to)(?: me)? (?:the )?next(?: (?:song|one|track|music))?|(?:the )?next track|skip (?:the |this )?track", t):
        return "key", ("next", 1)
    if t in ("previous", "previous song", "last song", "go back a song"):
        return "key", ("previous", 1)
    t2 = re.sub(r" (?:on|in|from) (?:apple music|spotify|music)$", "", t)
    if re.fullmatch(r"(?:(?:play|put on|start) )?(?:my )?(?:fav(?:ou?rite)? (?:playlist|songs|music)|fav(?:ou?rite)?)|(?:play|put on|start) (?:my|the) playlist|(?:play |open |start )?play ?mate(?:'s)? playlist", t2) and t2 != "favorite":
        return "music", ("", "favorite")
    m = re.fullmatch(r"(?:open(?: up)?|show(?: me)?|start(?: up)?|turn on|go to|shuffle|run|launch) (?:my|the) (?:fav(?:ou?rite)? )?(?:(.+?) )?playlist(?: of mine)?", t2)
    if m and not re.search(r"\b(?:youtube|video|new|recent|last|of|for)\b", m[1] or ""):    # "open my playlist" is no program
        return "music", ("", "favorite") if not m[1] else (m[1], "playlist")
    if re.fullmatch(r"(?:play|put on|start) (?:my |the |what i )?(?:most )?(?:recent(?:ly)?|last)(?: played| listened)?(?: to)?(?: song| playlist| album| one| music| thing)?", t2):
        return "music", ("", "recent")
    m = re.match(r"(?:play|put on)(?: me)?(?: my| the)? (.+)$", t2)
    if m:
        name = re.sub(r"^playlist (?:called |named )?|^(?:song|album) (?:called |named )?", "", re.sub(r" playlist(?: of mine)?$", "", m[1]))
        if name and not re.search(r"\b(?:it|this|that|something|anything|next|previous|first|second|music|songs?|video|game|again|one)\b|^(?:a|some|any)\b|^(?:my|me|the|to|on|for)$", name):
            return "music", (name, "playlist" if "playlist" in m[1] else "")
    m = re.match(r"(?:search|google|look up)(?: google)?(?: for)? (.+)", t)
    if m:
        return "search", meant(m[1])
    m = re.match(r"(?:close|quit|exit) (?:down |out of )?(?:the |my )?(.+?)(?: app| program| window)?(?: for me| please| now)*$", t)
    if m and not re.search(r"\b(but|and|or|i|i'm|you|don't|know|what|why|how|because|if|it|this|that|these|those|all|every|everything|tab|tabs|window|windows|them|chat|except|popup|page)\b", m[1]) \
            and len(m[1].split()) <= 4:
        return "close", m[1]
    m = re.match(r"(?:go|switch|get|take me|bring me)(?: back)?(?: over)? (?:in)?to (?:the |my )?(.+?)(?: app| window| program)?$", t)
    if m and len(m[1].split()) <= 3 and not re.search(r"[.\d/]|\b(chat|chats|dm|dms|channel|server|tabs?|page|sleep|bed|song|track|next|previous|last|top|bottom|start|"
                                                     r"end|settings|link|messages?|website|video|folder|it|that|this|him|her|them|work)\b", m[1]):
        return "go", m[1]
    m = re.match(r"(?:open|launch) (?:up )?(?:the |my )?(.+)", t)
    if m and VAGUE.fullmatch(m[1]):
        return None    # the model looks at the screen, and knows what they talked about
    if m:
        return "open", m[1]
    return None


BIONIC = Path(os.path.expandvars(yours.PROGRAM))
MODELS_URL = yours.SERVER + "/v1/models"


def bionic_open():
    """True if the model program is running, even when its server is off."""
    import psutil
    return any((p.info["name"] or "").lower() == BIONIC.name.lower() for p in psutil.process_iter(["name"]))


def open_bionic():
    if not WIN or not BIONIC.is_file():
        return False
    try:
        os.startfile(str(BIONIC))
        return True
    except OSError:
        return False


def server_models():
    """The models the local server offers, or None if it isn't answering."""
    try:
        with HTTP.open(MODELS_URL, timeout=3) as r:
            return [m["id"] for m in json.load(r).get("data", []) if "id" in m]
    except (OSError, ValueError, KeyError, TypeError):
        return None


KNOWN = {"name": "", "at": 0.0}
HAVE = {"local": "", "big": ""}    # what the model program calls the everyday model and Qwen3.5-9B, "" if it hasn't got it
wants_big = lambda: False    # brains.py puts in whether the user chose the 9B
STAY = {"name": ""}    # the bigger model while Skydive mode uses it


def stay(name):
    """While Skydive mode has its bigger model loaded, everything else uses it too. the model program keeps only one: going back and forth cost 6 to 19 seconds each time."""
    if STAY["name"] != name:
        STAY["name"] = name
        forget_name()


def forget_name():
    """The next request asks again which model it should go to."""
    KNOWN.update(name="", at=0.0)


def nine(have):
    """Qwen3.5-9B among these models, or "". "Reap" models have parts cut out and don't work."""
    fits = [n for n in have if re.search(r"qwen-?3\.5.*(?<![\d.])9b(?![a-z])", n.lower()) and not re.search(r"embed|reap", n.lower())]
    return min(fits, key=len, default="")


def quick_name():
    """model_name() from the last few seconds, so a request doesn't have to ask the model program for it first."""
    return KNOWN["name"] if KNOWN["name"] and time.time() - KNOWN["at"] < 20 else model_name()


def model_name():
    """The model in model.txt, shared with the Discord bots, or the 9B if the user chose it in the Models panel. If the server doesn't have it, one that it does."""
    want = "qwen3.5-4b"
    for f in MODEL_FILES:
        try:
            want = f.read_text(encoding="utf-8-sig").strip().splitlines()[0].strip() or want
            break
        except (OSError, IndexError, UnicodeDecodeError):
            pass
    have = [m for m in server_models() or [] if "embed" not in m.lower()]
    name = want if not have or want in have else have[0]
    if have:
        HAVE.update(local=name, big=nine(have))
    if STAY["name"] in have:
        name = STAY["name"]
    elif HAVE["big"] in have and wants_big():
        name = HAVE["big"]
    if have:
        KNOWN.update(name=name, at=time.time())
    return name


def drives():
    """(name, used GB, total GB) for every drive in the PC."""
    import psutil
    out = []
    for d in psutil.disk_partitions(all=False):
        if not d.fstype or "cdrom" in d.opts:
            continue
        try:
            u = psutil.disk_usage(d.mountpoint)
            out.append((d.mountpoint.rstrip("\\") or "/", (u.total - u.free) / 2**30, u.total / 2**30))
        except OSError:
            pass
    return out


class Counters:
    """Live numbers from the same Windows counters that Task Manager reads."""
    PATHS = {"cpu": r"\Processor Information(_Total)\% Processor Utility",
             "idle": r"\PhysicalDisk(*)\% Idle Time",
             "gpu": r"\GPU Engine(*)\Utilization Percentage",
             "vram": r"\GPU Adapter Memory(*)\Dedicated Usage"}

    def __init__(self):
        self.c, self.codes, self.busy = {}, {}, None
        if not WIN:
            return
        try:
            self.pdh = ctypes.WinDLL("pdh")
            self.q = ctypes.c_void_p()
            add = self.pdh.PdhAddEnglishCounterW
            add.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_size_t, ctypes.c_void_p]
            self.pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
            self.pdh.PdhGetFormattedCounterArrayW.argtypes = [ctypes.c_void_p, ctypes.c_ulong] + [ctypes.c_void_p] * 3
            if self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.q)):
                return
            for name, path in self.PATHS.items():
                h = ctypes.c_void_p()
                code = add(self.q, path, 0, ctypes.byref(h))
                if code:
                    self.codes[name] = f"add {code & 0xFFFFFFFF:#x}"
                else:
                    self.c[name] = h
            self.pdh.PdhCollectQueryData(self.q)
        except (OSError, AttributeError):
            self.c = {}

    def want(self, name, on):
        """Stops or goes on reading one of them. The graphics card's is hundreds of small numbers, and AMD's driver says the same."""
        try:
            if name in self.c and not on:
                self.pdh.PdhRemoveCounter.argtypes = [ctypes.c_void_p]
                self.pdh.PdhRemoveCounter(self.c.pop(name))
            elif on and self.c and name not in self.c:
                h = ctypes.c_void_p()
                if not self.pdh.PdhAddEnglishCounterW(self.q, self.PATHS[name], 0, ctypes.byref(h)):
                    self.c[name] = h
        except (OSError, AttributeError):
            pass

    def values(self, name):
        class Item(ctypes.Structure):
            _fields_ = [("name", ctypes.c_wchar_p), ("status", ctypes.c_ulong), ("value", ctypes.c_double)]
        if name not in self.c:
            return []
        size, count = ctypes.c_ulong(0), ctypes.c_ulong(0)
        get, fmt = self.pdh.PdhGetFormattedCounterArrayW, 0x200 | 0x8000
        code = get(self.c[name], fmt, ctypes.byref(size), ctypes.byref(count), None)
        self.codes[name] = f"read {code & 0xFFFFFFFF:#x}, {count.value} parts"
        if not size.value:
            return []
        buf = ctypes.create_string_buffer(size.value)
        if get(self.c[name], fmt, ctypes.byref(size), ctypes.byref(count), buf):
            return []
        items = ctypes.cast(buf, ctypes.POINTER(Item))
        return [((items[i].name or "").lower(), items[i].value) for i in range(count.value) if items[i].status in (0, 1)]

    def disk(self):
        """How busy the busiest disk is, from its own read and write times. Used when the Windows counter gives nothing."""
        import psutil
        try:
            now, all_disks = time.time(), psutil.disk_io_counters(perdisk=True) or {}
        except (OSError, RuntimeError):
            return None
        new = {n: d.read_time + d.write_time for n, d in all_disks.items()}
        old, self.busy = self.busy, (now, new)
        if not old or now <= old[0]:
            return None
        used = [new[n] - old[1][n] for n in new if n in old[1]]
        return max(0, min(100, max(used) / (now - old[0]) / 10)) if used else None

    def read(self):
        """cpu, disk and gpu in percent and vram in GB. None for what Windows doesn't say."""
        out = dict.fromkeys(("cpu", "disk", "gpu", "vram"))
        if not self.c:
            out["disk"] = self.disk()
            return out
        try:
            self.pdh.PdhCollectQueryData(self.q)
            gpu, vram = self.values("gpu"), self.values("vram")
            cpu, idle = ([v for _, v in self.values(n)] for n in ("cpu", "idle"))
        except OSError:
            return out
        pct = lambda v: max(0, min(100, v))
        if cpu: out["cpu"] = pct(cpu[0])
        if idle: out["disk"] = pct(100 - min(idle))    # the busiest disk
        else: out["disk"] = self.disk()
        card = card_of(vram)
        if gpu: out["gpu"] = pct(busiest(gpu, card))
        if vram: out["vram"] = max(v for _, v in vram) / 2**30
        return out


def card_of(vram):
    """Windows' own name for the graphics card in use: the one with the most memory taken, not the small one in the processor."""
    m = re.search(r"luid_\w+?_phys_\d+", max(vram, key=lambda x: x[1])[0]) if vram else None
    return m[0] if m else ""


def busiest(engines, card):
    """How busy that card is, counted the way Task Manager does: each part of the card adds up what all programs do on it,
    and the busiest part is the number. Adding up every part, or both cards, gives too much."""
    parts = {}
    for name, v in engines:
        m = re.search(r"(luid_\w+?_phys_\d+)_eng_(\d+)", name)
        if m and (not card or m[1] == card):
            parts[m[0]] = parts.get(m[0], 0) + v
    return max(parts.values(), default=0)
