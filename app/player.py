"""What the user can ask of the video that is playing: "skip 10 seconds", "go to 2 minutes", "pause the video"."""
import re

ONES = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
TENS = dict(zip("twenty thirty forty fifty".split(), (20, 30, 40, 50)))
UNIT = {"h": 3600, "m": 60, "s": 1}
UNITS = r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b"
THE_VIDEO = re.compile(r"(?: (?:in|into|on|of|through|to|for|with))?(?: (?:the|this|my|that))?(?: (?:youtube video|video|clip|youtube))$")
BIT = r"(?:a )?(?:little|bit|little bit|tiny bit|few seconds|couple(?: of)? seconds)(?: bit)?(?: more)?"


def digits(t):
    """"twenty five seconds" -> "25 seconds"."""
    t = re.sub(rf"\b({'|'.join(TENS)})(?:[ -]({'|'.join(list(ONES)[1:10])}))?\b", lambda m: str(TENS[m[1]] + ONES.get(m[2], 0)), t)
    return re.sub(rf"\b({'|'.join(ONES)})\b", lambda m: str(ONES[m[1]]), t)


def seconds(t):
    """"1:30", "a minute and a half", "2 minutes and 30 seconds", "10" -> seconds, or None."""
    t = digits(" ".join(t.replace("-", " ").split()))
    m = re.fullmatch(r"(?:(\d+):)?(\d+):(\d\d)", t)
    if m:
        return int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3])
    t = re.sub(r"\bhalf (?:a |an )?(minute|hour)\b", lambda m: "30 seconds" if m[1] == "minute" else "30 minutes", t)
    t = re.sub(r"\b(?:a|an) (?=second|minute|min\b|hour)", "1 ", t)
    t = re.sub(r"\b(\d+) and a half (minutes?|hours?)", r"\1.5 \2", re.sub(r"\b(\d+) (minutes?|hours?) and a half", r"\1.5 \2", t))
    parts = re.findall(rf"(\d+(?:\.\d+)?) ?{UNITS}", t)
    rest = re.sub(r"\band\b|[ ,]", "", re.sub(rf"\d+(?:\.\d+)? ?{UNITS}", " ", t))
    total = sum(float(n) * UNIT[u[0]] for n, u in parts)
    if not rest:
        return total if parts else None
    return total + float(rest) if re.fullmatch(r"\d+(?:\.\d+)?", rest) else None    # "2 minutes 30", or only "10"


def clock(s):
    s = int(round(s))
    return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def spoken(s):
    m, s = divmod(int(round(abs(s))), 60)
    return " and ".join(p for p in (f"{m} minute{'s' * (m != 1)}" if m else "", f"{s} second{'s' * (s != 1)}" if s or not m else "") if p)


def parse(t):
    """What to do with the video, as the arguments of the video tool, or None. t is already in small letters."""
    t = t.replace("you tube", "youtube").replace("fast-forward", "fast forward")
    if re.fullmatch(r"(?:skip|click skip|press skip|close)(?: on)? (?:the |this |that |these )?(?:youtube )?(?:ad|ads|add|adds|advert|adverts|advertisement|commercial|commercials)|(?:click|press) (?:the )?skip(?: button)?", t):
        return {"action": "skip_ad"}
    m = re.fullmatch(r"(?:(?:play|watch|go to|skip to|open|click|start|put on)(?: on)? )?(?:the )?next (?:youtube )?video|skip (?:this|the|that) (?:youtube )?video", t)
    if m:
        return {"action": "next"}
    if re.fullmatch(r"(?:(?:play|watch|go to|go back to|skip to|open|click|start|put on)(?: on)? )?(?:the )?(?:previous|last) (?:youtube )?video", t):
        return {"action": "previous"}
    m = re.fullmatch(r"(?:(turn|switch|put|get) )?(?:(on|off) )?(?:(show|hide|enable|disable|add|remove|activate|give me|i want) )?(?:me )?(?:the |some )?(?:english |youtube )?"
                     r"(?:closed captions?|captions?|subtitles?|subs|cc)(?: (on|off))?", THE_VIDEO.sub("", t))
    if m:
        off = "off" in (m[2], m[4]) or m[3] in ("hide", "disable", "remove")
        return {"action": "captions_off" if off else "captions_on"}
    w = THE_VIDEO.sub("", t)
    video = w != t
    if re.fullmatch(r"(?:restart|replay|rewatch)", w) and video or \
            re.fullmatch(r"(?:start|play|watch|begin|restart)(?: (?:it|this|that|the video|this video))?(?: again| over)? from (?:the )?(?:very )?(?:beginning|start)|start (?:the|this) video over|play (?:the|this) video again|restart it", t):
        return {"action": "go_to", "seconds": 0}
    if video:
        if w in ("pause", "stop", "stop playing", "freeze"):
            return {"action": "pause"}
        if w in ("play", "resume", "unpause", "continue", "continue playing", "keep playing", "start", "start playing"):
            return {"action": "play"}
        if w in ("mute", "unmute"):
            return {"action": w}
    s = speed(t, w)
    if s:
        return s
    m = re.fullmatch(r"(?:skip|jump|go|seek|move|fast forward|rewind|start|play|take me|bring me|put)(?: (?:it|this|me|the video))?(?: (?:ahead|forward|back|over|straight|right))? (?:to|at|from) (?:the )?(.+?)(?: (?:mark|point))?", w)
    if m:
        where = m[1]
        if re.fullmatch(r"(?:very )?(?:beginning|start)", where):
            return {"action": "go_to", "seconds": 0}
        if re.fullmatch(r"middle|halfway|half way|half", where):
            return {"action": "go_to", "part": .5}
        if re.fullmatch(r"(?:very )?end", where) and (video or t.startswith(("skip", "jump", "fast"))):
            return {"action": "go_to", "part": 1}
        at = None if re.fullmatch(r"\d+(?:\.\d+)?", digits(where)) else seconds(where)    # "go to 5" can be anything
        return None if at is None else {"action": "go_to", "seconds": at}
    back = re.search(r"\b(?:back|backward|backwards|rewind)\b", w)
    ahead = re.search(r"\b(?:ahead|forward|forwards|skip|jump|fast forward)\b", w)
    m = re.fullmatch(r"(?:skip|jump|go|seek|move|rewind|fast forward|forward)(?: (?:it|this|the video))?(?: (?:ahead|forwards?|back|backwards?))?(?: by| about| for)?(?: (.+?))?(?: (?:ahead|forwards?|back|backwards?))?(?: more)?", w)
    if m and (back or ahead):
        how = m[1]
        if how is None:
            if w == "skip" or w in ("go back", "go forward", "jump", "jump back", "go ahead"):    # a page, the next song, or nothing
                return {"action": "skip_back" if back else "skip_ahead", "seconds": 10} if video and w not in ("skip", "go back", "go forward") else None
            by = 10
        else:
            by = 10 if re.fullmatch(BIT, how) else seconds(how)
        if by:
            return {"action": "skip_back" if back else "skip_ahead", "seconds": by}
    return None


def speed(t, w):
    names = {"double": 2, "half": .5, "normal": 1, "regular": 1, "default": 1, "full": 1, "maximum": 2, "max": 2, "top": 2}
    if re.fullmatch(r"(?:play |make |go )?(?:it |this |the video )?(?:a (?:bit|little) )?faster|speed (?:it |this |the video |this video )?up|speed up(?: the video| this video)?", t) or w in ("speed up", "make faster"):
        return {"action": "faster"}
    if re.fullmatch(r"(?:play |make |go )?(?:it |this |the video )?(?:a (?:bit|little) )?slower|slow (?:it |this |the video |this video )?down|slow down(?: the video| this video)?", t) or w == "slow down":
        return {"action": "slower"}
    m = re.fullmatch(r"(?:(?:play|set|make|change|put|watch|turn|go|switch|speed)\b ?)?(?:it |this |the video |the |this video )?(?:(?:video |playback )?speed ?)?(?:back )?(?:up )?(?:to |at |on |in |back to )?"
                     r"(?:the )?(\d+(?:\.\d+)?|[a-z]+(?: point [a-z0-9]+)?)(?: ?(x|times))?(?: (speed))?", re.sub(r"\btwice (?:the|as fast)(?: speed)?$", "2x speed", w))
    if not m or not (m[2] == "x" or "speed" in w or m[1] in names and "speed" in w):
        return None
    n = m[1]
    if n in names:
        n = names[n]
    else:
        n = re.sub(r" ?point ?", ".", digits(n))
        if not re.fullmatch(r"\d+(?:\.\d+)?", n):
            return None
        n = float(n)
    n = round(n * 4) / 4
    return {"action": "speed", "speed": n} if .25 <= n <= 2 else None
