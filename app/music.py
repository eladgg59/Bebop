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
    for t in things:
        if t["link"] and PLAYLIST.search(t["url"]) and clean(t["name"]):
            out.setdefault(t["url"].split("?")[0], (clean(t["name"]), t))
    return list(out.values())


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
