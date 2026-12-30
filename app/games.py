"""The user's games in Steam and in Epic Games, to start them by name. Steam comes first.

It only reads the lists of games that both programs keep on this PC: what is installed, and what is in the library.
It never opens the files with accounts, sign-ins or friends."""
import base64
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import NamedTuple

import videos

WIN = sys.platform == "win32"
NOT_GAMES = re.compile(r"^(?:steamworks common|steam linux runtime|proton\b|steamvr|directx|steam controller)|\b(?:redistributables?|dedicated server|soundtrack|sdk)\b", re.I)
EPIC = Path(os.environ.get("ProgramData") or r"C:\ProgramData", "Epic", "EpicGamesLauncher", "Data")
LIBRARY = {"at": 0.0, "games": []}    # what he owns but may not have installed. Reading it takes longer, so it's kept
LOCK = threading.Lock()
problems = []    # what couldn't be read, for check.txt


class Game(NamedTuple):
    name: str
    shop: str           # Steam or Epic Games
    ident: str
    installed: bool

    def url(self):    # only for Steam and Epic Games
        if self.shop == "Steam":
            return f"steam://{'rungameid' if self.installed else 'install'}/{self.ident}"
        return f"com.epicgames.launcher://apps/{urllib.parse.quote(self.ident, safe='')}?action=" + ("launch&silent=true" if self.installed else "install")


def note(what, e):
    problems.append(f"{what}: {type(e).__name__}: {e}"[:160])
    del problems[:-6]


def registry(path, name):
    if not WIN:
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def steam_folder():
    path = Path(registry(r"Software\Valve\Steam", "SteamPath") or r"C:\Program Files (x86)\Steam")
    return path if path.is_dir() else None


def value(text, key):
    """One value out of Steam's text files: "name"  "Elden Ring"."""
    m = re.search(rf'"{key}"\s+"((?:[^"\\]|\\.)*)"', text, re.I)
    return re.sub(r"\\(.)", r"\1", m[1]) if m else ""


def steam_installed():
    root, out = steam_folder(), {}
    if not root:
        return []
    folders = [root]
    try:
        text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        folders += [Path(re.sub(r"\\(.)", r"\1", p)) for p in re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', text)]
    except OSError as e:
        note("steam folders", e)
    for folder in folders:
        try:
            files = list((folder / "steamapps").glob("appmanifest_*.acf"))
        except OSError:
            continue
        for file in files:
            try:
                text = file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            ident, name, state = value(text, "appid"), value(text, "name"), value(text, "StateFlags")
            if ident.isdigit() and name and not NOT_GAMES.search(name):
                out[ident] = Game(name, "Steam", ident, bool(int(state or 4) & 4) if (state or "4").isdigit() else True)
    return list(out.values())


def epic_installed():
    out = {}
    try:
        files = list((EPIC / "Manifests").glob("*.item"))
    except OSError:
        return []
    for file in files:
        try:
            d = json.loads(file.read_text(encoding="utf-8", errors="replace"))
            kinds = d.get("AppCategories") or []
            if d.get("bIsIncompleteInstall") or not d.get("DisplayName") or any(str(k).startswith("plugins") for k in kinds) or ("addons" in kinds and "addons/launchable" not in kinds):
                continue
            out[d["AppName"]] = Game(d["DisplayName"], "Epic Games", f"{d['CatalogNamespace']}:{d['CatalogItemId']}:{d['AppName']}", True)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            note("epic game", e)
    return list(out.values())


# ---- the library: names of games that aren't installed
def text_at(data, at):
    end = data.index(b"\0", at)
    return data[at:end].decode("utf-8", "replace"), end + 1


def common(data, at, keys):
    """name and type out of one game's binary block. keys is the list of words that the blocks share, or None."""
    want, where = {}, []
    while at < len(data):
        kind = data[at]
        at += 1
        if kind in (8, 11):
            if not where:
                break
            left = where.pop()
            if left == "common" and "name" in want:
                break
            continue
        if keys is None:
            key, at = text_at(data, at)
        else:
            key, at = keys[struct.unpack_from("<I", data, at)[0]], at + 4
        if kind == 0:
            where.append(key.lower())
        elif kind == 1:
            text, at = text_at(data, at)
            if where and where[-1] == "common" and key.lower() in ("name", "type"):
                want[key.lower()] = text
        elif kind in (2, 3, 4, 6):
            at += 4
        elif kind in (7, 10):
            at += 8
        elif kind == 5:
            at += 4 + 2 * struct.unpack_from("<I", data, at)[0]
        else:
            raise ValueError(f"unknown kind {kind}")
    return want


def split_file(root, ident):
    """The newer Steam keeps its list of games in 256 files. This is the one that has this game."""
    h = ident
    h ^= h >> 16
    h = h * 0x85EBCA6B & 0xFFFFFFFF
    h ^= h >> 13
    h = h * 0xC2B2AE35 & 0xFFFFFFFF
    h ^= h >> 16
    return root / "appcache" / "appinfo" / f"appinfo_{h & 255:02x}.vdf"


def words_of(data, at, count):
    out = []
    for _ in range(count):
        word, at = text_at(data, at)
        out.append(word)
    return out


def names(root, wanted):
    """{number: (name, type)} for these Steam numbers."""
    out, old = {}, root / "appcache" / "appinfo.vdf"
    if not (root / "appcache" / "appinfo").is_dir() and old.is_file():
        data = old.read_bytes()
        version, at, keys = data[0], 8, None
        if data[1:4] != b"\x44\x56\x07" or version not in (40, 41):
            raise ValueError(f"unknown list of games {data[:4].hex()}")
        if version == 41:
            table = struct.unpack_from("<q", data, 8)[0]
            keys, at = words_of(data, table + 4, struct.unpack_from("<I", data, table)[0]), 16
        while at + 8 <= len(data):
            ident, size = struct.unpack_from("<II", data, at)
            if not ident:
                break
            if ident in wanted:
                got = common(data[at + 8:at + 8 + size], 60, keys)
                out[ident] = got.get("name", ""), got.get("type", "").lower()
            at += 8 + size
        return out
    by_file = {}
    for ident in wanted:
        by_file.setdefault(split_file(root, ident), set()).add(ident)
    for file, idents in by_file.items():
        try:
            data = file.read_bytes()
        except OSError:
            continue
        try:
            if data[:4] != b"\x2a\x44\x56\x07":
                raise ValueError(f"unknown list of games {data[:4].hex()}")
            apps, index, count, table = struct.unpack_from("<4I", data, 16)
            keys, start, at = words_of(data, 44 + index, count), 44 + index + table, 44
            for _ in range(apps):
                ident, place, size, rest = struct.unpack_from("<4I", data, at)
                at += 16 + rest
                if ident in idents:
                    got = common(data[start + place:start + place + size], 20, keys)
                    out[ident] = got.get("name", ""), got.get("type", "").lower()
        except (ValueError, IndexError, struct.error) as e:
            note("steam names", e)
    return out


def steam_library():
    """The games in the library of the account that Steam uses now."""
    root = steam_folder()
    if not root:
        return []
    user = registry(r"Software\Valve\Steam\ActiveProcess", "ActiveUser")
    folders = [root / "userdata" / str(user)] if user else [f for f in (root / "userdata").glob("*") if f.name.isdigit() and f.name != "0"]
    ids = {int(f.stem) for folder in folders for f in (folder / "config" / "librarycache").glob("*.json") if f.stem.isdigit()}
    return [Game(n, "Steam", str(i), False) for i, (n, kind) in names(root, ids).items() if n and kind in ("game", "") and not NOT_GAMES.search(n)]


def epic_library():
    file = EPIC / "Catalog" / "catcache.bin"
    if not file.is_file():
        return []
    out = []
    for d in json.loads(base64.b64decode(file.read_bytes())):
        kinds = {str(c.get("path")) for c in d.get("categories") or [] if isinstance(c, dict)}
        app = next((r.get("appId") for r in d.get("releaseInfo") or [] if isinstance(r, dict) and r.get("appId")), "")
        if d.get("title") and app and "games" in kinds and not d.get("mainGameItem"):
            out.append(Game(d["title"], "Epic Games", f"{d.get('namespace')}:{d.get('id')}:{app}", False))
    return out


def library(fresh=False):
    with LOCK:
        if fresh or time.time() - LIBRARY["at"] > 600:
            found = []
            for what, read in (("steam library", steam_library), ("epic library", epic_library)):
                try:
                    found += read()
                except Exception as e:    # a new version of these files must not break anything else
                    note(what, e)
            LIBRARY.update(at=time.time(), games=found)
        return LIBRARY["games"]


def installed(shop=""):
    return [g for s, read in (("Steam", steam_installed), ("Epic Games", epic_installed)) if shop in ("", s) for g in read() if g.installed]


# ---- everything else that is a game: Riot, Battle.net, EA, Ubisoft, GOG, Rockstar, Xbox and the ones with their own starter
KNOWN = re.compile(r"^(?:valorant|league of legends|teamfight tactics|legends of runeterra|2xko|overwatch.*|diablo.*|hearthstone|world of warcraft.*|starcraft.*|warcraft.*|heroes of the storm|call of duty.*"
                   r"|fortnite|rocket league|fall guys|roblox(?: player)?|minecraft(?: launcher| dungeons| for windows| legends| java edition)?|hytale(?: launcher)?|genshin impact|honkai.*|zenless zone zero|wuthering waves"
                   r"|the sims.*|apex legends|ea sports.*|fifa.*|battlefield.*|osu!?|escape from tarkov|world of tanks|war thunder|lunar client|badlion client|feather launcher|grand theft auto.*|red dead.*|among us|forza.*|halo.*|sea of thieves)$", re.I)
HOMES = (("Riot Games", r"\\Riot Games\\"), ("Xbox", r"\\XboxGames\\"), ("Ubisoft", r"\\Ubisoft Game Launcher\\games\\"), ("GOG", r"\\GOG (?:Galaxy\\)?Games\\"), ("EA", r"\\(?:EA|Origin) Games\\"), ("Rockstar Games", r"\\Rockstar Games\\"))
BLIZZARD = re.compile(r"^(?:overwatch|diablo|hearthstone|world of warcraft|starcraft|warcraft|heroes of the storm)", re.I)
RIOT = re.compile(r"^(?:valorant|league of legends|teamfight tactics|legends of runeterra|2xko)", re.I)
NOT_ONE = re.compile(r"\b(?:riot client|social club|ubisoft connect|ea app|uninstall|updater?|crash|report|settings|config|repair|manual|read ?me|website|support|server|editor|mod(?:ding)? tools|benchmark|play games)\b|^(?:launcher|rockstar games launcher)$", re.I)
SHELF = {"at": 0.0, "games": []}


def plainly(s):
    return "".join(videos.words(re.sub(r"[™®©'’]", "", s)))


def xbox_folders():
    """The names of the games that the Xbox app put on any drive."""
    out = set()
    for d in "CDEFGH" if WIN else "":
        try:
            out |= {plainly(e.name) for e in os.scandir(f"{d}:\\XboxGames") if e.is_dir() and e.name != "GameSave"}
        except OSError:
            pass
    return out


def others(shortcuts, store, target=lambda path: "", xbox=None):
    """Games that aren't from Steam or Epic Games. shortcuts: {name: Path} from the Start menu, store: {name: (name, app id)}, target: where a shortcut goes."""
    out, xbox = {}, xbox_folders() if xbox is None else xbox
    for path in shortcuts.values():
        name = path.stem
        if NOT_ONE.search(name) or NOT_GAMES.search(name):
            continue
        goes = target(path)
        shop = next((s for s, where in HOMES if re.search(where, goes, re.I)), "")
        if shop or KNOWN.match(name):
            shop = "Battle.net" if BLIZZARD.match(name) else shop or ("Riot Games" if RIOT.match(name) else "Other games")
            out.setdefault(plainly(name), Game(re.sub(r"^Hytale Launcher$", "Hytale", name), shop, str(path), True))
    for name, ident in store.values():
        if plainly(name) in out or NOT_ONE.search(name) or NOT_GAMES.search(name) or "!" not in ident:    # with "!" it's from the Microsoft Store, the rest are the shortcuts from above
            continue
        if plainly(name) in xbox or KNOWN.match(name):
            out[plainly(name)] = Game(name, "Xbox", "app:" + ident, True)
    return list(out.values())


def shelf(shortcuts, store, target, fresh=False):
    """Every installed game, each once, for the file ball. Steam's come first."""
    if fresh or time.time() - SHELF["at"] > 300:
        got = {}
        for g in installed() + others(shortcuts(), store(), target):
            got.setdefault(plainly(g.name), g)
        SHELF.update(at=time.time(), games=sorted(got.values(), key=lambda g: g.name.casefold()))
    return SHELF["games"]


def fit(want, found):
    """The games this name fits, best kind of match only. Names arrive misspelled, so they also count by sound."""
    plain = lambda s: "".join(videos.words(re.sub(r"[™®©'’]", "", s)))
    if len(plain(want)) < 2:
        return []
    same = [g for g in found if plain(g.name) == plain(want)]
    if same:
        return same[:1]
    scored = [(videos.alike(want, g.name), videos.score(want, g.name), g) for g in found]
    near = max((a for a, _, _ in scored), default=0)
    if near >= (.8 if scored and all(g.installed for _, _, g in scored) else .87):    # asking to install the wrong one is worse than not finding it
        return [g for a, _, g in scored if a >= near - .03]
    part = [(s, a, g) for a, s, g in scored if s >= (.82 if len(want.split()) > 1 else .95)]    # "assassin's creed" for Assassin's Creed Shadows
    top = max((s for s, _, _ in part), default=0)
    return [g for s, a, g in sorted(part, key=lambda p: -p[1]) if s >= top - .05]


def find(want, shop=""):
    """The games he can mean. What is installed goes before the rest, and Steam before Epic Games."""
    for where in ((shop,) if shop else ("Steam", "Epic Games")):
        got = fit(want, installed(where))
        if got:
            return got
    for where in ((shop,) if shop else ("Steam", "Epic Games")):
        got = fit(want, [g for g in library() if g.shop == where])
        if got:
            return got
    return []


def exact(want):
    """The installed game with exactly this name, or None."""
    plain = lambda s: "".join(videos.words(re.sub(r"[™®©'’]", "", s)))
    return next((g for g in installed() if plain(g.name) == plain(want)), None) if len(plain(want)) > 1 else None


OPEN_NOW = re.compile(r"[ ,.]*\b(?:(?:but |and |cause |because )?(?:it'?s|it is|its) (?:already )?(?:open(?:ed)?|running|on)(?: already| now)?|already (?:open(?:ed)?|running))$", re.I)


def asked(name):
    """(the game's name, did he say that it's open) for "Plague Inc evolved its open already"."""
    name = " ".join(name.split())
    short = OPEN_NOW.sub("", name).strip()
    return (short, True) if short and short != name else (name, False)


def called(want):
    """The installed game that starts with these words, also with a typo: "plauge inc" is "Plague Inc: Evolved". Two words at least, so "play thunder" stays a song."""
    w = videos.words(want)
    if len(w) < 2:
        return None
    fits = lambda g: len(g) >= len(w) and w[0][:1] == g[0][:1] and any(a == b for a, b in zip(w, g)) and all(a == b or min(len(a), len(b)) > 3 and videos.alike(a, b) >= .8 for a, b in zip(w, g))
    hits = [g for g in installed() if fits(videos.words(re.sub(r"[™®©'’]", "", g.name)))]
    return hits[0] if len(hits) == 1 else None


def open_window(game, windows):
    """The window of this game if it's running, or None."""
    plain = lambda s: "".join(videos.words(re.sub(r"[™®©'’]", "", s)))
    want = plain(game.name)
    no = re.compile(r"explorer|steam|epic|chrome|edge|firefox|opera|brave|vivaldi|discord|notepad|code|claude|python", re.I)
    return next((w for w in windows if not no.search(w.get("app") or "") and (plain(w["title"]) == want or len(plain(w["title"])) > 6 and (want.startswith(plain(w["title"])) or len(want) > 6 and plain(w["title"]).startswith(want)))), None)


def start(game):
    """Hands the game to Steam or Epic Games. For one that isn't installed that opens their own install window."""
    if not WIN:
        return False
    try:
        if game.shop in ("Steam", "Epic Games"):
            os.startfile(game.url())
        elif game.ident.startswith("app:"):
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + game.ident[4:]])
        else:
            os.startfile(game.ident)    # a shortcut from the Start menu
        return True
    except OSError as e:
        note("start", e)
        return False


def summary():
    """For check.txt: only how many, no names."""
    problems.clear()
    try:
        have, all_of = installed(), library(True)
        n = lambda games, shop: sum(g.shop == shop for g in games)
        return "games: " + ", ".join(f"{s} {n(have, s)} installed and {n(all_of, s)} in the library" for s in ("Steam", "Epic Games")) + ("; ".join(["", *problems]) if problems else "")
    except Exception as e:
        return f"games: FAILED {type(e).__name__}: {e}"
