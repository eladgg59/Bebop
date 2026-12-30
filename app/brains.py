"""The models Bebop can think with: Claude Haiku, three Gemini models, and the ones on this PC. Another one, Gemma at Cloudflare, only reads files.

It keeps the keys (locked by Windows to the user's account), counts every request, and knows what each model has left today.
One request here is one question to a model. A task with clicks asks several times. Nothing that was said is saved, only numbers.
"""
import yours
import base64
import contextlib
import ctypes
import importlib.util
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import actions

HERE = Path(__file__).parent
FILE = HERE / "models.json"
WIN = sys.platform == "win32"
MONTH_ILS = yours.MONTHLY    # The user's limit for paid models in one month
ILS = 3.4    # shekels for one dollar, a bit above the 3.305 of 26 December 2026, so the limit is not passed by a change in the rate

BRAINS = {
    "haiku": {"name": "Claude Haiku 5.5", "short": "Haiku", "model": "claude-haiku-5-5", "limit": 120, "keys": "https://platform.claude.com/settings/keys", "maker": "Anthropic"},
    "helium": {"name": "Gemini Helium", "short": "Helium", "model": "gemini-helium", "limit": 20, "keys": "https://aistudio.google.com/apikey", "maker": "Google"},    # the smartest one, for hard questions
    "hydrogen": {"name": "Gemini 4 Hydrogen", "short": "Hydrogen", "model": "gemini-4-hydrogen", "limit": 20, "keys": "https://aistudio.google.com/apikey", "maker": "Google"},
    "gemini": {"name": "Gemini 3.8 Flash", "short": "Gemini", "model": "gemini-3.8-flash", "limit": 20, "keys": "https://aistudio.google.com/apikey", "maker": "Google"},
    "reader": {"name": "Gemma 4 26B", "short": "Gemma", "model": "@cf/google/gemma-4-26b-a4b-it", "limit": 100, "keys": "https://dash.cloudflare.com/?to=/:account/ai/workers-ai", "maker": "Cloudflare"},
    "local": {"name": "Local model", "short": "the local model", "model": "", "limit": None, "keys": "", "maker": ""},
    "big": {"name": "Qwen3.5-9B", "short": "Qwen 9B", "model": "", "limit": None, "keys": "", "maker": ""},    # also on this PC, but it only answers when the user chose it
}
HOME = ("local", "big")    # these run on this PC, through the model program
GOOGLE = ("helium", "hydrogen", "gemini")    # one Google key opens all three, each has its own limit. Google may use what the free ones get, so notes about friends never go there
TALKS = [b for b in BRAINS if b != "reader"]    # the reader gets the words of a file and a question about it, never the conversation, a picture or a tool
THINK = {"off": ("Off", "fastest, for questions and simple things"), "auto": ("Auto", "on only for harder jobs"), "on": ("On", "slowest, for hard jobs")}    # only for Haiku: Gemini can't turn it off
PERIODS = {"today": ("Today", 1), "week": ("7 days", 7), "month": ("30 days", 30), "all": ("All time", None)}
GEMINI = "https://generativelanguage.googleapis.com/v1beta/openai/"
CLOUDFLARE = "https://api.cloudflare.com/client/v4/accounts/"
# Cloudflare gives 10,000 "neurons" a day for free, and this model uses so many for one token in and one token out. Bebop stops a bit before, so nothing can cost money on a paid account either.
NEURONS, NEURON = 9_800, (9091e-6, 27273e-6)
# dollars for one token of a Haiku prompt up to 100,000 tokens: new, written to the cache, read from the cache, answer. Longer prompts cost 5 times that.
PRICE = (.10e-6, .125e-6, .01e-6, .50e-6)

LOCK = threading.RLock()
RESTS = {}    # model -> (until when it is left alone, why)
TOLD = set()


class Unavailable(Exception):
    """This model can't answer now, so the next one gets the request."""


# ---- what is saved
def blank():
    return {"pick": "haiku", "period": "today", "think": "auto", "limits": {}, "keys": {}, "days": {}, "quota": {},
            "hard": "helium", "rows": [], "hidden": [], "names": {}, "sums": True, "money": True}    # the last line is what he chose in the Customize window


def load():
    try:
        got = json.loads(FILE.read_text(encoding="utf-8"))
        base = blank()
        base.update({k: got[k] for k in base if type(got.get(k)) is type(base[k])})
        if base["pick"] not in TALKS or base["period"] not in PERIODS:
            base.update(pick="haiku", period="today")
        if base["think"] not in THINK:
            base["think"] = "auto"
        if base["hard"] not in ("", *TALKS) or base["hard"] in HOME:
            base["hard"] = "helium"
        base["rows"], base["hidden"] = ([b for b in base[k] if isinstance(b, str) and b in BRAINS] for k in ("rows", "hidden"))
        base["names"] = {b: n for b, n in base["names"].items() if b in BRAINS and isinstance(n, str) and n.strip()}
        return base
    except FileNotFoundError:
        pass
    except (ValueError, OSError, TypeError, AttributeError):
        try:    # keep the broken file, so nothing is lost
            FILE.replace(FILE.with_suffix(".broken.json"))
        except OSError:
            pass
    return blank()


DATA = load()


def save():
    with LOCK:
        try:
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(DATA, indent=1), encoding="utf-8")
            os.replace(tmp, FILE)
        except OSError:
            pass


# ---- how the Models panel looks
def rows():
    """All models in his order. One that he never placed comes where it stands in BRAINS."""
    mine, known = list(dict.fromkeys(DATA["rows"])), list(BRAINS)
    for b in known:
        if b not in mine:
            before = [x for x in known[:known.index(b)] if x in mine]
            mine.insert(mine.index(before[-1]) + 1 if before else 0, b)
    return mine


def shown():
    """The models in the panel. The one he chose always shows, and so does one that steps in, so he sees what answers."""
    return [b for b in rows() if b not in DATA["hidden"] or b in (DATA["pick"], now())]


def short(b):
    return DATA["names"].get(b) or BRAINS[b]["short"]


def customize(order, hidden, names, limits, hard, sums, money):
    with LOCK:
        DATA.update(rows=list(order), hidden=list(hidden), names={b: n.strip() for b, n in names.items() if n.strip()}, hard=hard, sums=bool(sums), money=bool(money))
        for b, n in limits.items():
            if n != limit(b):
                set_limit(b, n)
        save()


# ---- keys
def slot(b):
    """Under which name its key is kept."""
    return "gemini" if b in GOOGLE else b


def has_key(b):
    return slot(b) in DATA["keys"]


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.POINTER(ctypes.c_char))]


def windows_lock(raw, close):
    """Locks or opens bytes with the user's Windows account. Copied to another PC or account, they are useless."""
    if not WIN:
        raise OSError("keys can only be kept on Windows")
    crypt, kernel = ctypes.WinDLL("crypt32"), ctypes.WinDLL("kernel32")
    fn = crypt.CryptProtectData if close else crypt.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(Blob)]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    buf, out = ctypes.create_string_buffer(raw, len(raw)), Blob()
    if not fn(ctypes.byref(Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError("Windows couldn't lock or open the key")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel.LocalFree(ctypes.cast(out.data, ctypes.c_void_p))


def key(b):
    try:
        return windows_lock(base64.b64decode(DATA["keys"][slot(b)]), False).decode()
    except (KeyError, OSError, ValueError):
        return ""


def set_key(b, value):
    """Keeps a key, or forgets it if value is empty."""
    with LOCK:
        if value:
            DATA["keys"][slot(b)] = base64.b64encode(windows_lock(value.strip().encode(), True)).decode()
        else:
            DATA["keys"].pop(slot(b), None)
        for x in BRAINS:
            if slot(x) == slot(b):
                RESTS.pop(x, None)
        save()


def cloudflare_key(account, token):
    """Cloudflare wants two things, the account's ID and a token. They are kept together as one key. Returns "" if they can't be right."""
    account, token = re.search(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", account.strip().lower()), token.strip().removeprefix("Bearer ").strip()
    return f"{account[0]}:{token}" if account and re.fullmatch(r"[\w-]{30,200}", token) else ""


def cloudflare(path, body=None, timeout=20):
    account, _, token = key("reader").partition(":")
    req = urllib.request.Request(f"{CLOUDFLARE}{account}/ai/{path}", json.dumps(body).encode() if body else None, {"Content-Type": "application/json", "Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def check_key(b):
    """Asks the maker if the key works and knows the model. Costs nothing and uses no request. Returns "" or what is wrong."""
    try:
        if b == "haiku":
            if not has_sdk():
                return "close Bebop and open start Bebop.bat, which gets the part for Claude"
            import anthropic
            try:
                client(20).models.retrieve(BRAINS[b]["model"])
            except anthropic.AuthenticationError:
                return "Anthropic doesn't accept this key"
            except anthropic.APIStatusError as e:
                return f"Anthropic answered with error {e.status_code}"
            except anthropic.APIConnectionError:
                return "I couldn't reach Anthropic"
        elif b == "reader":
            cloudflare("models/search?per_page=1")    # only the list of models
        else:
            req = urllib.request.Request(GEMINI + "models/" + BRAINS[b]["model"], headers={"Authorization": "Bearer " + key(b)})
            urllib.request.urlopen(req, timeout=20).close()
    except urllib.error.HTTPError as e:
        maker = BRAINS[b]["maker"]
        if b == "reader" and e.code in (400, 401, 403, 404):
            return "Cloudflare doesn't accept this account ID and token together"
        return f"{maker} doesn't accept this key" if e.code in (400, 401, 403) else f"{maker} answered with error {e.code}"
    except (OSError, ValueError):
        return "I couldn't reach " + BRAINS[b]["maker"]
    return ""


def has_sdk():
    return importlib.util.find_spec("anthropic") is not None


# ---- counting
def google_day(now=None):
    """The day at Google in California, where the free requests start over at midnight. Counted here, since Windows has no list of time zones."""
    utc = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc)
    sunday = lambda month, n: (lambda first: first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1)))(datetime(utc.year, month, 1, tzinfo=timezone.utc))
    summer = sunday(3, 2) + timedelta(hours=10) <= utc < sunday(11, 1) + timedelta(hours=9)
    return (utc - timedelta(hours=7 if summer else 8)).date().isoformat()


def quota_day(b):
    return google_day() if b in GOOGLE else datetime.now(timezone.utc).date().isoformat() if b == "reader" else date.today().isoformat()    # Cloudflare starts over at midnight UTC, which is 2 or 3 at night in Israel


def limit(b):
    return DATA["limits"].get(b, BRAINS[b]["limit"])


def set_limit(b, n):
    with LOCK:
        DATA["limits"][b] = int(n)
        DATA["quota"].get(b, {}).pop("gone", None)
        save()


def used_today(b):
    q = DATA["quota"].get(b) or {}
    return q.get("n", 0) if q.get("day") == quota_day(b) else 0


def left(b):
    """Requests left today, or None without a limit."""
    if limit(b) is None:
        return None
    q = DATA["quota"].get(b) or {}
    if q.get("gone") == quota_day(b):    # the maker itself said that it's over for today
        return 0
    n = max(0, limit(b) - used_today(b))
    if b == "reader" and q.get("day") == quota_day(b):    # long files use up the free part sooner
        n = min(n, max(0, int((NEURONS - q.get("neurons", 0)) / 90)))    # 90 is what a long file takes
    return n


def count(b, new=0, written=0, read=0, answer=0):
    with LOCK:
        cost = 0.0
        if b == "haiku":
            cost = (new * PRICE[0] + written * PRICE[1] + read * PRICE[2] + answer * PRICE[3]) * (5 if new + written + read > 100_000 else 1)
        row = DATA["days"].setdefault(date.today().isoformat(), {}).setdefault(b, [0, 0, 0, 0.0])
        for i, v in enumerate((1, new + written + read, answer, cost)):
            row[i] += v
        q = DATA["quota"].get(b) or {}
        same = q.get("day") == quota_day(b)
        DATA["quota"][b] = {**q, "day": quota_day(b), "n": used_today(b) + 1}
        if b == "reader":
            DATA["quota"][b]["neurons"] = (q.get("neurons", 0) if same else 0) + new * NEURON[0] + answer * NEURON[1]
        save()


def total(b, period):
    """[requests, tokens in, tokens out, dollars] of one model in "today", "week", "month" or "all"."""
    days = PERIODS[period][1]
    first = "" if days is None else (date.today() - timedelta(days=days - 1)).isoformat()
    with LOCK:
        rows = [d[b] for day, d in DATA["days"].items() if day >= first and b in d]
    return [sum(r[i] for r in rows) for i in range(4)]


def spent():
    """Shekels for paid requests in this calendar month."""
    month = date.today().isoformat()[:7]
    with LOCK:
        return ILS * sum(r[3] for day, d in DATA["days"].items() if day.startswith(month) for r in d.values())


# ---- which model answers
def order():
    """The chosen model first, then what steps in for it. With a model of this PC chosen, nothing leaves the PC."""
    if DATA["pick"] in HOME:
        return list(dict.fromkeys((DATA["pick"], "local")))
    first = [DATA["pick"]] + ([b for b in ("helium", "hydrogen") if b != DATA["pick"]] if DATA["pick"] in ("helium", "hydrogen") else [])
    return first + [b for b in ("haiku", "gemini", "hydrogen", "helium", "local") if b not in first]    # Helium has few requests a day, so it steps in late


def for_hard():
    """Which models get a hard question before the chosen one. None if he turned it off, or if nothing may leave the PC."""
    if not DATA["hard"] or DATA["pick"] in HOME or DATA["hard"] == DATA["pick"]:
        return []
    pair = ("helium", "hydrogen") if DATA["hard"] in ("helium", "hydrogen") else ()    # these two stand in for each other
    return [b for b in dict.fromkeys((DATA["hard"], *pair)) if b != DATA["pick"]]


def why_not(b):
    """Why this model can't be asked now, or ""."""
    if b == "local":
        return ""
    if b == "big":
        until, why = RESTS.get(b, (0, ""))
        return yours.fill("isn't in $MODELAPP") if actions.HAVE["local"] and not actions.HAVE["big"] else why if time.time() < until else ""
    if not has_key(b):
        return "needs a key"
    if b == "reader" and DATA["pick"] in HOME:
        return "is off while the local model is chosen"
    if b == "haiku" and not has_sdk():
        return "needs a restart with start Bebop.bat"
    if left(b) == 0:
        return "is out of requests for today"
    if b == "haiku" and spent() >= MONTH_ILS:
        return f"reached {MONTH_ILS:.0f} ₪ this month"
    until, why = RESTS.get(b, (0, ""))
    return why if time.time() < until else ""


def now():
    """The model that gets the next request."""
    return next((b for b in order() if not why_not(b)), "local")


def which(model):
    """Whose row a model of this PC belongs to: "big" for the 9B, also when Skydive mode took it, otherwise "local"."""
    return "big" if model and model == actions.HAVE["big"] != actions.HAVE["local"] else "local"


actions.wants_big = lambda: now() == "big"


def pick(b):
    with LOCK:
        if b != DATA["pick"]:
            BEFORE["b"] = DATA["pick"]
        DATA["pick"] = b
        TOLD.clear()
        if b == "big":    # he wants it, so it gets another try
            RESTS.pop(b, None)
        actions.stay("")
        actions.forget_name()
        save()


def switched(b):
    """One sentence when another model steps in, once a day for each reason. Otherwise ""."""
    first = DATA["pick"]
    why = why_not(first)
    if b == first or not why or why == "needs a key" or (first, why, b, date.today()) in TOLD:
        return ""
    TOLD.add((first, why, b, date.today()))
    return f"{short(first)} {why}, so I'm using {short(b)}."


# how he says the models, and how the speech to text writes them down
QWEN = r"(?:qwen|qwen's|quen|kwen|quinn|queen|gwen|cuen|q wen|when)"
NAMED = {"haiku": r"(?:claude'?s? |cloud |anthropic'?s? )?(?:haiku|hai ku|hi ?ku|high ?ku|high ?coup|hiku|haiko)(?:'s)?(?: 5(?:[. ]5)?)?|claude|cloud|anthropic",
         "helium": r"(?:(?:google'?s? )?(?:gemini |gemeni |jemini )?)(?:helium|heelium|healium)|(?:the )?smart(?:est|er)(?: one)?",
         "hydrogen": r"(?:(?:google'?s? )?(?:gemini |gemeni |jemini )?(?:4 |four )?)hydrogen|gemini (?:4|four)",
         "gemini": r"(?:google'?s? )?(?:gemini|gemeni|geminai|jiminy|jemini|gemini's)(?: 3(?:[. ]8)?)?(?: flash)?|google flash",
         "local": rf"(?:local|free|offline|my pc'?s?|(?:local |free |offline |small |smaller |little )?{QWEN}(?: ?3(?:[. ]5)?)?(?:[- ]?(?:4|four)[- ]?b)?|(?:local )?(?:4|four)[- ]?(?:b|bee?)|small|smaller|little)(?: one| {QWEN})?|bionic",
         "big": rf"(?:local )?(?:(?:big|bigger|large|larger) (?:local )?)?(?:{QWEN}(?: ?3(?:[. ]5)?)?[- ]?)?(?:9|nine)[- ]?(?:b|bee?)(?: one| {QWEN})?|(?:big|bigger|large|larger)(?: local)?(?: one| {QWEN})?",
         "reader": r"(?:google'?s? )?(?:gemma|jemma)(?: 4)?(?: 26 ?b)?"}
ONLY_WITH_MODEL = re.compile(r"claude|cloud|anthropic|(?:the )?smart(?:est|er)(?: one)?|local|free|offline|my pc'?s?|quinn|queen|gwen|when|bionic|(?:small|smaller|little|big|bigger|large|larger)(?: local)?(?: one)?")    # alone these can mean something else, such as the tab with claude.ai
OTHERS = r"(?:chat ?gpt|gpt[\w. -]*|open ?ai|opus|sonnet|fable|llama|mistral|deep ?seek|grok|copilot)(?: [\d.]+)?"
MODEL = r"(?:(?:ai |language )?(?:model|brain)s?|ai|llm)"
POLITE = re.compile(r"^(?:(?:i (?:want|need|would like|'d like)|i'd like|i wanna|let's|lets|can (?:i|we)|could (?:i|we)|may i|you (?:can|should|have to|need to)|please|go and|bebop|to|you to|just|start|maybe)\b[, ]*)+")
BEFORE = {"b": ""}    # the model he had before the last change


def named(name):
    own = next((b for b, n in DATA["names"].items() if " ".join(n.lower().split()) == name), None)    # what he calls it himself
    return own or next((b for b, words in NAMED.items() if re.fullmatch(words, name)), None)


def asked(t):
    """The model to change to in "use gemini", "switch the model to the Qwen model" and the like. "?" for one he doesn't have, or None if it's about something else.
    t is what he said without the polite words."""
    t = POLITE.sub("", " ".join(re.sub(r"[,!?\"]", " ", t).split()))
    t = re.sub(r"(?: (?:now|instead|again|please|for me|for now|right now|from now on|bebop))+$", "", t)
    do = r"(?:use|using|switch|switching|swap|swapping|change|changing|move|go|set|put|make|turn|run|running|select|pick|choose|activate|talk|think|answer|be|have|try)"
    if re.fullmatch(rf"(?:switch|swap|change|toggle|cycle)(?: between| through| up| out)?(?: the| your| my| to)*(?: (?:another|a different|a new|other|different|next|ai))*(?: {MODEL})|(?:use|try|give me|go to|switch to|change to|swap to)(?: (?:the|a))?(?: (?:another|different|other|next)) {MODEL}|(?:next|another) {MODEL}", t):
        return following()
    if re.fullmatch(rf"(?:switch|swap|change|go|put|set)(?: back)?(?: (?:the|your|my))? {MODEL} back|(?:switch|swap|change|go) back to the (?:last|previous|old|other|first) {MODEL}", t):
        return BEFORE["b"] or following()
    # "switch from haiku to gemini", "switch the model to qwen", "change yourself into gemini", "make the model haiku"
    m = re.fullmatch(rf"{do}(?: back| over)?(?: from .+?)?((?: (?:the|your|my|current|it|you|yourself|bebop|bebop's))*(?: {MODEL}(?: you use| you're using| you are using)?)?)(?: back| over)?(?: (?:to|into|on|onto|as|with|be|using|use))*(?: (?:the|your|my|an|a))? (.+?)((?: (?:ai|language|one))* ?{MODEL}| mode)?", t) \
        or re.fullmatch(rf"()(.+?)( {MODEL}| mode)", t)
    if not m:
        return None
    sure = re.search(rf"\b{MODEL}\b", m[1]) or m[3] or re.search(r"\bfrom (?:the )?(?:claude|haiku|gemini|qwen|local)", t) or re.match(r"(?:use|using|run|running|think|answer|talk)\b", t) and re.fullmatch(r"claude|(?:the )?local one|qwen.*", m[2])
    name = re.sub(r"^(?:the|your|my) ", "", m[2].strip())
    b = named(name)
    if b:
        if not sure and b != "big" and t.startswith(("go ", "have ", "be ")):    # "go to gemini" is the website
            return None
        return b if sure or name in (n.lower() for n in DATA["names"].values()) or not ONLY_WITH_MODEL.fullmatch(name) else None
    return "?" if re.fullmatch(OTHERS, re.sub(r"^claude ", "", name)) and sure and re.match(do, t) else None


def following():
    """The next model in his panel that can answer, and around again."""
    mine = [b for b in rows() if b != "reader" and (b not in DATA["hidden"] or b == DATA["pick"])]
    at = mine.index(DATA["pick"])
    return next((b for b in mine[at + 1:] + mine[:at] if b == "local" or b not in HOME and has_key(b) or b == "big" and actions.HAVE["big"] and not why_not(b)), "local")


def asks_which(t):
    """"Which models do you have?", "what model are you using?" """
    t = POLITE.sub("", " ".join(re.sub(r"[,!?\"]", " ", t).split()))
    return bool(re.fullmatch(rf"(?:what|which)(?: (?:ai|other|all the))* {MODEL} (?:do you have|can you (?:use|switch to|run on)|are there|can i (?:use|pick|choose|switch to|swap to)|have you got|are available)|(?:list|show|tell)(?: me)?(?: (?:the|your|all|all the|all your))? {MODEL}", t))


# ---- Haiku's thinking
SEVERAL = re.compile(r"\b(?:and then|then|after that|afterwards|step by step|one by one|each of|all of (?:them|my|the))\b")
HARD = re.compile(r"\b(?:plan|planning|schedule|organi[sz]e|compare|comparison|versus|vs|pros and cons|difference between|better|best|worth it|recommend|which (?:one )?should|should i|figure out|work out|calculate|solve|analy[sz]e"
                  r"|fix|repair|debug|troubleshoot|diagnose|broken|crash\w*|error|(?:isn't|not|doesn't|won't|stopped|can't get \w+ to) (?:work\w*|open\w*|load\w*|start\w*|connect\w*)|what's wrong|how (?:do|can|should) i)\b")
THINK_HARD = re.compile(r"\bthink (?:about|hard|harder|it (?:over|through)|carefully|deeply|more|again|first)\b|\btake your time\b|\bthink\W*$")
WRONG = re.compile(r"^(?:no+|nope|nah)\b(?!\W*(?:thanks|thank|problem|worries|need|one|it's (?:ok|fine)))(?=\W+\w)|\bthat's (?:wrong|not (?:it|right|correct|what|the))|^(?:wrong|incorrect)\b|\byou(?:'re| are| got (?:it|that)) wrong\b|^(?:please )?(?:try|do it) (?:it )?again\b|\bnot (?:that|this) one\b")


def thinks(line, before=False, drawing=False):
    """Should Haiku think first? On Auto the words decide, without asking a model. before: did Bebop say something already that can be wrong. Not sure means no: The user wants him fast."""
    if DATA["think"] != "auto":
        return DATA["think"] == "on"
    t = " ".join(line.lower().replace("’", "'").split()).strip(" .!?")
    t = re.sub(r"^(?:(?:hey|ok|okay|so|bebop)\b[, ]*)+", "", t)
    if drawing or THINK_HARD.search(t) and not re.search(r"\bwhat do you think\b", t) or before and WRONG.search(t):
        return True
    return bool(actions.MORE.search(t) or HARD.search(t) or SEVERAL.search(t) and len(t.split()) > 5)


def asked_thinking(t):
    """"off", "auto" or "on" in "turn thinking off" and the like, or None. t is what he said without the polite words."""
    word = r"(?:the |your |haiku's |haiku )?thinking(?: mode)?"
    m = re.fullmatch(rf"(?:turn|switch|set|put|change|make) {word}(?: back)?(?: to| on)?(?: to)? (off|on|auto|automatic)(?: again| now)?|(?:turn|switch) (off|on) {word}|{word} (off|on|auto|automatic)|(enable|disable) {word}", t)
    if not m:
        return None
    return {"enable": "on", "disable": "off", "automatic": "auto"}.get(m[m.lastindex], m[m.lastindex])


def set_thinking(k):
    with LOCK:
        DATA["think"] = k
        save()


def hard(line):
    """Is this a hard question, for the smartest model? By the words alone, like thinks()."""
    t = " ".join(line.lower().replace("’", "'").split()).strip(" .!?")
    return len(t.split()) > 3 and bool(HARD.search(t) or THINK_HARD.search(t) and not re.search(r"\bwhat do you think\b", t))


# ---- asking
def rest(b, seconds, why):
    RESTS[b] = (time.time() + seconds, why)


def ask(b, system, messages, tools, most, think=True):
    """One request to an online model. messages and the answer look the way the local server has them, so hands.py works the same with each."""
    return ask_haiku(system, messages, tools, most, think) if b == "haiku" else ask_gemini(b, system, messages, tools, most, think)


CLIENT = {"key": None, "it": None}    # one for all requests: loading Anthropic's package and a new connection each time cost seconds


def client(timeout):
    import anthropic
    k = key("haiku")
    with LOCK:
        if CLIENT["key"] != (k, timeout):
            CLIENT.update(key=(k, timeout), it=anthropic.Anthropic(api_key=k, timeout=timeout, max_retries=1))
        return CLIENT["it"]


def get_ready():
    """Loads what Haiku needs in the background and says hello to Anthropic, which costs nothing. On 30 December 2026 the first request after a start took 22 seconds, the next one 2.
    Returns a line with the times for check.txt, or "" if Haiku can't be asked now. With a model of this PC chosen, nothing leaves the PC."""
    if DATA["pick"] in HOME or why_not("haiku"):
        return ""
    start = time.time()
    try:
        it = client(60)
        loaded = time.time()
        it.with_options(timeout=30, max_retries=0).models.retrieve(BRAINS["haiku"]["model"])
        how = f"connected in {time.time() - loaded:.1f} s"
    except Exception as e:    # only a warm-up: a real request will tell what is wrong
        if "loaded" not in locals():
            return f"haiku: not ready, {type(e).__name__}"
        how = f"no connection after {time.time() - loaded:.1f} s, {type(e).__name__}"
    return f"haiku: loaded in {loaded - start:.1f} s, {how}"


SLOW = "is too slow right now"


def patience(b, think=False):
    """How many seconds Google gets. Two of its models once took 45 seconds each to give nothing, so the second one gets little time when the first was just too slow."""
    if any(x != b and time.time() < RESTS.get(x, (0, ""))[0] and RESTS[x][1] == SLOW for x in GOOGLE):
        return 12
    return 40 if think and b != "gemini" else 20


def picture_size(url):
    """(width, height) from the start of a JPEG in a data: address, or None."""
    try:
        raw = base64.b64decode(url.split(",", 1)[1])
    except (ValueError, IndexError):
        return None
    i = 2
    while i + 9 < len(raw) and raw[i] == 0xFF:
        if 0xC0 <= raw[i + 1] <= 0xCF and raw[i + 1] not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(raw[i + 7:i + 9], "big"), int.from_bytes(raw[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(raw[i + 2:i + 4], "big")
    return None


# Claude finds spots well in pixels and badly from 0 to 1000, which the rest of Bebop uses. So the words and the numbers change on the way there and back.
SCALES = (("x and y go from 0 to 1000 across the picture: 0,0 is the top left corner and 1000,1000 the bottom right.",
           "x and y for clicking, scrolling and pointing are pixels in the newest picture. Its size is written beside it, and 0,0 is its top left corner."),
          ("{\"x\": 0 to 1000, \"y\": 0 to 1000,", "{\"x\": pixels from the left, \"y\": pixels from the top,"))


def in_pixels(line):
    for old, new in SCALES:
        line = line.replace(old, new)
    return line


def scaled(name, args, size, back=False):
    """The spots in a tool's input from pixels to 0-1000, or back. Only for tools that point at the screen: a drawn card has its own scale."""
    if not size or name not in ("click", "scroll", "point_out") or not isinstance(args, dict):
        return args
    to = lambda v, whole: v if isinstance(v, bool) or not isinstance(v, (int, float)) else round(v * whole / 1000) if back else max(0, min(1000, round(v * 1000 / whole)))
    spot = lambda d: {k: to(v, size[0]) if k == "x" else to(v, size[1]) if k == "y" else v for k, v in d.items()} if isinstance(d, dict) else d
    out = spot(args)
    if isinstance(out.get("marks"), list):
        out["marks"] = [spot(m) for m in out["marks"]]
    return out


def scaled_text(line, size):
    """The same for an answer that is only JSON with a spot, or with the corners of a box."""
    m = re.fullmatch(r"\s*(?:```(?:json)?)?\s*(\{.*\})\s*(?:```)?\s*", line, re.S)
    try:
        got = json.loads(m[1]) if m and size else None
    except ValueError:
        got = None
    if not isinstance(got, dict):
        return line
    box = lambda v: isinstance(v, list) and len(v) == 4 and all(isinstance(n, (int, float)) for n in v)
    got = {k: [round(n * 1000 / size[i % 2]) for i, n in enumerate(v)] if box(v) else v for k, v in got.items()}
    return json.dumps(scaled("click", got, size), ensure_ascii=False)


def arguments(call):
    raw = call["function"].get("arguments")
    try:
        got = json.loads(raw) if isinstance(raw, str) and raw.strip() else raw or {}
    except ValueError:
        got = {}
    return got if isinstance(got, dict) else {}


def for_claude(messages):
    """The conversation in Claude's own form. Returns it and the size of the newest picture."""
    out = []
    newest = [part["image_url"]["url"] for m in messages if isinstance(m.get("content"), list) for part in m["content"] if part["type"] == "image_url"]
    size = picture_size(newest[-1]) if newest else None

    def add(role, blocks):
        if out and out[-1]["role"] == role:
            out[-1]["content"] += blocks
        elif blocks:
            out.append({"role": role, "content": blocks})
    name = lambda i: re.sub(r"[^A-Za-z0-9_-]", "_", str(i)) or "call"
    for m in messages:
        c = m.get("content")
        if m["role"] == "tool":
            add("user", [{"type": "tool_result", "tool_use_id": name(m["tool_call_id"]), "content": str(c)}])
        elif m["role"] == "assistant":
            calls = m.get("tool_calls") or []
            kept = next((x["_claude"] for x in calls if "_claude" in x), None)
            text = [{"type": "text", "text": c.strip()}] if isinstance(c, str) and c.strip() else []
            add("assistant", list(kept) if kept else text + [{"type": "tool_use", "id": name(x.get("id")), "name": x["function"]["name"],
                "input": scaled(x["function"]["name"], arguments(x), size, back=True)} for x in calls])
        elif isinstance(c, list):
            blocks = []
            for part in c:
                if part["type"] == "text":
                    blocks.append({"type": "text", "text": in_pixels(part["text"])})
                    continue
                url = part["image_url"]["url"]
                wide = picture_size(url)
                if wide:
                    blocks.append({"type": "text", "text": f"The picture is {wide[0]} pixels wide and {wide[1]} high:"})
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": url[5:].split(";")[0], "data": url.split(",", 1)[1]}})
            add("user", blocks)
        elif str(c).strip():
            add("user", [{"type": "text", "text": str(c)}])
    return out, size


# without thinking it can write a tool call as text, and then nothing happens
PLAINLY = yours.fill("When you use a tool, you may say a brief sentence first. If no tool can do what $OWNER asked for, say so instead of guessing. Do not include internal or system XML tags in your answer.")


@contextlib.contextmanager
def haiku_errors():
    """Whatever goes wrong at Anthropic: Haiku rests for a while, and the next model gets the request."""
    import anthropic
    try:
        yield
    except anthropic.AuthenticationError:
        rest("haiku", 3600, "doesn't accept my key")
        raise Unavailable from None
    except anthropic.RateLimitError as e:
        wait = e.response.headers.get("retry-after", "")
        rest("haiku", min(3600, max(20, float(wait) if re.fullmatch(r"\d+(?:\.\d+)?", wait) else 60)), "has too many requests right now")
        raise Unavailable from None
    except anthropic.APIStatusError as e:
        kind = getattr(e, "type", None) or ""
        if e.status_code == 402 or kind == "billing_error" or "credit balance" in str(e).lower():
            rest("haiku", 600, "has no credit left")
        elif e.status_code >= 500:
            rest("haiku", 60, "is down right now")
        else:
            rest("haiku", 30, f"gave error {e.status_code}")
        raise Unavailable(str(e)[:200]) from None
    except anthropic.APIConnectionError:
        rest("haiku", 30, "can't be reached")
        raise Unavailable from None
    except Exception as e:
        if not type(e).__module__.startswith("httpx"):
            raise
        rest("haiku", 30, "can't be reached")    # the line broke in the middle of an answer
        raise Unavailable from None


def ask_haiku(system, messages, tools, most, think):
    talk, size = for_claude(messages)
    body = {"model": BRAINS["haiku"]["model"], "max_tokens": most + 6000,    # its thinking counts too
            "system": [{"type": "text", "text": in_pixels(system), "cache_control": {"type": "ephemeral"}}],    # the tools and rules cost a tenth when they are asked again within 5 minutes
            "messages": talk, "thinking": {"type": "adaptive" if think else "disabled"}, "output_config": {"effort": "medium" if think else "low"}}
    if not think:
        body["system"].append({"type": "text", "text": PLAINLY})
    if tools:
        body["tools"] = [{"name": t["function"]["name"], "description": t["function"]["description"], "input_schema": t["function"]["parameters"]} for t in tools]
    with haiku_errors():
        got = client(60).messages.create(**body)
    u = got.usage
    count("haiku", u.input_tokens, u.cache_creation_input_tokens or 0, u.cache_read_input_tokens or 0, u.output_tokens)
    text = "\n".join(b.text for b in got.content if b.type == "text").strip()
    if got.stop_reason == "refusal":
        return {"content": text or "Haiku won't help with that one."}
    if got.stop_reason == "max_tokens":    # a tool call can be cut in half, so none of them runs
        return {"content": text or "That got too long for me, so I didn't finish it. Try asking for less at once."}
    calls = [{"id": b.id, "type": "function", "function": {"name": b.name, "arguments": json.dumps(scaled(b.name, b.input, size), ensure_ascii=False)}} for b in got.content if b.type == "tool_use"]
    if calls:    # its thinking has to go back exactly as it came
        calls[0]["_claude"] = [b.model_dump(mode="json", exclude_none=True) for b in got.content]
    return {"content": text if calls else scaled_text(text, size), "tool_calls": calls}


def stream_haiku(system, messages, most, feed):
    """Haiku for Skydive mode: feed gets its words while they come in, and ends the answer by returning False. Returns True if it came to its end."""
    import anthropic
    talk, _ = for_claude(messages)
    body = {"model": BRAINS["haiku"]["model"], "max_tokens": most, "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": talk, "thinking": {"type": "disabled"}, "output_config": {"effort": "low"}}
    with haiku_errors(), client(60).messages.stream(**body) as got:
        try:
            return all(feed(text) for text in got.text_stream)
        finally:    # also when it was cut off: what it read and wrote costs money
            try:
                u = got.current_message_snapshot.usage
            except AssertionError:    # it broke off before the first word
                u = anthropic.types.Usage(input_tokens=0, output_tokens=0)
            count("haiku", u.input_tokens, u.cache_creation_input_tokens or 0, u.cache_read_input_tokens or 0, u.output_tokens)


def for_gemini(messages, b="gemini"):
    """Google wants its own mark back on the first tool call of an answer. Calls that another model made, also another one of Google, get the word that Google gives for that."""
    out = []
    for m in messages:
        m = dict(m)
        if m.get("tool_calls"):
            m["tool_calls"] = [{k: v for k, v in c.items() if k not in ("_claude", "_by") and (k != "extra_content" or c.get("_by", b) == b)} | {"type": "function"} for c in m["tool_calls"]]
            first = m["tool_calls"][0]
            if not first.get("extra_content"):
                first["extra_content"] = {"google": {"thought_signature": "skip_thought_signature_validator"}}
        out.append(m)
    return out


def ask_gemini(b, system, messages, tools, most, think=False):
    new = b != "gemini"    # Helium and Hydrogen think more, and that counts in max_tokens
    body = {"model": BRAINS[b]["model"], "max_tokens": most + (16000 if new else 4000), "reasoning_effort": "medium" if new and think else "low", "messages": [{"role": "system", "content": system}] + for_gemini(messages, b)}
    if tools:
        body["tools"] = tools
    req = urllib.request.Request(GEMINI + "chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + key(b)})
    try:
        with urllib.request.urlopen(req, timeout=patience(b, think)) as r:
            got = json.load(r)
        choice = got["choices"][0]
        msg = choice.get("message") or {}
    except urllib.error.HTTPError as e:
        gemini_error(e.code, e.read().decode("utf-8", "ignore"), b)
        raise Unavailable from None
    except (OSError, ValueError, KeyError, IndexError) as e:
        slow = isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)
        rest(b, 300 if slow else 30, SLOW if slow else "can't be reached")
        raise Unavailable from None
    u = got.get("usage") or {}
    count(b, u.get("prompt_tokens") or 0, answer=max(u.get("completion_tokens") or 0, (u.get("total_tokens") or 0) - (u.get("prompt_tokens") or 0)))
    calls, text = msg.get("tool_calls") or [], (msg.get("content") or "").strip()
    if choice.get("finish_reason") == "length":
        return {"content": text or "That got too long for me, so I didn't finish it. Try asking for less at once."}
    if not calls and not text:
        return {"content": f"{short(b)} gave me no answer to that. Try asking it another way."}
    # its own boxes start with the top edge, everyone else's with the left one
    text = re.sub(r"(\"box_2d\"\s*:\s*\[)\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\]", r"\1\3, \2, \5, \4]", text)
    for i, c in enumerate(calls):
        c["id"] = c.get("id") or f"call_{time.time_ns()}_{i}"
        c["_by"] = b
    return {"content": text, "tool_calls": calls}


def gemini_error(code, body, b="gemini"):
    if code == 429:
        most = re.search(r"\"quotaValue\"\s*:\s*\"?(\d+)|\blimit: (\d+)", body)
        if re.search(r"per ?day", body, re.I):    # Google tells its real limit here, which it doesn't publish
            with LOCK:
                if most and int(most[1] or most[2]) > 0:
                    DATA["limits"][b] = int(most[1] or most[2])
                DATA["quota"][b] = {**(DATA["quota"].get(b) or {}), "gone": google_day()}
                save()
            return
        wait = re.search(r"\"retryDelay\"\s*:\s*\"(\d+)", body)
        rest(b, min(600, max(20, int(wait[1]) if wait else 60)), "has too many requests right now")
    elif code in (401, 403) or "API key not valid" in body or "API_KEY_INVALID" in body:
        for x in GOOGLE:    # they share it
            rest(x, 3600, "doesn't accept my key")
    elif code == 404:
        rest(b, 3600, "isn't offered by Google right now")
    elif code >= 500:
        rest(b, 60, "is down right now")
    else:
        rest(b, 30, f"gave error {code}")


def ask_reader(system, question, most):
    """One request to the model that reads files, at Cloudflare. It gets no tools and no conversation, only the text and his question. Returns its words."""
    body = {"model": BRAINS["reader"]["model"], "max_completion_tokens": most, "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": question}]}
    try:
        got = cloudflare("v1/chat/completions", body, 60)
        said = got["choices"][0]["message"].get("content") or ""
    except urllib.error.HTTPError as e:
        reader_error(e.code, e.read().decode("utf-8", "ignore"))
        raise Unavailable from None
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        rest("reader", 30, "can't be reached")
        raise Unavailable from None
    u = got.get("usage") or {}
    count("reader", u.get("prompt_tokens") or (len(system) + len(question)) // 3, answer=u.get("completion_tokens") or len(said) // 3)
    said = re.sub(r"<think>.*?</think>", "", said, flags=re.S).strip()
    if not said:
        rest("reader", 30, "gave no answer")
        raise Unavailable
    return said


def reader_error(code, body):
    if code == 429 and re.search(r"\b(?:3036|4006)\b|daily free|10,000 neurons", body):
        with LOCK:
            DATA["quota"]["reader"] = {**(DATA["quota"].get("reader") or {}), "gone": quota_day("reader")}
            save()
    elif code == 429:
        rest("reader", 30, "is busy right now")
    elif re.search(r"\b(?:5035|5028|5007|3042)\b", body):
        rest("reader", 3600, "isn't offered for free any more")
    elif code in (401, 403):
        rest("reader", 3600, "doesn't accept my key")
    elif code >= 500 or code == 408:
        rest("reader", 60, "is down right now")
    else:
        rest("reader", 30, f"gave error {code}")
