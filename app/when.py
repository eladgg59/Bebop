"""Finds the time in a sentence, such as "tomorrow at half past 7" or "every weekday at 8 am". Used for reminders and the calendar."""
import re
from datetime import datetime, timedelta

SMALL = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
SMALL.update({"thirty": 30, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "a": 1, "an": 1})
NUM = r"(?:\d+(?:\.\d+)?|" + "|".join(sorted((w for w in SMALL if len(w) > 2), key=len, reverse=True)) + ")"
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DAY = "(?:" + "|".join(DAYS) + ")"
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
PART = {"morning": 9, "afternoon": 15, "evening": 19, "night": 21, "tonight": 20}    # used when he names no time

IN = re.compile(rf"\b(?:in|after) (?:about )?(?:(half an) hour|({NUM}|an?) (and a half )?(second|sec|minute|min|hour|hr|day|week)s?( and a half)?(?: and ({NUM}|a half) ?(minute|min|second|sec)?s?)?)(?: from now)?\b", re.I)
EVERY = re.compile(rf"\b(?:every ?|each )(day|morning|afternoon|evening|night|weekday|{DAY})s?\b|\b(daily)\b", re.I)
DATE = re.compile(rf"\b(?:on )?(?:the )?(?:(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({'|'.join(MONTHS)})|({'|'.join(MONTHS)}) (?:the )?(\d{{1,2}})(?:st|nd|rd|th)?)\b", re.I)
REL = re.compile(rf"\b(?:for )?(?:(the day after tomorrow)|(today|tonight|tomorrow)(?: (morning|afternoon|evening|night))?|(?:on )?(?:this |next )?({DAY})(?: (morning|afternoon|evening|night))?)\b", re.I)
PARTS = re.compile(r"\b(?:in the (morning|afternoon|evening)|at (night)|this (morning|afternoon|evening))\b", re.I)
CLOCK = re.compile(rf"\b(?:(?:at|for|by) )?(?:(half past|quarter past|quarter to|a quarter past|a quarter to) ({NUM})|(noon|midnight)|(\d{{1,2}})[:.](\d\d)(?: ?(am|pm))?|({NUM})(?: (\d\d))? ?(am|pm)|({NUM}) o'?clock(?: ?(am|pm))?)(?![\w:])", re.I)
BARE = re.compile(rf"\b(?:at|for|by) (?:about |around )?({NUM})(?: (\d\d|fifteen|thirty|forty five))?(?![\w:]| (?:minute|min|second|sec|hour|day|week|people|percent|dollar|shekel|street)s?\b)", re.I)


def num(s):
    s = " ".join(str(s).lower().split())
    return SMALL[s] if s in SMALL else float(s) if "." in s else int(s)


def tidy(text):
    text = re.sub(r"\b([ap])\.? ?m\b\.?", lambda m: m[1].lower() + "m", " ".join(text.replace("’", "'").split()), flags=re.I)
    return re.sub(r"(\d)(?=[ap]m\b)", r"\1 ", text)


def find(text, now=None):
    """(when, repeat, the words without the time), or None. repeat is "", "day", "weekday" or a day of the week.
    "At 7" without am or pm is the next 7 o'clock that comes."""
    now = now or datetime.now()
    left = tidy(text)
    m = IN.search(left)
    if m:
        if m[1]:
            secs = 1800
        else:
            one = UNIT[m[4][0].lower()]
            secs = (num(m[2]) + (.5 if m[3] or m[5] else 0)) * one
            if m[6]:
                secs += one / 2 if m[6].lower() == "a half" else num(m[6]) * (UNIT[m[7][0].lower()] if m[7] else 60)
        try:
            return (now + timedelta(seconds=secs), "", clean(left[:m.start()] + " " + left[m.end():])) if 0 < secs <= 366 * 86400 else None
        except OverflowError:
            return None
    repeat, day, part, hour, minute, half, known = "", None, "", None, 0, "", False
    m = EVERY.search(left)
    if m:
        word = (m[1] or "day").lower()
        repeat = word if word in DAYS or word == "weekday" else "day"
        part = word if word in PART else ""
        left = left[:m.start()] + " " + left[m.end():]
    m = DATE.search(left)
    if m:
        n, name = (m[1], m[2]) if m[1] else (m[4], m[3])
        try:
            day = now.replace(month=MONTHS.index(name.lower()) + 1, day=int(n)).date()
            if day < now.date():
                day = day.replace(year=day.year + 1)
        except ValueError:
            return None
        left = left[:m.start()] + " " + left[m.end():]
    m = REL.search(left) if not day and not repeat else None
    if m:
        if m[1]:
            day = now.date() + timedelta(days=2)
        elif m[2]:
            day = now.date() + timedelta(days=m[2].lower() == "tomorrow")
            part = part or (m[3] or ("tonight" if m[2].lower() == "tonight" else "")).lower()
        else:
            day = now.date() + timedelta(days=(DAYS.index(m[4].lower()) - now.weekday()) % 7 or 7)
            part = part or (m[5] or "").lower()
        left = left[:m.start()] + " " + left[m.end():]
    m = PARTS.search(left)
    if m:
        part = part or (m[1] or m[2] or m[3]).lower()
        day = day or (now.date() if m[3] else None)
        left = left[:m.start()] + " " + left[m.end():]
    m = CLOCK.search(left) or BARE.search(left)
    if m:
        try:
            if m.re is BARE:
                hour, minute = num(m[1]), num(m[2]) if m[2] else 0
            elif m[1]:
                hour, minute = num(m[2]), 30 if "half" in m[1].lower() else 15
                if m[1].lower().endswith("to"):
                    hour, minute = (hour - 1) % 12 or 12, 45
            elif m[3]:
                hour, known = 12 if m[3].lower() == "noon" else 0, True
            elif m[4]:
                hour, minute, half = int(m[4]), int(m[5]), (m[6] or "").lower()
            elif m[7]:
                hour, minute, half = num(m[7]), int(m[8] or 0), m[9].lower()
            else:
                hour, half = num(m[10]), (m[11] or "").lower()
        except (KeyError, ValueError):
            return None
        if hour != int(hour) or hour > 23 or minute > 59 or (half and not 1 <= hour <= 12):
            return None
        hour = int(hour)
        left = left[:m.start()] + " " + left[m.end():]
    if hour is None and not (repeat or day or part):
        return None
    if hour is None:
        hour = PART.get(part, 9)
        known = True
    if half:
        hour, known = hour % 12 + (12 if half == "pm" else 0), True
    elif not known and part and 1 <= hour <= 12:
        late = part in ("afternoon", "evening") or part in ("night", "tonight") and 5 <= hour < 12
        if part in ("night", "tonight") and hour in (12, 1, 2, 3, 4):    # "tonight at 1" is after midnight
            hour, day = hour % 12, (day or now.date()) + timedelta(days=1)
        else:
            hour = hour % 12 + (12 if late else 0)
        known = True
    known = known or hour == 0 or hour > 12
    at = lambda d, h: datetime(d.year, d.month, d.day, h, minute)
    if known:
        hours = [hour]
    elif day == now.date() or (day is None and not repeat):    # the next one that comes
        hours = [hour % 12, hour % 12 + 12]
    else:    # another day: 1 to 6 is in the afternoon, 7 to 11 in the morning
        hours = [hour % 12 + (12 if hour < 7 or hour == 12 else 0)]
    for add in range(0, 9):
        d = (day or now.date()) + timedelta(days=add)
        if (repeat == "weekday" and d.weekday() > 4) or (repeat in DAYS and d.weekday() != DAYS.index(repeat)):
            continue
        for h in hours:
            if at(d, h) > now:
                return at(d, h), repeat, clean(left)
        if day:
            return None    # that moment has passed
    return None


def again(at, repeat, now=None):
    """The next moment of a reminder that repeats."""
    now = now or datetime.now()
    while at <= now or (repeat == "weekday" and at.weekday() > 4) or (repeat in DAYS and at.weekday() != DAYS.index(repeat)):
        at += timedelta(days=1)
    return at


def clean(s):
    return " ".join(s.split()).strip(" ,.!?")


def say(at, now=None):
    """"The moment in words, such as "tomorrow at 9 AM"."""
    now = now or datetime.now()
    clock = f"{at.hour % 12 or 12}" + (f":{at.minute:02}" if at.minute else "") + (" AM" if at.hour < 12 else " PM")
    days = (at.date() - now.date()).days
    day = "today" if days == 0 else "tomorrow" if days == 1 else at.strftime("%A") if 0 < days < 7 else f"{at.day} {at.strftime('%B')}"
    return f"{day} at {clock}"
