"""What Bebop learned from OpenUltron (github.com/codeWithNitish01/OpenUltron): reminders at a time, a morning brief, weather, news,
memory, routines, mail, the calendar and PC care. This file understands the sentences and does the work. abilities_page.py shows it.

What the user saves stays in abilities.json next to this file. The mail password and the calendar's address are locked with his Windows account.
Words that other people wrote (mail, calendar, news, the clipboard) are never given to a model that has tools or is online."""
import yours
import base64
import email
import email.header
import email.message
import email.utils
import html
import imaplib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zoneinfo
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree

import actions
import brains
import when

HERE = Path(__file__).parent
FILE = HERE / "abilities.json"
USAGE = HERE / "app usage.json"
LOCK = threading.RLock()


def blank():
    return {"reminders": [], "facts": [], "routines": [], "city": None, "secrets": {}, "mail": "", "usage": True, "briefed": ""}


def load():
    data = blank()
    try:
        got = json.loads(FILE.read_text(encoding="utf-8"))
        data.update({k: got[k] for k in data if k in got and (data[k] is None or type(got[k]) is type(data[k]))})
        data["reminders"] = [r for r in data["reminders"] if isinstance(r, dict) and isinstance(r.get("at"), (int, float)) and r.get("text")]
        data["facts"] = [f for f in data["facts"] if isinstance(f, str)]
        data["routines"] = [r for r in data["routines"] if isinstance(r, dict) and r.get("say") and isinstance(r.get("steps"), list)]
        if not (isinstance(data["city"], dict) and {"name", "lat", "lon"} <= set(data["city"])):
            data["city"] = None
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, AttributeError):
        try:    # keep the broken file, so nothing is lost
            FILE.replace(FILE.with_suffix(".broken.json"))
        except OSError:
            pass
        data = blank()
    return data


DATA = load()


def save():
    with LOCK:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(DATA, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, FILE)


# ---------------------------------------------------------------- understanding him

POLITE = r"(?:what(?:'?s| is| are)|tell me(?: about)?|give me|show me|check|read(?: me)?|how(?:'s| is)|do i have|get(?: me)?)"
DAYWORD = rf"(today|tonight|tomorrow|this week|this weekend|{when.DAY}|now|right now|outside|today's|tomorrow's)"
SECRET = re.compile(r"\b(?:pass ?words?|pass ?codes?|pin(?: code| number)?|cvv|credit card|debit card|card number|api key|secret key|seed phrase|recovery (?:code|phrase)|one[- ]time code|security code)\b|\b(?:\d[ -]?){13,19}\b|\bsk-[\w-]{12,}", re.I)
COMMAND = r"(?:open|close|play|pause|turn|set|volume|brightness|mute|unmute|start|launch|go|put|show|search|switch|minimi[sz]e|maximi[sz]e|lock|take|skip|stop|remind|read|tell|check|add|make|resume|give|what|remember|write|scroll|press|click|maximize)"
NOT_ROUTINE = re.compile(r"(?:yes|yeah|no|nope|stop|okay|ok|cancel|hey|hello|hi|bebop|thanks|thank you|pause|play|done)")
PAGE = r"(?:the |your |my )?(?:abilities|ability|ultron|open ultron|openultron)(?: (?:page|tab|panel|screen))?"


def said(line):
    """His words with their capitals, but without the polite ones around them."""
    keep = " ".join(line.replace("’", "'").split()).strip(" .!?,")
    small = actions.plain(keep)
    at = keep.lower().rfind(small)
    return keep[at:at + len(small)] if small and at >= 0 else keep


def fix(t):
    """Me and my, from Bebop's side: "I park on level 3" becomes "you park on level 3"."""
    turn = {"i": "you", "i'm": "you're", "i've": "you've", "i'll": "you'll", "i'd": "you'd", "my": "your", "mine": "yours", "me": "you", "myself": "yourself", "am": "are"}
    return re.sub(r"\b(?:i'm|i've|i'll|i'd|i|my|mine|me|myself|am)\b", lambda m: turn[m[0].lower()], t, flags=re.I)


def steps(text):
    """The parts of a routine: "volume 40, open Netflix and mute" has three. "And" only counts before another command."""
    parts = re.split(rf"\s*[,;]\s*(?:and then |then |and )?|\s+(?:and then|then)\s+|\s+and\s+(?={COMMAND}\b)", text, flags=re.I)
    return [p for p in (when.clean(p) for p in parts) if p]


def same(phrase):
    return " ".join(re.sub(r"[^\w' ]", " ", phrase.lower()).split())


def routine(line):
    """The routine he just called by its phrase."""
    want = same(line), same(said(line))
    return next((r for r in DATA["routines"] if same(r["say"]) in want), None)


def wants(line, now=None):
    """(what, details) if he asks for one of these abilities, otherwise None. Only whole sentences count, so other requests aren't caught."""
    keep = said(line)
    t = keep.lower()
    is_ = lambda pattern: re.fullmatch(pattern, t, re.I)
    if is_(rf"(?:open|show|go to|switch to|bring up)(?: me)? {PAGE}|{PAGE}"):
        return "page", True
    if is_(rf"(?:close|hide|leave|exit) {PAGE}|(?:go )?back to (?:the |your )?(?:main|normal|first|home) (?:page|screen of bebop)"):
        return "page", False
    # ---- routines
    m = re.fullmatch(r"(?:when(?:ever)?|if) i (?:say|tell you) [\"'“]?(.{2,40}?)[\"'”]?(?:,| then|:)\s*(?:then |you should |please |i want you to )*(.+)", keep, re.I) \
        or re.fullmatch(rf"(?:when(?:ever)?|if) i (?:say|tell you) [\"'“]?(.{{2,40}}?)[\"'”]? ({COMMAND}\b.+)", keep, re.I) \
        or re.fullmatch(r"(?:make|create|add|save) (?:a |an )?(?:new )?routine (?:called |named )?[\"'“]?(.{2,40}?)[\"'”]?(?::|,| that| to| which)\s*(.+)", keep, re.I)
    if m:
        return "new_routine", (when.clean(m[1]), steps(m[2]))
    m = re.fullmatch(r"(?:delete|remove|forget|cancel) (?:the |my )?(?:routine (?:called |named )?(.+)|(.+?) routine)", keep, re.I)
    if m:
        return "drop_routine", m[1] or m[2]
    if is_(rf"(?:{POLITE} )?(?:all )?(?:my |the )?routines(?: do i have)?|(?:what|which) routines (?:do i|do you) have"):
        return "routines", None
    # ---- reminders
    if is_(rf"(?:{POLITE} )?(?:me )?(?:all )?(?:of )?(?:my |the |any )?(?:reminders|alarms)(?: (?:do i have|set|coming up|for today|today))?|(?:what|which) (?:reminders|alarms) do i have"):
        return "reminders", None
    m = re.fullmatch(r"(?:cancel|delete|remove|forget|clear|turn off) (?:all (?:of )?)?(?:the |my )?(?:(.*?) )?(reminders?|alarms?)(?: (?:to|about|for|at|called) (.+))?", keep, re.I)
    if m and not (m[2].lower() == "alarm" and not (m[1] or m[3])):    # "turn off the alarm" stops the sound that rings now
        what = m[1] or m[3] or ""
        return "drop_reminder", "all" if m[2].lower().endswith("s") and not what else re.sub(r"^(?:last|next|current)$", "", what)
    m = re.match(r"(?:(?:set|make|create|add|give me)(?: me)? (?:a |an |another )?(?:new )?(?:reminder|alarm)|remind me|wake me(?: up)?|don'?t let me forget)\b(.*)", keep, re.I)
    if m:
        alarm = bool(re.search(r"\balarm\b|\bwake me", m[0][:25], re.I))
        if alarm and re.search(rf"\bfor (?:{when.NUM}|an?|half an) (?:minute|min|second|sec|hour)s?\b", t):
            return None    # "an alarm for 10 minutes" is a timer
        got = when.find(m[1], now)
        what = when.clean(re.sub(r"^(?:to|that|about|of|for|saying|called)\b\s*", "", when.clean(got[2] if got else m[1]), flags=re.I))
        what = re.sub(r"\s+(?:at|on|for|to|by|and)$", "", re.sub(r"^(?:to|that|about)\s+", "", what, flags=re.I), flags=re.I)
        return "remind", (got[0] if got else None, got[1] if got else "", what or ("Wake up" if "wake" in t[:9] else "Alarm" if alarm else ""), alarm)
    # ---- weather and the brief
    m = re.fullmatch(r"(?:my (?:home )?(?:city|town|location) is|i live in|set my (?:home )?(?:city|town|location) to|change my (?:city|town|location) to) (.{2,60})", keep, re.I)
    if m:
        return "city", m[1]
    m = is_(rf"(?:{POLITE} )?(?:the |a )?{DAYWORD}? ?(?:the )?(?:weather|forecast|weather forecast|weather like)(?: going to be| gonna be)?(?: like)?(?: (?:be|for|on))? ?{DAYWORD}?(?: like)?(?: (?:in|for|at) (.+?))?(?: {DAYWORD})?")
    if m:
        return "weather", (m[3] or "", day_of(m[1] or m[2] or m[4]))
    m = is_(rf"what(?:'s| is| will)(?: the)? weather (?:going to )?(?:be )?(?:like )?(?:in (.+?))? ?{DAYWORD}?") \
        or is_(rf"(?:is it going to|will it|is it gonna|does it look like it will|is it)() ?(?:rain|raining|be (?:hot|cold|sunny|warm)|snow|snowing|cold|hot|warm)(?: outside)? ?{DAYWORD}?") \
        or is_(rf"(?:do|will|should) i (?:need|take|bring)() (?:an umbrella|a jacket|a coat) ?{DAYWORD}?") or is_(rf"how (?:hot|cold|warm) is it() ?{DAYWORD}?")
    if m:
        return "weather", (m[1] or "", day_of(m[2]))
    m = is_(r"(?:what(?:'?s| is) the (?:current |local )?time|what time is it|what time it is|(?:the )?(?:current |local )?time|how late is it)(?: right now| now| currently)? (?:in|at|over in) (?:the )?([^\d]{2,40}?)(?: right now| now| currently)?")
    if m and not re.search(r"\b(?:game|chess|video|song|movie|call|match|round|my|your|this|that|minutes?|hours?|screen|pc)\b", m[1]):
        return "time_in", m[1]
    if is_(r"good morning|(?:give me |read me |start |do |what's |show me )?(?:my |the |a )?(?:morning |daily )?(?:brief|briefing)|brief me|(?:how|what) does my day look(?: like)?|what's my day(?: look)? like|what do i have (?:going on )?today"):
        return "brief", None
    m = is_(rf"(?:{POLITE} )?(?:me )?(?:the |any |some |today's |latest )*(?:in the )?(?:news|headlines)(?: today)?(?: (?:about|on|for|from) (.+))?|what(?:'s| is) (?:happening|going on) in the (?:world|news)")
    if m:
        return "news", re.sub(r"^today$", "", m[1] or "")
    # ---- memory
    if is_(r"what do you (?:remember|know)(?: about me)?|what did i (?:ask|tell) you to remember|(?:show me |list )?(?:my memories|your memory|what you remember)(?: about me)?|what have you remembered"):
        return "facts", None
    m = re.fullmatch(r"(?:remember|don'?t forget|keep in mind|make a note|note) (?:that |this: |this )?((?!when\b|what\b|the (?:last|time)\b|how\b|who\b|me\b|to\b|it\b|us\b|if\b).{4,300})", keep, re.I)
    if m and not is_(r"remember .*\b(?:remember|yesterday we|we (?:talked|played))\b.*"):
        return "remember", m[1]
    m = re.fullmatch(r"forget (?:that |about |the fact that |what i said about |where |what )(.{3,200})", keep, re.I)
    if m and same(m[1]) not in ("it", "that", "this", "all that", "all of that", "we talked about", "i said"):
        return "forget", m[1]
    # ---- mail and the calendar
    if is_(r"(?:how (?:much|many)|what(?:'s| is) the (?:number|amount) of) (?:unread|new|unopened) (?:e-?mails?|mails?|meals?|males?|messages? (?:in|on) (?:my )?(?:gmail|mail|inbox))(?: (?:do i have|have i got|are there|i have|i got|did i get))?(?: (?:in|on) (?:my )?(?:gmail|inbox|mail))?(?: (?:now|right now|today|left))?"):
        return "mail", ("list", "")
    m = is_(rf"(?:{POLITE} )?(?:me )?(?:if i have |is there )?(?:any |my |the |some |a )*(?:new |unread |latest |recent |last )*(?:e-?mails?|mails?|inbox|gmail)(?: inbox)?(?: do i have| today)?(?: from (.+))?|did (.+?) (?:e-?mail|mail) me|(?:do i have|have i got|any) (?:any )?(?:new |unread )*(?:e-?mails?|mail)(?: from (.+))?")
    if m and not is_(r"(?:e-?mail|mail|gmail|inbox)"):
        return "mail", ("read" if is_(r"read .*(?:latest|last|newest|new) .*") or is_(r"what does (?:the|my) .*") else "list", re.sub(r"^my ", "", m[1] or m[2] or m[3] or ""))
    m = re.fullmatch(r"(?:write|draft|make|create)(?: me)? (?:an? |the )?(?:e-?mail )?(?:draft|e-?mail)(?: draft)? (?:to|for) (.+?) (?:saying|that says|telling (?:him|her|them)|about|with)(?: that)? (.+)", keep, re.I)
    if m:
        return "draft", (m[1], m[2])
    m = is_(rf"(?:{POLITE} )?(?:me )?(?:on |in )?(?:my |the )?(?:calendar|schedule|meetings|events|appointments|agenda)(?: (?:look like|like))?(?: (?:for|on))? ?{DAYWORD}?") \
        or is_(rf"(?:do i have|have i got) (?:any |a )?(?:meetings?|events?|appointments?|anything on my calendar) ?(?:on )?{DAYWORD}?") or is_(rf"what(?:'s| is) {DAYWORD} on my calendar")
    if m:
        return "calendar", (day_of(m[1]), 7 if (m[1] or "").startswith("this week") else 1)
    if is_(r"when(?:'s| is) my (?:next|first) (?:meeting|event|appointment)|what(?:'s| is) my next (?:meeting|event|appointment)|what(?:'s| is) next on my calendar"):
        return "next_event", None
    m = re.fullmatch(r"(?:add|put|create|make|schedule) (.+?) (?:to|on|in|into) (?:my |the )?(?:google )?calendar(.*)", keep, re.I)
    if m:
        got = when.find(m[1] + " " + m[2], now)
        return "add_event", (got[0] if got else None, re.sub(r"^(?:an? )?(?:(?:event|meeting) (?:called |named |for ))?", "", got[2] if got else m[1], flags=re.I))
    # ---- the PC
    m = is_(r"(?:set |turn |put )?(?:the |my )?(?:pc |pc's |computer )?(?:volume|sound)(?: up| down)?(?: to| at)? (\d{1,3}|" + when.NUM + r")(?: ?%| percent)?")
    if m:
        return "volume", level(m[1])
    m = is_(r"(?:set |turn |put |make )?(?:the |my )?(?:screen |monitor |screen's )?brightness(?: up| down)?(?: to| at)? (\d{1,3}|" + when.NUM + r")(?: ?%| percent)?")
    if m:
        return "brightness", level(m[1])
    if is_(r"(?:how(?:'s| is) (?:my|the) (?:pc|computer)(?: doing| running)?|(?:pc|computer|system) status|check (?:my|the) (?:pc|computer)|(?:what(?:'s| is) )?(?:my|the) (?:pc|system) status)"):
        return "status", None
    if re.search(r"\bram\b", t) and len(t.split()) <= 10 and not re.search(r"\b(?:buy|download|upgrade|install|ddr\d?|speed|mhz|price|cost|more ram|sticks?|what is ram|dodge|truck|game)\b", t) and not actions.MORE.search(t) \
            or re.search(r"\bmemory\b", t) and len(t.split()) <= 9 and re.search(r"%|\bpercent\b|\b(?:pc|pc's|computer|computer's) memory\b|\bmemory (?:is )?(?:usage|use|full|used)\b|\bmemory .*\b(?:pc|computer)\b|\bhow (?:much|full).*\bmemory\b", t) and not re.search(r"\b(?:remember|call|bebop|card|usb)\b", t):
        return "ram", None
    m = is_(r"(?:what(?:'s| is)|which (?:apps?|programs?)(?: is| are)?|who(?:'s| is)) (?:using|eating|taking|hogging)(?: up)? (?:so much |all |the most |most of |up )*(?:of )?(?:my |the )?(ram|memory|cpu|processor|disk space)")
    if m and m[1] != "disk space":
        return "top", "cpu" if m[1] in ("cpu", "processor") else "ram"
    if is_(rf"(?:{POLITE} )?(?:me )?(?:my |the |all )*start ?up (?:apps|programs)|(?:what|which) (?:apps|programs) (?:start|open|run) (?:with (?:windows|my pc|the pc)|at start ?up|when (?:my|the) pc starts|by themselves)"):
        return "startup", None
    m = re.fullmatch(r"(stop|disable|don'?t let|remove|enable|let|allow) (.+?) (?:from (?:starting|opening|running) |start(?:ing)? |open(?:ing)? |run(?:ning)? |from |in |at )?(?:up )?(?:with windows|with (?:my|the) pc|(?:at |on |from |in )?start ?up|when (?:my|the) pc starts)", keep, re.I)
    if m:
        return "set_startup", (m[2], m[1].lower() in ("enable", "let", "allow"))
    if is_(r"(?:clean|clear|delete|remove|empty)(?: up| out)? (?:all )?(?:my |the )?(?:temp|temporary|junk)(?: files| folder)?|clean (?:up )?my (?:pc|computer)|free up (?:some )?(?:disk )?space"):
        return "temp", None
    m = is_(r"(?:what|which) (?:apps?|programs?|games?) did i use (?:the )?(?:most )?(today|yesterday|this week)?|(?:show me |what's )?my (?:app usage|screen time)(?: for)? ?(today|yesterday|this week)?|how (?:long|much time) (?:was i|have i been|did i spend) on (?:my|the) (?:pc|computer) ?(today|yesterday|this week)?")
    if m:
        return "usage", ("", m[1] or m[2] or m[3] or "today")
    m = is_(r"how (?:long|much|much time) (?:did i|have i|was i) (?:use[d]?|play(?:ed)?|been (?:on|in|playing|using)|spen[dt] (?:on|in|playing)|on|in) (.+?) ?(today|yesterday|this week)?")
    if m and not re.search(r"\bhours?\b|\bsteam\b.*\btotal\b", t):
        return "usage", (m[1], m[2] or "today")
    # ---- what he copied, and what he holds up
    if is_(r"(?:what did i (?:just )?copy|(?:what's|what is) (?:on|in) my clipboard|read (?:me )?(?:my clipboard|what i copied))"):
        return "clipboard", ""
    m = is_(r"((?:summari[sz]e|explain|translate|fix|correct|shorten|rewrite|simplify|what does)(?: me)?) (?:what i(?: just)? copied|(?:the text )?(?:on|in|from) my clipboard|my clipboard|the copied text|the text i copied)(.*)")
    if m:
        return "clipboard", keep
    if is_(r"(?:what am i (?:holding|wearing|showing you)|(?:can you |do you )?see me|how do i look|what(?:'s| is) (?:this )?(?:in my hand|in front of (?:my|the) (?:camera|webcam))|(?:look at|look through|check|use) (?:my |the )?(?:camera|webcam)(?: and .+)?|what do you see (?:on|in|through|with) (?:my|the) (?:camera|webcam)|how many (?:calories|fingers) .*(?:holding|holding up|have here|this))"):
        return "camera", keep
    return None


def level(s):
    return max(0, min(100, int(when.num(s))))


def day_of(word):
    """0 for today, 1 for tomorrow and so on."""
    word = (word or "").lower()
    if word.startswith("tomorrow"):
        return 1
    if word in when.DAYS:
        return (when.DAYS.index(word) - datetime.now().weekday()) % 7 or 7
    if word == "this weekend":
        return max(0, 5 - datetime.now().weekday())
    return 0


# ---------------------------------------------------------------- reminders

REPEATS = {"day": "every day", "weekday": "every weekday"}


def often(r):
    return "" if not r.get("repeat") else REPEATS.get(r["repeat"], f"every {r['repeat'].capitalize()}")


def moment(r):
    at = datetime.fromtimestamp(r["at"])
    return f"{often(r)} at {when.say(at).split(' at ')[1]}" if r.get("repeat") else when.say(at)


def add_reminder(at, repeat, text, alarm=False):
    text = text[:200]
    with LOCK:
        DATA["reminders"].append({"at": at.timestamp(), "repeat": repeat, "text": text[:1].upper() + text[1:], "alarm": alarm})
        DATA["reminders"].sort(key=lambda r: r["at"])
        save()
    r = {"at": at.timestamp(), "repeat": repeat}
    return f"Your alarm is set for {moment(r)}." if alarm and text.lower() in ("alarm", "wake up") else f"Okay, I'll remind you {moment(r)}: {fix(text)}."


def list_reminders():
    rows = DATA["reminders"]
    if not rows:
        return "You have no reminders."
    return ("You have one reminder: " if len(rows) == 1 else f"You have {len(rows)} reminders: ") + "; ".join(f"{fix(r['text'])}, {moment(r)}" for r in rows[:6]) + ("." if len(rows) < 7 else ", and more on the Abilities page.")


def drop_reminder(which):
    with LOCK:
        rows = DATA["reminders"]
        if not rows:
            return "You have no reminders."
        words = set(same(which).split()) - {"the", "to", "my", "a"}
        gone = list(rows) if which == "all" else [r for r in rows if words and (words <= set(same(r["text"]).split()) or same(which) in same(moment(r)))][:1] if which else rows[:1] if len(rows) == 1 else []
        if not gone:
            return f"I don't see a reminder about {which}." if which else "Which one? " + list_reminders()
        DATA["reminders"] = [r for r in rows if not any(r is g for g in gone)]
        save()
    return "All reminders are gone." if len(gone) > 1 else f"I removed the reminder: {fix(gone[0]['text'])}."


def due(now=None):
    """The reminders whose moment has come: [(reminder, was it missed)]. One that repeats goes to its next time."""
    now = now or time.time()
    if not DATA["reminders"] or DATA["reminders"][0]["at"] > now:
        return []
    with LOCK:
        out, keep = [], []
        for r in DATA["reminders"]:
            if r["at"] > now:
                keep.append(r)
                continue
            out.append((dict(r), now - r["at"] > 120))
            if r.get("repeat"):
                keep.append({**r, "at": when.again(datetime.fromtimestamp(r["at"]), r["repeat"], datetime.fromtimestamp(now)).timestamp()})
        DATA["reminders"] = sorted(keep, key=lambda r: r["at"])
        save()
    return out


# ---------------------------------------------------------------- memory

STOP = set("a an the is are was were am be been i my me mine you your it its of on in at to for and or do does did what where when who which how that this have has had with from can could tell say about know remember like any".split())


def stem(w):
    w = w.removesuffix("'s")
    for end in ("ing", "ed", "es", "s"):
        if len(w) > len(end) + 2 and w.endswith(end):
            return w[:-len(end)]
    return w


def key_words(s):
    return {stem(w) for w in same(s).split() if w not in STOP}


def remember(fact):
    fact = when.clean(fact)[:300]
    if SECRET.search(fact):
        return "I don't keep passwords, codes or card numbers. Put those in a password manager."
    with LOCK:
        if same(fact) not in map(same, DATA["facts"]):
            if len(DATA["facts"]) >= 200:
                return "My memory is full. Remove something on the Abilities page first."
            DATA["facts"].append(fact)
            save()
    small = fact[:1].lower() + fact[1:] if re.match(r"(?:My|The|We|Our|A|An|It)\b", fact) else fact
    return f"Okay, I'll remember that {fix(small)}."


def forget(what):
    with LOCK:
        words = key_words(what)
        hits = [f for f in DATA["facts"] if words and words <= key_words(f)]
        if not hits:
            return "I have nothing like that in my memory."
        if len(hits) > 1:
            return "I know more than one thing about that: " + "; ".join(hits[:4]) + ". Say which one, or remove it on the Abilities page."
        DATA["facts"].remove(hits[0])
        save()
    return f"Forgotten: {fix(hits[0])}."


def list_facts():
    n = len(DATA["facts"])
    return "You haven't asked me to remember anything yet. Say \"remember that\" and the thing." if not n else "I remember that " + "; ".join(fix(f) for f in DATA["facts"][-6:]) + ("." if n < 7 else f", and {n - 6} more on the Abilities page.")


def about(line):
    """The things he asked Bebop to remember that fit this question, for the model."""
    words = key_words(line)
    hits = sorted(((len(words & key_words(f)), n, f) for n, f in enumerate(DATA["facts"]) if words & key_words(f)), reverse=True)
    return [f for _, _, f in hits[:5]]


# ---------------------------------------------------------------- routines

def new_routine(phrase, parts):
    if not parts:
        return "What should I do then? Say it like: when I say movie time, volume 40 and open Netflix."
    if len(same(phrase)) < 3 or NOT_ROUTINE.fullmatch(same(phrase)):
        return f"\"{phrase}\" is too common for a routine. Pick another phrase."
    if len(parts) > 12:
        return "That's too much for one routine. 12 steps is the most."
    with LOCK:
        old = [r for r in DATA["routines"] if same(r["say"]) == same(phrase)]
        DATA["routines"] = [r for r in DATA["routines"] if r not in old] + [{"say": phrase, "steps": parts}]
        save()
    return f"{'Changed' if old else 'Got it'}. When you say \"{phrase}\", I'll do this: {', then '.join(parts)}."


def drop_routine(which):
    with LOCK:
        gone = [r for r in DATA["routines"] if same(r["say"]) == same(which)]
        if not gone:
            return f"I don't have a routine called \"{which}\"."
        DATA["routines"].remove(gone[0])
        save()
    return f"The routine \"{gone[0]['say']}\" is gone."


def list_routines():
    rows = DATA["routines"]
    return "Your routines: " + ", ".join(r["say"] for r in rows) + "." if rows else "You have no routines yet. Say it like: when I say movie time, volume 40 and open Netflix."


# ---------------------------------------------------------------- weather and news

def get(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(8_000_000)


def place(name):
    """{name, lat, lon} of a city, from Open-Meteo. None if there is no such place."""
    got = json.loads(get("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({"name": name.split(",")[0].strip(), "count": 5, "language": "en"})))
    rows = got.get("results") or []
    country = same(name.split(",")[1]) if "," in name else ""
    hit = next((r for r in rows if country and country in same(f"{r.get('country', '')} {r.get('country_code', '')}")), rows[0] if rows else None)
    return hit and {"name": hit["name"], "country": hit.get("country", ""), "lat": hit["latitude"], "lon": hit["longitude"]}


ZONES = {"usa": "united states", "us": "united states", "america": "united states", "uk": "london", "england": "london", "scotland": "edinburgh", "nyc": "new york", "la": "los angeles", "california": "los angeles",
         "texas": "dallas", "florida": "miami", "washington": "washington dc", "washington dc": "washington dc", "uae": "dubai", "hawaii": "honolulu", "holland": "netherlands", "korea": "seoul"}


def time_in(name):
    """The time somewhere else. Open-Meteo knows which time zone a place is in, and only gets its name."""
    shown = " ".join(w if w in ("of", "the", "and") else w.upper() if w in ("usa", "us", "uk", "la", "nyc", "uae", "dc") else w.capitalize() for w in same(name).split())
    ask = ZONES.get(same(name), name)
    got = json.loads(get("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({"name": ask, "count": 10, "language": "en"}))).get("results") or []
    known = [r for r in got if str(r.get("feature_code") or "").startswith(("PCL", "PPLC")) and same(r["name"]) == same(ask)] or [r for r in got if (r.get("population") or 0) >= 50_000]
    if not known:
        return f"I'm not sure where {shown} is. Give me a bigger city near it."
    hit = known[0]
    if not hit.get("timezone"):    # a country as wide as Russia
        return f"{shown} has more than one time zone. Ask me about a city there."
    try:
        there = datetime.now(zoneinfo.ZoneInfo(hit["timezone"]))
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):    # Windows has no list of time zones of its own
        more = json.loads(get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({"latitude": hit["latitude"], "longitude": hit["longitude"], "timezone": hit["timezone"], "current": "is_day"})))
        there = datetime.now(timezone(timedelta(seconds=more["utc_offset_seconds"])))
    here = datetime.now().astimezone()
    off = round((there.utcoffset() - here.utcoffset()).total_seconds() / 60)
    long = " and ".join(w for w in (f"{abs(off) // 60} hour{'s' * (abs(off) >= 120)}" if abs(off) >= 60 else "", f"{abs(off) % 60} minutes" if off % 60 else "") if w)
    day = "" if there.date() == here.date() else f" {there:%A}"
    return f"It's {there:%H:%M}{day} in {shown}, " + ("the same time as here." if not off else f"{long} {'ahead of' if off > 0 else 'behind'} you.")


def set_city(name):
    hit = place(name)
    if not hit:
        return f"I couldn't find a city called {name}."
    with LOCK:
        DATA["city"] = hit
        save()
    return f"Okay, your city is {hit['name']}" + (f" in {hit['country']}." if hit["country"] else ".")


SKY = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow", 80: "light showers", 81: "showers", 82: "heavy showers",
       85: "snow showers", 86: "heavy snow showers", 95: "a thunderstorm", 96: "a thunderstorm with hail", 99: "a thunderstorm with hail"}


def weather(city="", day=0):
    """One or two sentences about the weather, from Open-Meteo. It needs no key, and only gets the city."""
    where = place(city) if city else DATA["city"]
    if not where:
        return f"I couldn't find a city called {city}." if city else "Which city are you in? Say it like: my city is London."
    got = json.loads(get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": where["lat"], "longitude": where["lon"], "current": "temperature_2m,apparent_temperature,weather_code", "timezone": "auto", "forecast_days": 8,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})))
    d, name = got["daily"], where["name"]
    day = max(0, min(day, len(d["time"]) - 1))
    high, low, rain, sky = (d[k][day] for k in ("temperature_2m_max", "temperature_2m_min", "precipitation_probability_max", "weather_code"))
    chance = "" if rain is None else " No rain expected." if rain < 15 else f" {rain:.0f}% chance of rain" + (", so take an umbrella." if rain >= 50 else ".")
    if day == 0:
        now = got["current"]
        feels = f", feels like {now['apparent_temperature']:.0f}" if abs(now["apparent_temperature"] - now["temperature_2m"]) >= 2 else ""
        return f"It's {now['temperature_2m']:.0f} degrees and {SKY.get(now['weather_code'], 'hard to tell')} in {name}{feels}. Today goes from {low:.0f} to {high:.0f}.{chance}"
    label = "Tomorrow" if day == 1 else date.fromisoformat(d["time"][day]).strftime("%A")
    return f"{label} in {name}: {SKY.get(sky, 'mixed')}, from {low:.0f} to {high:.0f} degrees.{chance}"


def headlines(topic="", most=4):
    """[(title, source)] from Google News."""
    query = urllib.parse.urlencode({**({"q": topic} if topic else {}), "hl": "en-US", "gl": "US", "ceid": "US:en"})
    raw = get("https://news.google.com/rss" + ("/search" if topic else "") + "?" + query)
    if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw:    # a feed has none, and they can blow up while they are read
        raise ValueError("this isn't a news feed")
    out = []
    for item in ElementTree.fromstring(raw).iter("item"):
        title, source = (item.findtext("title") or "").strip(), (item.findtext("source") or "").strip()
        if title:
            out.append((title.removesuffix(" - " + source), source))
        if len(out) >= most:
            break
    return out


def news(topic=""):
    rows = headlines(topic)
    return (f"News about {topic}: " if topic else "Here's the news: ") + " ".join(f"{n}. {t}" + (f", from {s}." if s else ".") for n, (t, s) in enumerate(rows, 1)) if rows else f"I found no news about {topic}."


# ---------------------------------------------------------------- mail and the calendar

def secret(name):
    try:
        return brains.windows_lock(base64.b64decode(DATA["secrets"][name]), False).decode()
    except (KeyError, OSError, ValueError):
        return ""


def set_secret(name, value):
    with LOCK:
        if value:
            DATA["secrets"][name] = base64.b64encode(brains.windows_lock(value.strip().encode(), True)).decode()
        else:
            DATA["secrets"].pop(name, None)
        save()


NO_MAIL = "Gmail isn't connected yet. Open the Abilities page and click Connect Gmail."
NO_CALENDAR = "Your calendar isn't connected yet. Open the Abilities page and click Connect calendar."


class Mail:
    """Gmail over IMAP. It reads without marking anything as read, and can only save drafts: there is no way to send in here."""

    def __enter__(self):
        self.box = imaplib.IMAP4_SSL("imap.gmail.com", timeout=20)
        self.box.login(DATA["mail"], secret("mail").replace(" ", ""))
        return self

    def __exit__(self, *_):
        try:
            self.box.shutdown()    # hangs up without waiting for a goodbye
        except (OSError, imaplib.IMAP4.error):
            pass

    @staticmethod
    def words(value):
        try:
            return " ".join(str(email.header.make_header(email.header.decode_header(value or ""))).split())
        except (LookupError, UnicodeError, email.errors.HeaderParseError):
            return " ".join(str(value or "").split())

    def search(self, unread=True, person=""):
        self.box.select("INBOX", readonly=True)
        if person:
            self.box.literal = person.replace("\\", " ").replace('"', " ").encode()
            _, got = self.box.uid("SEARCH", "CHARSET", "UTF-8", "FROM")
        else:
            _, got = self.box.uid("SEARCH", None, "UNSEEN" if unread else "ALL")
        return (got[0] or b"").split()[::-1]

    def unread(self):
        """How many unread mails are in the inbox. One small question, no mail is opened."""
        _, got = self.box.status("INBOX", "(UNSEEN)")
        return int(re.search(rb"UNSEEN (\d+)", got[0])[1])

    def head(self, uid):
        _, got = self.box.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
        raw = next((p[1] for p in got if isinstance(p, tuple)), b"")
        m = email.message_from_bytes(raw)
        name, address = email.utils.parseaddr(self.words(m["From"]))
        return name or address, self.words(m["Subject"]) or "no subject"

    def heads(self, uids):
        """The same for several mails with one question to Gmail, in this order. One by one took seconds."""
        if not uids:
            return []
        _, got = self.box.uid("FETCH", b",".join(uids), "(UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
        rows = {}
        for i, p in enumerate(got or []):
            uid = isinstance(p, tuple) and (re.search(rb"UID (\d+)", p[0]) or i + 1 < len(got) and isinstance(got[i + 1], bytes) and re.search(rb"UID (\d+)", got[i + 1]))
            if uid:
                m = email.message_from_bytes(p[1])
                name, address = email.utils.parseaddr(self.words(m["From"]))
                rows[uid[1]] = name or address, self.words(m["Subject"]) or "no subject"
        return [rows[u] if u in rows else self.head(u) for u in uids]

    def text(self, uid):
        _, got = self.box.uid("FETCH", uid, "(BODY.PEEK[]<0.200000>)")
        m = email.message_from_bytes(next((p[1] for p in got if isinstance(p, tuple)), b""))
        parts = {}
        for p in m.walk():
            if p.get_content_type() in ("text/plain", "text/html") and p.get_content_type() not in parts and not p.get_filename():
                try:
                    parts[p.get_content_type()] = (p.get_payload(decode=True) or b"").decode(p.get_content_charset() or "utf-8", "replace")
                except LookupError:
                    pass
        body = parts.get("text/plain") or html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(style|script|head).*?</\1>", " ", parts.get("text/html", ""))))
        return " ".join(body.split())[:4000]

    def draft(self, to, body):
        """Gmail names the drafts folder in the account's language, so it's found by its mark."""
        _, folders = self.box.list()
        hit = next((re.search(rb'"((?:[^"\\]|\\.)*)"\s*$', f) for f in folders or [] if isinstance(f, bytes) and b"\\Drafts" in f), None)
        if not hit:
            raise OSError("Gmail showed me no drafts folder")
        m = email.message.EmailMessage()
        m["From"] = DATA["mail"]
        if re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+\.\w+", to):
            m["To"] = to
        m["Subject"] = " ".join(body.split()[:8])
        m.set_content(body)
        ok, said_ = self.box.append(f'"{hit[1].decode()}"', "\\Draft", None, m.as_bytes())
        if ok != "OK":
            raise OSError("Gmail didn't take the draft")
        return bool(m["To"])


def mail_works(address, password):
    """"" if this address and app password open the mailbox, otherwise what's wrong."""
    try:
        box = imaplib.IMAP4_SSL("imap.gmail.com", timeout=20)
        try:
            box.login(address, password.replace(" ", ""))
            box.logout()
        except imaplib.IMAP4.error:
            return "Google didn't accept it. It has to be an app password with 16 letters, not your normal password"
    except OSError:
        return "I couldn't reach Gmail"
    return ""


def mail(person="", most=5):
    """Who wrote and about what. Returns (what he writes, what he says out loud): his voice is made online, so names and subjects are only written."""
    if not DATA["mail"] or not secret("mail"):
        return NO_MAIL, NO_MAIL
    with Mail() as m:
        found = m.search(person=person)
        rows = m.heads(found[:3 if person else most])
    if not rows:
        none = f"I found no mail from {person}." if person else "No unread mail."
        return none, none
    line = "; ".join(f"{who}: {subject}" for who, subject in rows)
    if person:
        return f"The newest from {person}: {line}.", f"I found {len(found)}. The newest are in the chat."
    n = f"You have {len(found)} unread mail{'s' if len(found) != 1 else ''}."
    return f"{n} {'The newest are from' if len(found) > most else 'From'} {line}.", n + " They're in the chat."


def newest_mail(person=""):
    """(who, subject, text) of the newest mail, or a sentence that says why not."""
    if not DATA["mail"] or not secret("mail"):
        return NO_MAIL
    with Mail() as m:
        found = m.search(unread=False, person=person)
        return (*m.head(found[0]), m.text(found[0])) if found else "I found no mail" + (f" from {person}." if person else ".")


def draft(to, body):
    if not DATA["mail"] or not secret("mail"):
        return NO_MAIL
    body = body[:1].upper() + body[1:]
    with Mail() as m:
        whole = m.draft(to, body)
    return f"The draft to {to} is in Gmail. I didn't send it." if whole else f"The draft is in Gmail, but you have to fill in {to}'s address. I didn't send it."


CALENDAR = {"at": 0.0, "raw": None}


def calendar_address(url):
    """Google's secret address of a calendar, or "" if it's something else."""
    url = url.strip()
    return url if re.fullmatch(r"https://calendar\.google\.com/calendar/ical/[^\s]+/basic\.ics", url) else ""


def events(start, days):
    """[(datetime or date, title)] of the calendar, also the ones that repeat."""
    import icalendar
    import recurring_ical_events
    if time.time() - CALENDAR["at"] > 300 or CALENDAR["raw"] is None:
        CALENDAR.update(raw=icalendar.Calendar.from_ical(get(secret("calendar"), 25)), at=time.time())
    out = []
    for e in recurring_ical_events.of(CALENDAR["raw"], skip_bad_series=True).between(start, start + timedelta(days=days)):
        if str(e.get("STATUS", "")).upper() == "CANCELLED":
            continue
        at = e["DTSTART"].dt
        if isinstance(at, datetime) and at.tzinfo:
            at = at.astimezone().replace(tzinfo=None)
        out.append((at, " ".join(str(e.get("SUMMARY") or "no title").split())[:100]))
    return sorted(out, key=lambda e: (e[0] if isinstance(e[0], datetime) else datetime(e[0].year, e[0].month, e[0].day), e[1]))


def calendar(day=0, days=1):
    """Like mail: (what he writes, what he says out loud)."""
    if not secret("calendar"):
        return NO_CALENDAR, NO_CALENDAR
    start = date.today() + timedelta(days=day)
    rows = events(start, days)
    label = "this week" if days > 1 else "today" if day == 0 else "tomorrow" if day == 1 else f"on {start:%A}"
    if not rows:
        return (f"Nothing on your calendar {label}.",) * 2
    clock = lambda at: when.say(at) if days > 1 and isinstance(at, datetime) else when.say(at).split(" at ")[1] if isinstance(at, datetime) else "all day" if days == 1 else f"{at:%A}, all day"
    return (f"On your calendar {label}: " + "; ".join(f"{title}, {clock(at)}" for at, title in rows[:8]) + ("." if len(rows) < 9 else f", and {len(rows) - 8} more."),
            f"You have {len(rows)} thing{'s' if len(rows) != 1 else ''} on your calendar {label}. It's in the chat.")


def next_event():
    if not secret("calendar"):
        return NO_CALENDAR, NO_CALENDAR
    now = datetime.now()
    row = next(((at, t) for at, t in events(now.date(), 31) if isinstance(at, datetime) and at > now), None)
    return (f"Next is {row[1]}, {when.say(row[0])}.", f"Your next one is {when.say(row[0])}.") if row else ("Nothing in the next month.",) * 2


def event_page(at, title):
    """Google Calendar's own page for a new event, filled in. The user clicks Save there himself."""
    return "https://calendar.google.com/calendar/render?" + urllib.parse.urlencode({"action": "TEMPLATE", "text": title[:150], "dates": f"{at:%Y%m%dT%H%M%S}/{at + timedelta(hours=1):%Y%m%dT%H%M%S}"})


# ---------------------------------------------------------------- the brief

def brief(todo=()):
    """Everything for the day, as (what he writes, what he says out loud). A part that doesn't work says so in a few words."""
    now = datetime.now()
    hello = "Good morning" if 4 <= now.hour < 12 else "Good afternoon" if 12 <= now.hour < 18 else "Good evening"
    out, jobs = {}, {"weather": weather}
    if secret("calendar"):
        jobs["calendar"] = calendar
    if DATA["mail"] and secret("mail"):
        jobs["mail"] = lambda: mail(most=3)
    jobs["news"] = lambda: "In the news: " + "; ".join(t for t, _ in headlines(most=3)) + "."

    def run(name, fn):
        try:
            got = fn()
        except Exception as e:
            got = f"I couldn't get the {name} ({type(e).__name__})."
        out[name] = got if isinstance(got, tuple) else (got, got)
    threads = [threading.Thread(target=run, args=job, daemon=True) for job in jobs.items()]    # all at once, so the slowest one sets the time
    for th in threads:
        th.start()
    end = time.time() + 30
    for th in threads:
        th.join(max(0, end - time.time()))
    hello = yours.fill(f"{hello}, $OWNER. It's {now:%A}, {now.day} {now:%B}.")
    today = [r for r in DATA["reminders"] if datetime.fromtimestamp(r["at"]).date() == now.date()]
    mine = "Reminders today: " + "; ".join(f"{fix(r['text'])} at {when.say(datetime.fromtimestamp(r['at'])).split(' at ')[1]}" for r in today[:4]) + "." if today else ""
    todo = [t for t in todo if t]
    listed = f"On your to-do list: {', '.join(todo[:4])}" + (f", and {len(todo) - 4} more." if len(todo) > 4 else ".") if todo else ""
    with LOCK:
        DATA["briefed"] = f"{now:%Y-%m-%d}"
        save()
    none = ("", "")
    return tuple(" ".join(p for p in (hello, out.get("weather", none)[i], out.get("calendar", none)[i], mine, listed, out.get("mail", none)[i], out.get("news", none)[i]) if p) for i in (0, 1))
