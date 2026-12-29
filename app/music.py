"""Finds playlists and play buttons on the Apple Music website, going by where links lead, because the user's page may be in Hebrew."""
import re

import videos

PLAYLIST = re.compile(r"/library/playlist/")
ITEM = re.compile(r"/(?:album|playlist|station|song|music-video)/")
RECENT = re.compile(r"^(?:recently played|listen(?:ed)? again|(?:הושמעו|הושמע|נוגנו|נוגן|ניגנת|האזנת|הופעלו) לאחרונה|פריטים שהושמעו לאחרונה)\b", re.I)
PLAY = re.compile(r"^(?:play|preview|נגן|נגני|הפעל|הפעלה|השמע|השמעה|ניגון|לנגן|להשמיע|תצוגה מקדימה)$", re.I)


def clean(name):
    return re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", name).strip()


def playlists(things):
    """[(name, thing)] of the user's own playlists, each once."""
    out = {}
    for i, t in enumerate(things):
        if t["link"] and PLAYLIST.search(t["url"]):
            name = clean(t["name"]) or next((clean(o["name"]) for o in things[i + 1:i + 4] if not o["link"] and not o.get("button") and clean(o["name"])), "")    # a cover without a name has it written below
            if name:
                out.setdefault(t["url"].split("?")[0], (name, t))
    return list(out.values())


def address(text):
    """The address of a playlist in this text, or ""."""
    m = re.search(r"https?://music\.apple\.com/(?:[a-z]{2}/)?(?:library/)?playlist/[^\s\"'<>?#]+", text, re.I)
    return m[0] if m else ""


def main_play(things):
    """The big Play button of an opened page, whatever its title is: wider than high. The ones in the player and in front of songs are small and square."""
    wide = [b for b in things if b.get("button") and PLAY.search(clean(b["name"])) and b["box"][2] - b["box"][0] > 1.5 * (b["box"][3] - b["box"][1]) > 0]
    return max(wide, key=lambda b: b["box"][2] - b["box"][0], default=None)


def pick(want, lists):
    """The playlists whose name fits best."""
    scored = [(videos.score(want, n), n, t) for n, t in lists]
    top = max((s for s, _, _ in scored), default=0)
    return [(n, t) for s, n, t in scored if s >= max(videos.GOOD, top - .03)]


def last_played(things):
    """The first thing under "Recently played" on the home page, or None. Things come in the order of the page."""
    at = next((i for i, t in enumerate(things) if RECENT.search(clean(t["name"]))), None)
    if at is None:
        return None
    return next((t for t in things[at + 1:] if t["link"] and ITEM.search(t["url"]) and clean(t["name"])), None)


def play_button(things, title, came_from=None):
    """The play button that belongs to the opened playlist, album or song: the first one after its title. The one in the player at
    the top doesn't count, since that goes on with the old music."""
    def side(t):    # the same name in the list on the side
        return came_from is not None and any(o["link"] and o["url"] == came_from["url"] and o["box"][0] <= t["box"][0] and t["box"][2] <= o["box"][2] + 2
                                             and o["box"][1] - 2 <= t["box"][1] <= o["box"][3] for o in things)
    for i, t in enumerate(things):
        if not t["link"] and not t.get("button") and clean(t["name"]) and videos.alike(clean(t["name"]), title) >= .9 and not side(t):
            for b in things[i + 1:]:
                if b.get("button") and PLAY.search(clean(b["name"])):
                    return b
    return None
