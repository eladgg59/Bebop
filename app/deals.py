"""Which games are on sale on Steam: "go to Steam and find which Assassin's Creed games are on sale". The user asked that on 27 December 2026, and
clicking his way there took Bebop 90 seconds and led nowhere. Steam's own search page can be asked directly, so this takes about a second.
Only the name of the game goes out, to Steam's store. Nothing is ever bought here.
"""
import html
import json
import re
import urllib.parse
import urllib.request

import actions
import videos

PAGE = "https://store.steampowered.com/search/"
OFF = r"(?:(?:currently |now |still |all )?(?:on|in|for|have|has|with|at|got) (?:a |an |any |the )?(?:big |good |steam )?(?:sales?|discounts?|offer)|(?:currently |now )?discounted|cheaper|reduced)"
GAMES = r"(?:video ?)?(?:games?|titles?)"
ABOUT = re.compile(r"\bsales?\b|\bdiscount(?:s|ed)?\b|\b(?:on|special) offer\b")
NOT = re.compile(r"\b(?:when|why|how (?:do|does|long|can|to)|buy|purchase|order|sell|remind|tell (?!me\b)\w+|message|wish ?list|next sale|start|starts|end|ends|epic|friend)\b")
GO = re.compile(r"^(?:(?:go|switch|head|get|over|jump) (?:in|on)?(?:to)?|open(?: up)?|launch|in|on|use|check(?: out)?|look (?:in|on|at|through)|search(?: (?:in|on|through))?|browse) (?:the |my )?steam(?:'s)?(?: (?:store|app|shop|program))?(?:,? (?:and|then|and then|to|for))?,? ")
END = re.compile(r",? (?:right now|at the moment|today|currently|now|this week|please|for me|there|and tell me(?: (?:what|which).*)?)$")
WHERE = re.compile(r" (?:on|in|from|at|inside) (?:the )?steam(?:'s)?(?: (?:store|app|shop))?\b")
ASK = r"(?:(?:find|look|search|check|see|show|tell|give|list|get|let)(?: me)?(?: (?:up|out|for|see|know|what|if))* |do you know |can you see |i want to (?:know|see) |i wonder )*(?:if |whether )?"
WAYS = [re.compile(p) for p in (
    rf"{ASK}(?:are|is) there (?:any |some )?(?:(?:good |new )?{GAMES}|(?P<a>.+?)(?: {GAMES})?)(?: that(?: are|'re| is))? {OFF}",
    rf"{ASK}(?:are|is)(?: any(?: of)?)? (?:the |any )?(?:(?P<a>.+?)(?: {GAMES})?) {OFF}",
    rf"{ASK}(?:which|what|any|all|some)?(?: of)?(?: the| my)?(?: {GAMES})? ?(?P<a>.+?)?(?: {GAMES})?(?: (?:that|which))?(?: are| is|'s|'re)?(?: there)? {OFF}",
    rf"{ASK}(?P<a>.+?)(?: {GAMES})? (?:sales|discounts)",
    rf"{ASK}(?:the )?(?:current )?(?:steam )?(?:sales?|discounts?)(?: (?:on|for|of) (?:the |any |all )?(?:(?P<a>.+?)(?: {GAMES})?))?",
)]
NOTHING = re.compile(rf"(?:the |any |all |some |good |best |which |what |what's |whats |{GAMES}|is|are|that|new|stuff|things?|anything|something|everything|else|steam| )*")


def wants(line):
    """The name he wants to know the sales of, "" for all of Steam, or None if he asks for something else."""
    t = " ".join(actions.plain(line).replace("’", "'").split())
    t = re.sub(r"^(?:(?:and|but|then|also|so|oh)\b[, ]*)+", "", t)
    steam = re.search(r"\bsteam\b", t)
    if not ABOUT.search(t) or not (steam or re.search(rf"\b{GAMES}\b", t)) or NOT.search(t):
        return None
    t = WHERE.sub("", GO.sub("", t + " ").strip(" ,") + " ").strip(" ,")
    while END.search(t):
        t = END.sub("", t)
    for way in WAYS:
        m = way.fullmatch(t)
        if m:
            name = re.sub(r"^(?:the|any|all|some|of|which|what) |(?:'s)$", "", (m["a"] or "").strip())
            if NOTHING.fullmatch(name):
                return ""
            return None if len(name.split()) > 6 or re.search(r"\b(?:it|this|that|these|those|them|they|i|you|we|he|she|and|or|not|house|houses|car)\b", name) else name
    return None


def plain(s):
    """Only the letters that count: "Assassin’s Creed® III" and "assassins creed iii" are the same."""
    return " ".join(re.sub(r"[^\w ]", " ", re.sub(r"[’'`´®™©Ⓡ]", "", s.lower())).split())


def rows(page):
    """The games in Steam's answer: [{name, off, was, now}], in Steam's order."""
    out = []
    for part in page.split("search_result_row")[1:]:
        name, off = re.search(r'class="title">(.*?)</span>', part, re.S), re.search(r'data-discount="(\d+)"', part)
        was, now = (re.search(rf'class="{c}">\s*(.*?)\s*</div>', part, re.S) for c in ("discount_original_price", "discount_final_price"))
        if name and off and int(off[1]) > 0 and now:
            out.append({"name": " ".join(html.unescape(name[1]).split())[:90], "off": int(off[1]), "was": html.unescape(was[1]) if was else "", "now": html.unescape(now[1])})
    return out


def fetch(name):
    """What Steam shows for this name among the games on sale, or None if Steam can't be reached."""
    url = PAGE + "results/?" + urllib.parse.urlencode({"query": "", "start": 0, "count": 50, "term": name, "specials": 1, "category1": 998, "infinite": 1, "l": "english", "ndl": 1})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "en"}), timeout=8) as r:
            return rows(str(json.loads(r.read(3_000_000).decode("utf-8", "ignore")).get("results_html") or ""))
    except (OSError, ValueError, AttributeError):
        return None


def fitting(name, found):
    """Only the games that have the name in their title: Steam also lists others, such as UNO for Assassin's Creed."""
    want = plain(name).split()
    good = [g for g in found if set(want) <= set(plain(g["name"]).split())] or [g for g in found if videos.score(plain(name), plain(g["name"])) >= .85]
    seen = {}
    for g in good:
        seen.setdefault(plain(g["name"]), g)
    return list(seen.values())


def address(name):
    """The same list as a page in Steam."""
    return PAGE + "?" + urllib.parse.urlencode({**({"term": name} if name else {}), "specials": 1, "category1": 998})


def money(price):
    """"₪23.90" as he says it."""
    m = re.fullmatch(r"₪\s*([\d.,]+)", price)
    return f"{m[1]} shekels" if m else price


def nice(name):
    return " ".join(w if any(c.isupper() for c in w) else w.capitalize() if w not in ("of", "the", "and", "in", "to") or not i else w for i, w in enumerate(name.split()))


def answer(name, found):
    """(what he says, the whole list for the chat or "")."""
    title = nice(name)
    if found is None:
        return "I couldn't reach Steam's prices from here, but I opened the sales page in Steam.", ""
    good = fitting(name, found) if name else found
    if not good:
        return f"No {title} games are on sale on Steam right now.", ""
    tidy = lambda g: " ".join(re.sub(r"[®™©Ⓡ]", "", g["name"].replace("’", "'")).split())
    one = lambda g: f"{tidy(g)} is {g['off']}% off, now {money(g['now'])}"
    best = good[:3] if not name else sorted(good, key=lambda g: -g["off"])[:3]
    said = ", ".join(map(one, best[:-1])) + (" and " if len(best) > 1 else "") + one(best[-1]) + "."
    if name and len(good) == 1:
        return f"One is on sale on Steam: {said}", ""
    listed = "\n".join(f"{tidy(g)}: {g['off']}% off, {g['now']}" + (f" instead of {g['was']}" if g["was"] else "") for g in good[:20])
    if not name:
        return f"These are on top of Steam's sales now: {said}", listed
    return f"{len(good)}{' or more' if len(found) >= 50 and len(good) >= 45 else ''} {title} games are on sale on Steam. The biggest discounts: {said}", listed
