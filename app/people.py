"""What Discord Bebop remembers: people with their Discord accounts, facts about them, and notes from calls.
The Discord bots own these files, next to this folder. This program only ever reads them.

Friends can tell the Discord bots things that end up here. So these notes are only given to the model together with
a plain question, when it has no tools: nothing a friend said can make it do something on the PC (see Task.run)."""
import yours
import difflib
import json
import re
import time
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
OWNER = yours.fill("$OWNER")
FACTS, CALLS = 12, 3    # as many as the Discord bots use themselves
_seen = {}

ASKS = re.compile(r"\b(?:remember|do you know|know about|tell me about|who(?:'s| is| are| was)|what happened|what did (?:we|i|he|she|they|\w+) (?:do|say|talk|want)"
                  r"|last (?:night|call|time)|(?:in|on|during) (?:the|our|that) (?:last )?call|recent calls?)\b")
QUESTION = re.compile(r"^(?:and |but )?(?:who|what|when|where|why|how|which|do|does|did|is|are|was|were|has|have)\b")
ON_PC = re.compile(r"\b(?:screen|open|opened|window|windows|tab|timer|volume|close|click|dming|pc)\b")
CALL_WORDS = re.compile(r"\b(?:calls?|last night|yesterday|last time|what happened|talk(?:ed)? about|did we)\b")
OWN = re.compile(r"\b(?:like|likes|love|loves|hate|enjoy|prefer|favou?rite|birthday|age|old|name|hobby|hobbies|live|from)\b")    # what notes about the user can answer
NOW = re.compile(r"\b(?:recent|recently|latest|lately|last|now|current|currently|today|yesterday|newest)\b")    # and what they can't
OTHERS = re.compile(r"\b(?:he|him|his|she|her|hers|they|them|their)\b")


def read(name):
    """A memory file, or {} if it isn't there. While a bot is saving it, the last good copy counts."""
    file = HOME / name
    try:
        at = file.stat().st_mtime
        if _seen.get(name, (None,))[0] != at:
            data = json.loads(file.read_text(encoding="utf-8"))
            _seen[name] = (at, data if isinstance(data, dict) else {})
    except FileNotFoundError:
        _seen.pop(name, None)
    except (OSError, ValueError):
        pass
    return _seen.get(name, (None, {}))[1]


def squash(s):
    return re.sub(r"[\W_]+", "", str(s).casefold())


def line(s, most=160):
    return " ".join(str(s).split())[:most]


def everyone():
    """[{account, real, facts}] of everyone the bots know, without the bots themselves."""
    bots, out = set(read("bot_accounts.json")), []
    for uid, p in read("profiles.json").items():
        if isinstance(p, dict) and uid not in bots and str(p.get("name") or "").strip():
            facts = [line(f.get("t")) for f in p.get("facts") or [] if isinstance(f, dict) and f.get("t")]
            out.append({"account": line(p["name"], 60), "real": line(p.get("real") or "", 60), "facts": facts})
    return out


def names(p):
    """Every way to say this person's name."""
    return {n for n in (p["account"], p["real"], p["real"].split()[0] if p["real"] else "") if len(squash(n)) >= 2}


def match(who):
    """The people that this name fits, best kind of match only. Two or more means: ask the user."""
    want, all_people = squash(who), everyone()
    if len(want) < 2:
        return []
    same = [p for p in all_people if want in map(squash, names(p))]
    if same:
        return same
    close = [p for p in all_people if any(difflib.SequenceMatcher(None, want, squash(n)).ratio() >= .8 for n in names(p))]
    return close or [p for p in all_people if len(want) >= 4 and any(squash(n).startswith(want) for n in names(p))]


def shown(p):
    return f"{p['real']} ({p['account']})" if p["real"] and squash(p["real"]) != squash(p["account"]) else p["real"] or p["account"]


def mentioned(text):
    low = text.casefold()
    return [p for p in everyone() if any(len(n) >= 3 and re.search(r"(?<!\w)" + re.escape(n.casefold()) + r"(?:'s|s)?(?!\w)", low) for n in names(p))]


def friend(topic):
    """The people this is about, if it's exactly their name: "dana", "dana and tom", "dana's exam". "Dana International" isn't."""
    out = []
    for name in re.split(r"\s+and\s+|\s*&\s*", re.split(r"['’]s\b", topic)[0]):
        fits = [p for p in everyone() if len(squash(name)) >= 2 and squash(name) in map(squash, names(p))]
        if not fits:
            return []
        out += [p for p in fits if p not in out]
    return out


def about(who, topic=""):
    """What the notes have about these people, and what they say about a topic in the same words. "" if there is nothing."""
    lines = [f"- {shown(p)}: " + "; ".join(p["facts"][-FACTS:]) for p in who[:5] if p["facts"]]
    says = lambda text, name: len(squash(name)) >= 3 and re.search(r"(?<!\w)" + re.escape(name.casefold()) + r"(?!\w)", text.casefold())
    wanted = [topic] if topic else [n for p in who for n in names(p)]
    lines += [f"- {shown(p)}: {f}" for p in everyone() if p not in who for f in p["facts"] if topic and says(f, topic)][:5]
    return "\n".join(lines + ["- " + c for c in calls() if any(says(c, n) for n in wanted)])


def calls():
    out = []
    for c in read("call_memory.json").get("calls") or []:
        if isinstance(c, dict) and str(c.get("summary") or "").strip():
            day = time.strftime("%a %d %b %H:%M", time.localtime(c.get("start") or 0))
            who = ", ".join(line(p, 40) for p in (c.get("people") or [])[:8])
            out.append(f"Call on {day}" + (f" with {who}" if who else "") + ": " + line(c["summary"], 700))
    return out[-CALLS:]


def notes(history):
    """The notes for the user's newest message if it asks about people or calls, otherwise ""."""
    said = [str(m["content"]) for m in history if m["role"] == "user" and isinstance(m["content"], str)]
    if not said:
        return ""
    t = " ".join(said[-1].casefold().replace("’", "'").split())
    t = re.sub(r"^(?:(?:hey|ok|okay|so|bebop)\b[, ]*)+", "", t)
    asks = bool(ASKS.search(t))
    if ON_PC.search(t) or not (asks or QUESTION.search(t)):
        return ""
    who = mentioned(t)
    if not who and OTHERS.search(t) and len(said) > 1:
        who = mentioned(said[-2])
    if re.search(r"\b(?:me|my|i|we)\b", t) and (asks or OWN.search(t)) and not NOW.search(t):    # a game he likes is not the game he played last
        who += [p for p in everyone() if squash(p["real"]) == squash(OWNER) and p not in who]
    call = calls() if CALL_WORDS.search(t) else []
    if not asks and not any(p["facts"] for p in who) and not call:
        return ""
    lines = [f"- {shown(p)}: " + ("; ".join(p["facts"][-FACTS:]) or "nothing saved except the name") for p in who[:5]]
    if re.search(r"\bwho\b|\beveryone\b|\bpeople\b|\bfriends\b", t) and not who:
        lines += ["- People you know: " + ", ".join(shown(p) for p in everyone()[:40])]
    lines += ["- " + c for c in call]
    return "\n".join(lines) or ("- nothing saved about this" if re.search(r"\b(?:remember|know about|tell me about|calls?|talk\w*|last (?:night|time))\b", t) else "")


def summary():
    """For check.txt: only how much there is, no names."""
    everybody = everyone()
    if not everybody and not calls():
        return "Discord Bebop's memory: " + ("empty" if (HOME / "profiles.json").is_file() else "not found")
    return f"Discord Bebop's memory: {len(everybody)} people, {sum(bool(p['real']) for p in everybody)} with a real name, " \
           f"{sum(len(p['facts']) for p in everybody)} facts, {len(read('call_memory.json').get('calls') or [])} calls"
