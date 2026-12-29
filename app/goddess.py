"""Bebop plays Drunken Goddess Reflux by himself, only by looking at the screen. No mod, and he reads nothing inside the game.
Three glasses with known strengths get shuffled. He takes one, Femme takes one of the others, and whoever reaches their limit loses. The odds are worked out here in plain code (Table and best),
eyes.py reads the words, and sign() reads the numbers that float over the glasses. The local model only talks. A screen he doesn't know goes to the normal player in playany.py."""
import difflib
import functools
import itertools
import random
import re
import time

import eyes
import playany

NAMES = ("drunkengoddess", "pukeygoddess")    # the second one is how the game calls its own files
SLOTS, TABLE = (.4, .5, .604), .86    # where the glasses stand when he can't find them
DRINKS = (1, 5, 9, -3)
CARDS = {"CHECK": "check", "DOUBLEFIST": "fist", "COOLOFF": "cool", "DEMONSBLESSING": "bless", "BELLOFCONFUSION": "bell", "BREAKTHROUGH": "smash", "DOPING": "dope", "HEAVENORHELL": "coin", "PUKEYKISS": "kiss", "RESETTINGSHOT": "reset"}
ENDS = ("fist", "bell", "smash")    # after these he has to take a glass at once
NEEDS = {"check": 1, "fist": 2, "cool": 2, "bless": 10, "bell": 10, "smash": 2, "dope": 1, "coin": 2, "reset": 2}    # how drunk he has to be for level 1. Every level more needs 12 more
# Femme's rules: how often each comes on level 1, 2, 3, 4 and in the 99 showdowns, and what another one costs. From players' tables, so only about right
RULES = {
    "DOUBLE": ((36, 14, 0, 0, 0), 100), "TRIPLE": ((0, 0, 8, 7, 7), 100), "WATERCHASER": ((9, 7, 0, 0, 0), 50), "HELLSPIRYTUS": ((36, 0, 0, 0, 0), 100), "ASTAQUILA": ((0, 0, 15, 13, 13), 200),
    "CHAOSTRICK": ((18, 14, 8, 7, 7), 100), "SUDDENDEATH": ((0, 21, 8, 7, 7), 100), "BRAINFOG": ((0, 21, 8, 7, 7), 200), "ARMAGEDDON": ((0, 0, 12, 7, 7), 200), "LIMIT": ((0, 0, 12, 7, 7), 200),
    "DEMONSDECREE": ((0, 0, 12, 10, 10), 200), "LASTCALL": ((0, 0, 8, 7, 7), 300), "HANGOVER": ((0, 0, 0, 10, 10), 200), "FEMMESBLESSING": ((0, 0, 0, 10, 10), 300), "TRICKTAX": ((0, 21, 12, 10, 10), 200),
    "PROHIBITION": ((0, 0, 0, 0, 0), 200), "INFERNOSEVEN": ((0, 0, 0, 0, 0), 100),
}
LINES = {"check": "Check", "fist": "Double-Fist", "cool": "Cool Off", "bless": "Demon's Blessing", "bell": "Bell of Confusion", "smash": "Breakthrough", "dope": "Doping", "coin": "Heaven or Hell", "kiss": "Pukey Kiss", "reset": "Resetting Shot", "buzz": "Bad Buzz", "liver": "Demon's Liver"}


def flat(words):
    return re.sub(r"[^A-Z0-9]", "", words.upper())


def rule_names(words):
    """Femme's rules among these words, also if a letter was read wrong."""
    out = []
    for w in words:
        f = flat(w)
        if len(f) > 4 and (name := next(iter(difflib.get_close_matches(f, RULES, 1, .8)), "")) and name not in out:
            out.append(name)
    return out


# ---- the odds
class Table:
    """How likely he wins from here, for every pair of room left: his own and hers. Room is the limit minus what somebody has drunk."""
    HERS, MINE, KNOWS = 260, 80, .75    # KNOWS: how often a card tells him what is in the glasses

    def __init__(self):
        combos = [(c, 1 + 2 * (len(set(c)) > 1)) for c in ((1, 1, 1), (1, 1, 5), (1, 5, 5), (5, 5, 5))]
        self.rows = [[0.0] * (self.MINE + 1) for _ in range(self.HERS + 1)]
        for h in range(1, self.HERS + 1):
            for m in range(1, self.MINE + 1):
                total = 0
                for combo, weight in combos:
                    each = [sum(self.after(m, h, combo[i], combo[j]) for j in range(3) if j != i) / 2 for i in range(3)]
                    total += weight * (self.KNOWS * max(each) + (1 - self.KNOWS) * sum(each) / 3)
                self.rows[h][m] = total / 8

    def after(self, m, h, mine, hers):
        """The chance to win once he drank `mine` and she drank `hers`."""
        m, h = m - mine, h - hers
        if m <= 0 or h <= 0:
            return .5 if m <= 0 and h <= 0 else float(h <= 0)    # both at once is a draw, and it's played again
        return self.rows[min(h, self.HERS)][min(m, self.MINE)] + (m * 3 - h + 200) * 1e-7    # the small rest decides when both ways look equally hopeless


TABLE_OF_ODDS = None


def odds():
    global TABLE_OF_ODDS
    TABLE_OF_ODDS = TABLE_OF_ODDS or Table()
    return TABLE_OF_ODDS


def ways(combo, seen):
    """Every way the drinks can stand in the glasses, if he has seen some of them. seen: {glass: strength}."""
    left = list(combo)
    for v in seen.values():
        if v in left:
            left.remove(v)
        elif left:    # a card changed this one, so one of the others is gone
            left.pop()
    free = [i for i in range(len(combo)) if i not in seen]
    return [{**seen, **dict(zip(free, p))} for p in sorted(set(itertools.permutations(left[:len(free)])))]


def settle(m, h, mine, hers, rules=(), full=999):
    """The chance to win after one round of drinks under Femme's rules. mine and hers are what the two drank, full is her whole limit.
    A rule only counts for this turn, so what comes after it is worked out without one."""
    after = odds().after
    if "FEMMESBLESSING" in rules and mine <= hers:    # his limit drops by 10 unless he drank the stronger one
        m -= 10
    if "DEMONSDECREE" in rules:    # his drink sobers her up
        hers -= mine
    if "DECREEHERS" in rules:    # and this way her own drink does
        hers = -abs(hers)
    if "LASTCALL" in rules and hers >= h:    # only 10 above her limit counts, or else she is back at 6 below it
        return after(m, h, mine, hers) if hers >= h + 10 else after(m, 6, mine, 0)
    return after(m, min(h, full + hers), mine, hers)    # she can't be more sober than sober


def best(combo, seen, m, h, less=0, rules=(), full=999):
    """The best glass to take when he has no cards to play, and the chance to win with it: (chance, [glass]).
    rules: Femme's rules of this turn. m, h: room left. less: what comes off every drink, below 0 for Bad Buzz."""
    world = believe(combo, seen)
    return Plan(m, rules, full).take(world, m, h, less)


class Plan:
    """Thinks several cards ahead: Check, then Demon's Blessing on the strong glass, then Bell of Confusion. He plays the first card, looks again, and plans again.
    What he believes about the glasses is a list of ways, each with how likely it is and the three strengths."""
    KEEP = {"check": .016, "cool": .2, "dope": .03, "coin": .1, "bless": .12, "fist": .03, "bell": .06, "smash": .15, "kiss": .08}    # how much a card has to help to be used now and not later. Found with thousands of pretend matches
    DEEP, LATER = 4, 1.5    # how many cards in one turn, and for how many turns a Demon's Liver helps

    def __init__(self, limit, rules=(), full=999, lean=.5, tax=0):
        self.limit, self.rules, self.full, self.lean, self.tax, self.known, self.ends, self.odds = limit, rules, full, lean, tax, {}, {}, {}

    def after(self, m, h, mine, hers):
        key = m, h, mine, hers
        if key not in self.odds:
            self.odds[key] = settle(m, h, mine, hers, self.rules, self.full)
        return self.odds[key]

    def take(self, world, m, h, less, bonus=0, how="", chance=1.0):
        """The best glass to take now: (chance to win, [glasses]). lean: how often she takes the stronger one of two. bonus: the Livers that come from Doping."""
        key = world, m, h, less, bonus, how, chance
        if key in self.ends:
            return self.ends[key]
        top = (-1.0, [0])
        for mine in ((0, 1), (0, 2), (1, 2)) if how == "fist" else ((0,), (1,), (2,)):
            rest, total = [i for i in range(3) if i not in mine], 0
            for sure, w in world:
                drink = sum(max(0, w[i] - less) if w[i] > 0 else w[i] for i in mine)
                room = m + int(bonus * len(mine) * self.LATER)
                if room - drink <= 0 or drink >= m:    # Livers come too late for this drink
                    room = m
                if how == "fist":
                    total += sure * self.after(room, h, drink, w[rest[0]])
                    continue
                low, high = sorted((w[rest[0]], w[rest[1]]))
                me, add = (0, 0) if how == "smash" else (0, drink) if how == "kiss" else (drink, 0)
                one = (1 - self.lean) * self.after(room, h, me, low + add) + self.lean * self.after(room, h, me, high + add)
                total += sure * (chance * self.after(room, h, drink, low + high) + (1 - chance) * one if how == "bell" else one)
            if total > top[0] + 1e-12:
                top = total, list(mine)
        self.ends[key] = top
        return top

    def think(self, world, m, h, less, hand, drunk, bonus=0, deep=None):
        """(chance to win, what to do, the glasses for it). What to do is "take" or a card (name, level, need). hand: a sorted tuple of those."""
        deep = self.DEEP if deep is None else deep
        key = world, m, h, less, hand, drunk, bonus, deep
        if key in self.known:
            return self.known[key]
        chance, on = self.take(world, m, h, less, bonus)
        top, real = chance, (chance, "take", on)
        for card in dict.fromkeys(hand if deep else ()):
            name, level, need = card
            if need > drunk:
                continue
            left, cost = list(hand), self.KEEP.get(name, 0) + self.tax
            left.remove(card)
            left, found = tuple(left), []
            go = lambda world, m=m, drunk=drunk, bonus=bonus: self.think(world, m, h, less, left, drunk, bonus, deep - 1)[0]
            if name in ("fist", "bell", "smash", "kiss"):
                found.append(self.take(world, m, h, less, bonus, name, (.5, .7, .9, 1)[level - 1]))
            elif name == "check":
                free = [i for i in range(3) if len({w[i] for _, w in world}) > 1]
                for i in free[:1] if len({tuple(sorted(w)) for _, w in world}) == 1 else free:    # nobody can tell the glasses apart before the first look
                    found.append((sum(self.open(world, i, go)), [i]))
            elif name == "bless":
                found += [(go(merge((p, tuple(min(99, v * (level + 1)) if i == g else v for i, v in enumerate(w))) for p, w in world)), [g]) for g in range(3)]
            elif name == "coin":
                found += [(sum(go(merge((p, tuple(new if i == g else v for i, v in enumerate(w))) for p, w in world)) for new in (-3, 9)) / 2, [g]) for g in range(3)]
            elif name == "cool":
                off, down = 10 if level == 4 else 8, (3, 2, 1, 1)[level - 1]
                off = min(off, drunk)
                if self.limit - down > 6 and off > down and m + off - down > 0:
                    found.append((go(world, m + off - down, drunk - off), []))
            elif name == "dope" and bonus < 8:
                found.append((go(world, bonus=bonus + level), []))
            for value, where in found:
                worth_it = value - cost * min(1, 4 * value) if value < .9999 else value - cost * .05    # when he can win right now, nothing is worth saving
                if worth_it > top + 1e-9:
                    top, real = worth_it, (value, card, where)
        self.known[key] = real
        return real

    def open(self, world, i, go):
        for v in {w[i] for _, w in world}:
            part = [(p, w) for p, w in world if w[i] == v]
            sure = sum(p for p, _ in part)
            yield sure * go(merge((p / sure, w) for p, w in part))


def merge(world):
    """The same way twice counts as one."""
    out = {}
    for p, w in world:
        out[w] = out.get(w, 0) + p
    return tuple(sorted((round(p, 6), w) for w, p in out.items()))


def believe(combo, seen, times=None):
    """What can be in the glasses, as Plan wants it."""
    every = ways(combo, seen)
    return merge((1 / len(every), tuple(min(99, w[i] * (times or {}).get(i, 1)) for i in range(3))) for w in every)


def drinks(rules, drunk=0):
    """The strengths that can be on the bottles under these rules. drunk: how much Femme has had, half of it is an Astaquila."""
    base = {1, 5}
    if "WATERCHASER" in rules:
        base.add(-3)
    if "HELLSPIRYTUS" in rules:
        base.add(9)
    if "SUDDENDEATH" in rules:
        base = {v for v in base if v >= 5}
    if "ARMAGEDDON" in rules:
        base = {-3, 9}
    if "ASTAQUILA" in rules and drunk:
        base.add(drunk)
    return sorted(v * (3 if "TRIPLE" in rules else 2 if "DOUBLE" in rules else 1) for v in base)


def worth(combo, m, h, rules=(), full=999, knows=.5, less=0):
    """How good these bottles are. knows: how likely his cards show him everything."""
    law, every = {"less": less, "rules": rules, "full": full}, ways(combo, {})
    return best(combo, {}, m, h, **law)[0] * (1 - knows) + sum(best(combo, w, m, h, **law)[0] for w in every) / len(every) * knows


def usual(m, h, rules=(), full=999, drunk=0, knows=.5, less=0):
    """The same for bottles he hasn't seen yet."""
    pool, total, n = drinks(rules, drunk), 0, 0
    for combo in itertools.combinations_with_replacement(pool, 3):
        weight = {1: 1, 2: 3, 3: 6}[len(set(combo))]
        total, n = total + weight * worth(combo, m, h, rules, full, knows, less), n + weight
    return total / n


@functools.lru_cache(maxsize=2000)
def under(rules, me, her, coins):
    """The chance to win if these rules hold for the next turn. me and her: (drunk, limit)."""
    (m, M), (f, F) = me, her
    price = 100 * (3 if "TRIPLE" in rules else 2 if "DOUBLE" in rules else 1)
    knows = min(.6, .1 if "BRAINFOG" in rules and m < 21 else .6, .1 if "TRICKTAX" in rules and coins < price else .5 if "TRICKTAX" in rules else .6, .35 if "LIMIT" in rules or "PROHIBITION" in rules else .6) if m else 0
    if "ASTAQUILA" in rules:
        f = f // 2
    return usual(max(1, M - m), max(1, F - f), rules, F, f, knows, -2 if "HANGOVER" in rules else 0)


def judge(names, me, her, coins, level):
    """Is another rule better than this one? (the chance with this one, the chance with an average one)."""
    odds_now = [(k, v[0][min(5, max(1, level)) - 1]) for k, v in RULES.items() if v[0][min(5, max(1, level)) - 1]]
    rows = [((a,), n) for a, n in odds_now] if len(names) < 2 else [((a, b), x * y) for (a, x), (b, y) in itertools.combinations(odds_now, 2)]
    return under(tuple(sorted(names)), me, her, coins), sum(under(tuple(sorted(k)), me, her, coins) * n for k, n in rows) / sum(n for _, n in rows)


def solve(total, read, factor=1, pool=()):
    """The three drinks, from the numbers over the bottles (None where he couldn't read one) and the base score, which is their sum. pool: what Femme's rules allow."""
    likely, pool = set(pool), sorted({v * f for v in DRINKS for f in ({1, factor})} | set(pool))
    known = [v for v in read if v is not None]
    if len(known) == 3 and (total is None or sum(known) == total):
        return known
    fits = [c for c in itertools.combinations_with_replacement(sorted({*pool, *known}), 3) if total is not None and sum(c) == total]
    good = [c for c in fits if not list((lambda a: [a.remove(v) if v in a else a.append(None) for v in known] and [x for x in a if x is None])(list(c)))]
    plain = likely or {1, 5, factor, 5 * factor}    # water and Hellspirytus only come with Femme's rules, so they are the last guess
    good = sorted(good or fits, key=lambda c: sum(v not in plain for v in c))
    if good:
        return list(good[0])
    return known if len(known) == 3 else None


# ---- the numbers in the picture
def cream(q):
    """The pale yellow of the numbers over the glasses and bottles."""
    import numpy as np
    q = q.astype(np.int16)
    b, g, r = q[:, :, 0], q[:, :, 1], q[:, :, 2]
    far = np.maximum.reduce([255 - r, abs(g - 252), abs(b - 222) * 7 // 10])
    return ((far < 62) & (r - b > 1) & (g - b > -6)).astype(np.uint8)


def sign(pic, x, y, h=.075, w=.034):
    """The number whose middle is near this place, "?" for a question mark, or None if he can't read it."""
    import cv2
    import numpy as np
    H, W = pic.shape[:2]
    q = pic[max(0, int((y - h) * H)):int((y + h) * H), max(0, int((x - w) * W)):int((x + w) * W)]
    if q.size == 0:
        return None
    k = 1080 / H
    q = cv2.resize(q, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA)
    n, marks, s, c = cv2.connectedComponentsWithStats(cream(q))
    hh, ww = q.shape[:2]
    parts = [i for i in range(1, n) if s[i][4] > 45 and s[i][3] < 100 and s[i][2] < 70 and s[i][0] > 1 and s[i][0] + s[i][2] < ww - 1]
    if not parts:
        return None
    seed = max(parts, key=lambda i: s[i][4] * (1 - abs(c[i][0] - ww / 2) / ww) * (1 - abs(c[i][1] - hh / 2) / hh))
    keep, box, more = [seed], [s[seed][0], s[seed][1], s[seed][0] + s[seed][2], s[seed][1] + s[seed][3]], True
    while more:    # a number is made of pieces, with dark lines between them
        more = False
        for i in parts:
            a = [s[i][0], s[i][1], s[i][0] + s[i][2], s[i][1] + s[i][3]]
            if i not in keep and a[0] - box[2] < 14 and box[0] - a[2] < 14 and a[1] - box[3] < 20 and box[1] - a[3] < 20:
                new = [min(a[0], box[0]), min(a[1], box[1]), max(a[2], box[2]), max(a[3], box[3])]
                if new[3] - new[1] <= 100 and new[2] - new[0] <= 112:
                    box, more = new, True
                    keep.append(i)
    if not 46 <= box[3] - box[1] <= 100:
        return None
    shape = np.isin(marks, keep)[box[1]:box[3], box[0]:box[2]].astype(np.uint8)
    rows = shape.sum(1)
    low = rows[int(len(rows) * .6):int(len(rows) * .93)]
    if box[2] - box[0] < 62 and len(low) and low.min() <= 1:    # a gap right through and a dot below it
        dot = np.where(shape[int(len(rows) * .6) + int(np.argmin(low)):].any(0))[0]
        if len(dot) and dot[-1] - dot[0] < .55 * shape.shape[1] + 4:
            return "?"
    top = ("", .85)
    for close in (0, 3):
        z = cv2.morphologyEx(shape * 255, cv2.MORPH_CLOSE, np.ones((close, close), np.uint8)) if close else shape * 255
        z = cv2.copyMakeBorder(255 - z, 14, 14, 20, 20, cv2.BORDER_CONSTANT, value=255)
        with eyes.LOCK:
            if eyes.READER is None:
                from rapidocr_onnxruntime import RapidOCR
                eyes.READER = RapidOCR()
            got, _ = eyes.READER(cv2.cvtColor(z, cv2.COLOR_GRAY2BGR), use_det=False, use_cls=False)
        if got and re.fullmatch(r"-?\d{1,2}", got[0][0] or "") and float(got[0][1]) > top[1]:
            top = (got[0][0], float(got[0][1]))
    return int(top[0]) if top[0] else None


def glasses(pic):
    """The glasses on the table, from left to right: [(x, y)]. They are found by the pink drink in them."""
    import cv2
    import numpy as np
    x0, y0 = .28, .42
    q = cv2.resize(pic, (1280, 720))[int(y0 * 720):int(.95 * 720), int(x0 * 1280):int(.72 * 1280)].astype(np.int16)
    b, g, r = q[:, :, 0], q[:, :, 1], q[:, :, 2]
    pink = ((r > 225) & (g > 60) & (g < 190) & (b > 130) & (b < 225) & (r - g > 60) & (b - g > 15)).astype(np.uint8)
    n, _, s, c = cv2.connectedComponentsWithStats(cv2.morphologyEx(pink, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)))
    found = sorted((float(c[i][0] / 1280 + x0), float(c[i][1] / 720 + y0)) for i in range(1, n) if 18 < s[i][2] < 62 and 10 < s[i][3] < 70 and s[i][4] > 230)
    rows = [[f for f in found if abs(f[1] - y[1]) < .02] for y in found]    # they stand in one row
    row = max(rows, key=len, default=[])
    return row if len(row) in (2, 3) and all(.07 < b[0] - a[0] < .24 for a, b in zip(row, row[1:])) else []


def glow(pic, what):
    """The middle and the height of what he walks to: "soul" for a burning soul, "femme" for her pink hair. (x, y, height) or None."""
    import cv2
    import numpy as np
    hsv = cv2.cvtColor(cv2.resize(pic, (640, 360)), cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    if what == "soul":
        mask = (((h > 88) & (h < 118) & (s > 90) & (v > 190)) | ((h > 22) & (h < 34) & (s > 130) & (v > 190)) | (((h < 6) | (h > 176)) & (s > 170) & (v > 190)))
    else:
        mask = (h > 163) & (h < 178) & (s > 70) & (s < 150) & (v > 110)
    n, _, st, c = cv2.connectedComponentsWithStats(cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)))
    big = max(range(1, n), key=lambda i: st[i][4], default=0)
    if not big or st[big][4] < 90 or st[big][3] < 10:
        return None
    return float(c[big][0] / 640), float(c[big][1] / 360), float(st[big][3] / 360)


class Goddess(playany.Screen):
    def __init__(self, task):
        super().__init__(task)
        self.name = "Drunken Goddess Reflux"
        self.pic, self.words, self.lost_at, self.same_at = None, [], 0, time.time()
        self.her, self.me, self.coins = None, None, None    # (drunk, limit) of both, and his coins
        self.rules, self.level, self.only, self.tax = (), 1, "", 0    # Femme's rules for this turn, the level, the one card that Limit allows, and what a card costs
        self.accepted = ()    # the rules he said yes to, in case the small letters on the next screen can't be read
        self.match_over, self.walk_at, self.walks, self.bought, self.near, self.changed_rules = "", 0.0, 0, 0, 0, 0
        self.guess = None    # what he expected from the last glass, to learn from it
        self.new_turn()

    def new_turn(self):
        self.combo, self.times, self.less, self.go, self.tried, self.changed, self.picks, self.reads = None, {}, 0, [], {}, 0, 0, 0
        self.thrown, self.hopes = 0, None
        self.coin = None    # (glass, what was in it) after Heaven or Hell
        self.picking, self.seen = False, {}

    # ---- starting
    def find(self, name):
        for w in self.pc.windows():
            if playany.plain_name(w["title"]).startswith(NAMES) and self.is_game(w):
                self.take(w, self.name)
                return True
        return super().find(name)

    def open(self):
        if not eyes.here():
            self.ui.step("Learning to read the screen")
            self.speak("Give me a minute or two, I'm getting my reading glasses. That's only this once.", True)
            wrong = eyes.install(lambda: bool(self.halted) or self.task.stop_flag.is_set())
            self.check()
            if wrong:
                self.note(f"can't install the reader: {wrong}")
                raise playany.Quit("I couldn't install the part that reads the screen, and I need it for this game. Check your internet and tell me again.")
        super().open()
        odds()
        was = self.memory.get("turn") or {}    # the glasses from before a pause
        self.combo, self.times = was.get("combo"), {int(k): v for k, v in was.get("times", {}).items()}

    # ---- seeing and clicking
    def look(self):
        self.pic = eyes.pixels(self.shot())
        self.words = eyes.read(self.pic)

    def place(self, x, y):
        """A place in the game's 16:9 layout, for a window with another shape."""
        k = 16 / 9 / (self.area[2] / self.area[3])
        return min(.999, max(0, .5 + (x - .5) * k)), y

    def has(self, *parts, y=(0, 1), x=(0, 1), whole=False):
        for part in parts:
            for w in self.words:
                f = flat(w[0])
                if (f == part or not whole and part in f) and y[0] <= w[2] <= y[1] and x[0] <= w[1] <= x[1]:
                    return w
        return None

    def tap(self, spot, what="", wait=.3):
        self.act({"do": "click", "target": what or "a spot", "x": spot[0], "y": spot[1], "x2": 0, "y2": 0, "key": "", "seconds": 0})
        if what:
            self.note(f"clicks {what} at {spot[0]:.3f}, {spot[1]:.3f}")
        self.pause(wait)

    def press_word(self, *parts, wait=.8, **k):
        w = self.has(*parts, **k)
        if w:
            self.tap(w[1:3], w[0], wait)
        return bool(w)

    def key(self, key, wait=.3):
        self.in_front()
        self.moves += 1
        self.hold(key, .09)
        self.pause(wait)

    def number_at(self, x, y, w=.027, h=.032):
        n = eyes.number(self.pic, (x - w, y - h, x + w, y + h))
        return n if n is not None and n < 1000 else None

    def board(self):
        """Reads the board: how much both have drunk, and their limits. The words FEMME and YOU show where it hangs now."""
        a, b = self.has("FEMME", "FAM", whole=True, x=(.55, .95), y=(.1, .6)), self.has("YOU", "VOU", "Y0U", whole=True, x=(.6, .99), y=(.1, .6))
        if b and not a:    # one of the two words is enough
            a = ("FEMME", b[1] - .0575, b[2] + .004, 0, 0)
        elif a and not b:
            b = ("YOU", a[1] + .0575, a[2] - .004, 0, 0)
        if not a or not b or not .035 < b[1] - a[1] < .09:
            return False
        k = (b[1] - a[1]) / .0575
        got = [self.number_at(x, y + d * k, .026 * k, r * k) for x, y in ((a[1], a[2]), (b[1], b[2] + .004)) for d, r in ((.0475, .036), (.118, .024))]
        f, F, m, M = got
        old_her, old_me = self.her, self.me
        if f is not None and F and f <= F + 90:
            self.her = (f, F)
        if m is not None and M and M < 80 and m <= M + 60:
            self.me = (m, M)
        if (self.her, self.me) != (old_her, old_me):
            self.note(f"board: Femme {self.her}, me {self.me}")
        return None not in got

    def purse(self):
        w = next((w for w in self.words if w[1] < .2 and .25 < w[2] < .48 and re.fullmatch(r"\d{1,5}", w[0])), None)
        self.coins = int(w[0]) if w else self.coins

    def room(self):
        """How much both can still drink."""
        (f, F), (m, M) = self.her or (0, 12), self.me or (0, 15)
        return max(1, M - m), max(1, F - f)

    def law(self):
        return {"rules": self.rules, "full": (self.her or (0, 12))[1]}

    def read_rules(self):
        """Femme's rules at the top left. She can have two at once."""
        found = rule_names(w[0] for w in self.words if w[1] < .35 and .02 < w[2] < .4)
        if not found and self.has("DECEPTION", x=(0, .35), y=(0, .25)):
            found = list(self.accepted)
        if "DEMONSDECREE" in found and self.memory.get("decree") == "hers":    # which way it goes stands in the rule's own text
            found[found.index("DEMONSDECREE")] = "DECREEHERS"
        if tuple(found) != self.rules:
            self.note(f"rules: {', '.join(found) or 'none'}")
        self.rules = tuple(found)
        self.tax = 100 * (3 if "TRIPLE" in found else 2 if "DOUBLE" in found else 1) if "TRICKTAX" in found else 0

    def cost(self, swap):
        """The price that stands below the word Change."""
        return next((int(w[0]) for w in self.words if swap and w[1] < .3 and 0 < w[2] - swap[2] < .12 and w[0].isdigit()), None)

    # ---- one step
    def turn(self):
        self.in_front()
        self.measure()
        self.look()
        step = self.where()
        if step != self.state:
            self.state, self.same_at = step, time.time()
            self.note(f"screen: {step}, reads {[w[0] for w in self.words][:14]}")
            self.picture(step)
        self.grabs = step == "explore"    # the game holds the mouse while he walks, so moving it can't pause him there
        self.lost_at = self.lost_at + 1 if step == "unknown" else 0
        if step == "unknown":
            if self.lost_at <= 5:
                return self.pause(.7)
            if self.lost_at % 3 == 0 and self.lost_at < 13:    # a scene that waits for a key
                return self.key("space", .6)
            return super().turn()
        self.ui.progress(f"{playany.NAME}: {self.line()[:60]}")
        getattr(self, "do_" + step)()

    def picture(self, name):
        try:
            img = self.shot()
            playany.FOLDER.mkdir(exist_ok=True)
            (img.scaledToWidth(1280) if img.width() > 1280 else img).save(str(playany.FOLDER / f"goddess {name}.jpg"), "JPG", 85)
        except OSError:
            pass

    def where(self):
        """Which screen is this? It goes by the words that are on it."""
        has = self.has
        if has("NEWGAME") and has("QUITGAME", "SETTINGS", "DELETESAVE", "CONTINUE"):
            return "menu"
        if has("SWALLOW", y=(.6, .95)):
            return "soul"
        if has("CHALLENGEFEM", "CHALLENGEMM"):
            return "talk"
        if has("RULECHANGE") or has("ACCEPT", whole=True) and has("CHANGE"):
            return "rule"
        if has("CHALLENGEBONUS", "BASESCORE") or has("CHANGE", whole=True, x=(0, .35)) and has("LOCKIN", "TAKEASHOT", x=(.65, 1)):
            return "bottles"
        if has("HANDSIZE", "LIMITEXCEEDED"):
            return "discard"
        if has("STRAIGHT", whole=True) and has("STRONG", whole=True):
            return "difficulty"
        if has("TAKEASHOT", "PICKASHOT", x=(.65, 1), y=(.6, 1)):
            return "cards"
        if has("PERDITION", "GAMEOVER"):
            return "over"
        if has("SENSETHEPRESENCE"):
            return "explore"
        if has("SKIP", whole=True, y=(.8, 1), x=(.75, 1)):
            return "skip"
        if has("RESUME", whole=True):
            return "paused"
        if has("OVERWRIT", "PROGRESSWILL", "SAVEDATAWILL", "STARTOVER") and has("YES", "OK", whole=True):
            return "wipe"
        if has("FEMME", "FAM", whole=True, x=(.55, .95), y=(.1, .6)) or has("YOU", "VOU", "Y0U", whole=True, x=(.6, .99), y=(.1, .6)):
            return "pick" if self.picking and len(glasses(self.pic)) == 3 else "watch"
        if self.picking and len(glasses(self.pic)) == 3:
            return "pick"
        if has("BACK", whole=True, y=(.8, 1), x=(.6, 1)):
            return "back"
        if any(w[2] < .14 and .2 < w[1] < .8 and len(w[0]) > 2 for w in self.words):
            return "speech"
        if self.match_over or self.walk_at:
            return "explore"
        return "unknown"

    def line(self):
        """How it stands, in words."""
        if not self.her or not self.me:
            return "getting started"
        return f"Femme has {self.her[0]} of {self.her[1]}, I have {self.me[0]} of {self.me[1]}"

    def status(self):
        score = f" I've won {self.wins} and lost {self.losses}." if self.wins or self.losses else ""
        return f"I'm playing Drunken Goddess Reflux: {self.line()}.{score}"

    # ---- the menus
    def do_menu(self):
        if not self.may_use_saves():
            raise playany.Quit("Okay, then I won't start a game.")
        self.begun = False
        self.tried["menu"] = self.tried.get("menu", 0) + 1
        go = self.has("CONTINUE", whole=True)
        if go and self.tried["menu"] < 3:
            self.tap(go[1:3], "Continue", 2)
        else:
            self.press_word("NEWGAME", wait=2)

    def do_wipe(self):
        """A new game over an old one. He never decides that himself."""
        if self.allow("The game says that a new game replaces the old one. Start a new one?"):
            self.press_word("YES", "OK", whole=True, wait=1.5)
        else:
            self.press_word("NO", "CANCEL", whole=True, wait=1)

    def do_difficulty(self):
        self.press_word("STRAIGHT", whole=True, wait=1.2)

    def do_paused(self):
        self.press_word("RESUME", whole=True)

    def do_skip(self):
        self.press_word("SKIP", whole=True, wait=1.2)

    def do_back(self):
        """A card or the list of drinks is open and he has no plan for it."""
        if self.go and len(glasses(self.pic)) == 3:
            return self.do_pick()
        self.press_word("BACK", whole=True, y=(.8, 1))

    def do_speech(self):
        """Somebody talks. Space goes on, and if not, a click where nothing is."""
        self.tried["speech"] = self.tried.get("speech", 0) + 1
        if self.tried["speech"] % 3:
            self.key("space", .5)
        else:
            self.tap((.03, .97), "", .5)

    def do_watch(self):
        """The two are drinking, or she is talking."""
        if self.board() and not self.match_over:
            (f, F), (m, M) = self.her, self.me
            F += 10 if "LASTCALL" in self.rules else 0
            if f >= F or m >= M:
                self.finish("won" if f >= F and m < M else "lost" if m >= M and f < F else "draw")
        waited = time.time() - self.same_at
        if waited > 100:
            self.same_at = time.time() - 40
            return super().turn()
        if waited > 6 and any(w[2] < .14 and .2 < w[1] < .8 for w in self.words):
            return self.do_speech()
        self.pause(.5)

    def finish(self, how):
        """One match is over."""
        self.match_over = how
        self.memory["turn"] = {}
        about = self.line()
        self.new_turn()
        if how == "draw":
            self.note(f"draw: {about}")
            self.match_over = ""
            return
        over = self.her[0] - self.her[1] >= 10
        self.ended(how, about + (". She puked with an Overkill." if how == "won" and over else ""))
        self.walk_at, self.walks, self.bought, self.near = 0.0, 0, 0, 0

    def do_over(self):
        if not self.match_over:
            self.finish("lost")
        self.key("space", .8)

    # ---- the drinks
    def do_bottles(self):
        if not self.begun or self.match_over or self.picking or self.picks:
            self.begun, self.match_over, self.walk_at = True, "", 0.0
            self.new_turn()
        if self.board():
            self.learn()
        self.purse()
        self.read_rules()
        self.level = next((int(x[1]) for w in self.words if (x := re.search(r"LEVEL(\d)", flat(w[0]))) and w[2] < .35), self.level)
        w = next((re.search(r"SCORE:?(-?\d+)", w[0].upper().replace(" ", "")) for w in self.words if "SCORE" in w[0].upper().replace(" ", "")), None)
        total = int(w[1]) if w else None
        factor, pool = 3 if "TRIPLE" in self.rules else 2 if "DOUBLE" in self.rules else 1, drinks(self.rules, (self.her or (0, 12))[0])
        read = [sign(self.pic, *self.place(x, .287)) for x in (.443, .507, .566)]
        read = [v if isinstance(v, int) and -9 <= v <= 60 else None for v in read]
        combo = solve(total, read, factor, pool if self.rules else ())
        self.reads += 1
        if combo is None and self.reads < 5:
            return self.pause(.5)
        self.reads = 0
        self.note(f"bottles: reads {read}, sum {total}, so {combo}. {self.line()}, rules {self.rules or 'none'}")
        self.combo = combo or [1, 5, 5]
        m, h = self.room()
        now, average = worth(self.combo, m, h, **self.law()), usual(m, h, drunk=(self.her or (0, 12))[0], **self.law())
        swap = self.has("CHANGE", whole=True, x=(0, .35))
        price = self.cost(swap)
        gain = .012 if price == 0 else .1 if price is not None and self.coins and self.coins > price * 4 + 50 else 9
        if swap and self.changed < 4 and average > now + gain:
            self.changed += 1
            self.note(f"changes the bottles: {now:.0%} now, {average:.0%} on average, for {price}")
            return self.tap(swap[1:3], "Change", 1.3)
        self.seen, self.times, self.less = {}, {}, 0
        self.memory["turn"] = {"combo": self.combo, "times": {}}
        self.save()
        self.press_word("LOCKIN", "TAKEASHOT", x=(.6, 1), wait=1.5)

    def do_rule(self):
        """Femme wants another rule. He works out how he would do with it and with an average one, and pays for another if that is worth the coins."""
        self.purse()
        yes, swap = self.has("ACCEPT", whole=True), self.has("CHANGE", whole=True, x=(0, .45))
        n = self.tried["rule"] = self.tried.get("rule", 0) + 1
        if not yes and not swap and n < 6:    # it's still moving in
            return self.pause(.5)
        says = " ".join(w[0] for w in self.words if .55 < w[2] < .95 and .24 < w[1] < .76)[:260]
        names, text = rule_names(w[0] for w in self.words if .24 < w[1] < .76 and w[2] > .4), flat(says)
        if "DEMONSDECREE" in names and "INTOXICATION" in text:
            self.memory["decree"] = "his" if re.search(r"YOUDRINK|YOUDRANK|YOUCONSUME|YOURDRINK|YOURGLASS", text) else "hers" if re.search(r"SHEDRINK|SHEDRANK|SHECONSUME|FEMMEDRINK|HERDRINK|HERGLASS", text) else self.memory.get("decree", "his")
        self.only = next((v for k, v in CARDS.items() if k in text), "") if "LIMIT" in names else ""
        price = self.cost(swap)
        if price is None:
            price = sum(RULES[k][1] for k in names)
        coins, now, average = self.coins or 0, 0, 0
        if names and self.me and self.her:
            known = [("DECREEHERS" if k == "DEMONSDECREE" and self.memory.get("decree") == "hers" else k) for k in names]
            now, average = judge(known, self.me, self.her, coins, self.level)
        self.note(f"rule: {names or 'unknown'}, {says!r}, {now:.0%} with it, {average:.0%} with another, change costs {price}, coins {coins}, level {self.level}")
        if swap and names and coins >= price and self.changed_rules < 3 and (average - now > .03 + .2 * price / max(1, coins) or now < average * .3 and coins >= price * 2):    # the second part is for matches that look bad anyway
            self.changed_rules += 1
            self.chat(f"Femme wanted a new rule, {' and '.join(k.title() for k in names)}, and you paid {price} coins for another one")
            return self.tap(swap[1:3], "Change", 1.5)
        self.accepted, self.changed_rules, self.tried["rule"] = tuple(names), 0, 0
        self.chat(f"Femme changes the rules: {says}. {self.line()}")
        if not self.press_word("ACCEPT", whole=True, wait=1.2):    # some rules only wait for a click on her finger
            self.tap(self.place(.9, .9), "the hand on the right", 1)

    # ---- the cards
    def watch_glasses(self):
        """Which glasses can he see into? It only believes numbers that were on the bottles."""
        row = glasses(self.pic)
        spots = row if len(row) == 3 else [self.place(x, TABLE) for x in SLOTS]
        factor = 3 if "TRIPLE" in self.rules else 2 if "DOUBLE" in self.rules else 1
        can = {v * self.times.get(i, 1) for v in self.combo or [] for i in range(3)} | {-3 * factor, 9 * factor}
        for i, (x, y) in enumerate(spots):
            for d in (.119, .13):
                v = sign(self.pic, x, y - d)
                if isinstance(v, int) and v in can:
                    self.seen[i] = v // self.times.get(i, 1)
                    break
        if self.coin and self.coin[0] in self.seen:    # the coin fell, so there's another drink on the table now
            i, was = self.coin
            if was in self.combo:
                self.combo[self.combo.index(was)] = self.seen[i]
            self.coin = None
        return spots

    def lean(self):
        """How often Femme takes the stronger one of two glasses. It starts at one half and moves with what he has seen her do."""
        weak, strong = self.memory.get("femme takes", (0, 0))
        return (strong + 10) / (weak + strong + 20)

    def plan(self):
        (f, F), (m, M) = self.her or (0, 12), self.me or (0, 15)
        tax = .04 + 8 / max(100, self.coins or 0) if self.tax else 0    # with Trick Tax a card has to be worth its coins
        return Plan(M, self.rules, F, self.lean(), tax)

    def learn(self):
        """Compares the board with what he expected from the last round."""
        was, self.guess = self.guess, None
        if not was or not self.her or not self.me or self.her[1] != was["her"][1] or self.me[1] != was["me"][1]:
            return
        drank, hers, g = self.me[0] - was["me"][0], self.her[0] - was["her"][0], was["glass"]
        pairs = {tuple(sorted(w[i] for i in range(3) if i != g)) for _, w in was["world"] if (max(0, w[g] - was["less"]) if w[g] > 0 else w[g]) == drank}
        if not any(hers in p for p in pairs):
            return self.note(f"not what he expected: he drank {drank} and she drank {hers}, glasses {was['world']}")
        if len(pairs) == 1 and len(set(pair := next(iter(pairs)))) == 2:
            count = list(self.memory.get("femme takes", (0, 0)))
            count[pair.index(hers)] += 1
            self.memory["femme takes"] = count
            self.save()
            self.note(f"Femme took {hers} of {pair}, so far the weaker one {count[0]} times and the stronger one {count[1]} times")

    def hand(self):
        """Moves over his cards and reads what the game says about each: [(card, level, how drunk he has to be, x)]."""
        out, last, was = [], "", None
        for i in range(9):
            x, y = self.place(.14 + i * .07, .93)
            self.to((x, y))
            self.pause(.16)
            pic, spot = eyes.pixels(self.shot()), (*self.place(.25, .79), *self.place(.76, .985))
            H, W = pic.shape[:2]
            part = pic[int(spot[1] * H):int(spot[3] * H):4, int(spot[0] * W):int(spot[2] * W):4].astype("int16")
            if was is not None and (abs(part - was).max(axis=2) > 40).mean() < .004:    # still the same card
                continue
            was = part
            words = eyes.read(pic, spot)
            text = flat(" ".join(w[0] for w in words))
            card = next((v for k, v in {"BADBUZZ": "buzz", "DEMONSLIVER": "liver", **CARDS}.items() if k in text), "")
            need, level = re.search(r"INTOXICATION(\d+)", text), re.search(r"LV(\d|MAX)", text)
            if card and (card, text) != last:
                out.append((card, 4 if level and level[1] == "MAX" else int(level[1]) if level else 1, int(need[1]) if need else 1, x))
            last = (card, text) if card else last
        return out

    def do_cards(self):
        if self.combo is None:    # he comes back from a pause
            self.combo = [1, 5, 5]
        self.board()
        spots = self.watch_glasses()
        if self.hopes is not None and self.hopes not in self.seen:    # Check showed him nothing. After the third time he stops trying in this turn
            self.note("Check showed nothing")
            self.tried["check"] = self.tried.get("check", 0) + 1
        self.hopes = None
        m, h = self.room()
        drunk, thinker = (self.me or (1, 15))[0], self.plan()
        world = believe(self.combo, self.seen, self.times)
        (chance, on), what = thinker.take(world, m, h, self.less), None
        if (drunk > 0 or "HANGOVER" in self.rules) and chance < .999:
            hand = self.hand()
            self.less = sum(c[1] * {"liver": 1, "buzz": -1}.get(c[0], 0) for c in hand)    # these two count for every glass while he holds them
            cards = [((c[0], c[1], self.needs(c)), c[3]) for c in hand if self.may(c, drunk)]
            base = thinker.take(world, m, h, self.less)[0]
            chance, move, on = thinker.think(world, m, h, self.less, tuple(sorted(c for c, _ in cards if c[0] != "reset")), drunk)
            what = None if move == "take" else move
            if not what and not self.tax and chance < .35:    # his cards don't help, so he takes others
                what = next((c for c, _ in cards if c[0] == "reset"), None)
                on = [] if what else on
            self.note(f"cards: {[(c[0], c[1]) for c in hand]}, sees {self.seen} of {self.combo}, {base:.1%} without a card, {chance:.1%} with {LINES[what[0]] if what else 'none'}, minus {self.less} a glass")
            if what:
                return self.play_card((chance, what[0], what[1], on, next(x for c, x in cards if c == what)), spots)
        self.go, self.picking = list(on), True
        self.expect(world, on)
        self.note(f"takes glass {[i + 1 for i in on]}, {chance:.0%} to win")
        self.press_word("TAKEASHOT", "PICKASHOT", x=(.65, 1), y=(.6, 1), wait=1)

    def expect(self, world, on):
        """Remembers what should happen now. Only in a plain turn, because rules and special cards change what they drink."""
        self.guess = {"her": self.her, "me": self.me, "world": world, "glass": on[0], "less": self.less} if self.her and self.me and len(on) == 1 and not self.rules else None

    def needs(self, c):
        """How drunk he has to be for a card. With Brain Fog the card still shows the number without the fog."""
        card, level, need, _ = c
        return need + 20 * ("BRAINFOG" in self.rules and need == NEEDS.get(card, -1) + 12 * (level - 1))

    def may(self, c, drunk):
        """Can he play this card now? The rules count too."""
        card = c[0]
        if card in ("buzz", "liver") or self.tried.get(card, 0) >= (6 if card in ("check", "dope") else 2):
            return False
        return self.needs(c) <= drunk and (not self.only or "LIMIT" not in self.rules or card == self.only) and (not self.tax or (self.coins or 0) >= self.tax)

    def play_card(self, plan, spots):
        chance, card, level, on, x = plan
        self.tried[card] = self.tried.get(card, 0) + 1
        self.note(f"plays {LINES[card]} level {level} for {chance:.0%}")
        self.tap((x, self.place(x, .93)[1]), LINES[card], .8)
        ends, self.guess = card in ENDS or card == "kiss", None
        if ends or on:
            self.look()
            if ends and self.where() == "cards":    # nothing happened, so one of Femme's rules forbids this card
                self.note(f"{LINES[card]} can't be played now")
                self.tried[card] = 99
                return
        if self.tax:
            self.coins = max(0, (self.coins or 0) - self.tax)
        if ends:
            self.go, self.picking = list(on), True
        elif on:    # it asks for a glass
            on = on[0]
            row = glasses(self.pic)
            spot = (row if len(row) == 3 else spots)[on]
            self.tap(spot, f"glass {on + 1}", 1.6)
            self.hopes = on if card == "check" else None
            if card == "bless":
                self.times[on] = self.times.get(on, 1) * (level + 1)
            elif card == "coin":
                self.coin = on, self.seen.pop(on, None)
                self.times.pop(on, None)
        self.memory["turn"] = {"combo": self.combo, "times": self.times}
        self.save()
        if card != "check":
            self.chat(f"you played the card {LINES[card]} against Femme, the demon behind the bar. {self.line()}")
        self.pause(.8)

    def value_of(self, c, same):
        """How much he wants to keep a card. same: how many of this kind he has besides it."""
        card, level, need, _ = c
        good = {"buzz": -9, "reset": 1, "coin": 2, "cool": 4, "dope": 4, "fist": 3, "smash": 6, "bless": 5, "bell": 7, "kiss": 7, "check": 8, "liver": 9}[card] + level * .3
        drunk, limit = self.me or (0, 15)
        if card == "cool" and drunk < 8:
            good -= 2
        if need >= limit:    # he would lose before he is drunk enough for it
            good -= 6
        return good - same * (1.5 if card == "check" else 3)

    def do_discard(self):
        """Too many cards: the ones that help least now go, and each brings coins."""
        n = self.tried["discard"] = self.tried.get("discard", 0) + 1
        cards = self.hand()
        if cards and n < 8:
            c = min(cards, key=lambda c: self.value_of(c, sum(o[0] == c[0] for o in cards) - 1) + 20 * (n > 1 and abs(c[3] - self.thrown) < .02))    # not the same place twice, a second click could take it back
            self.thrown = c[3]
            self.note(f"throws away {LINES[c[0]]} level {c[1]}, has {[(o[0], o[1]) for o in cards]}")
            self.tap((c[3], self.place(c[3], .93)[1]), "discard " + LINES[c[0]], .7)
        self.look()
        if self.where() == "discard" and not self.press_word("DISCARD", "CONFIRM", "OK", whole=True, wait=.8) and (not cards or n >= 8):
            super().turn()

    def do_pick(self):
        """Takes the glass, or two of them."""
        row = glasses(self.pic)
        if len(row) != 3:
            return self.pause(.4)
        if not self.go:
            self.go = self.plan().take(believe(self.combo or [1, 5, 5], self.seen, self.times), *self.room(), self.less)[1]
        for g in self.go:
            self.tap(row[g], f"glass {g + 1}", .7)
        self.picks += 1
        if self.picks == 1:
            self.chat(f"you take a shot, {self.line()}")
        if self.picks > 5:    # the glasses don't react
            self.picks, self.picking = 0, False
            return super().turn()
        self.pause(.8)

    # ---- between the matches
    def do_soul(self):
        self.purse()
        says = " ".join(w[0] for w in self.words if .55 < w[2] < .74)
        self.tried["soul"] = self.tried.get("soul", 0) + 1
        yes = self.has("SWALLOW", y=(.6, .95), x=(.6, 1))
        price = next((int(w[0]) for w in self.words if yes and w[1] > .8 and 0 < w[2] - yes[2] < .12 and w[0].isdigit()), 0)
        coins, text = self.coins or 0, flat(" ".join(w[0] for w in self.words if .5 < w[2] < .74))
        need = 250 if re.search("COINS|FREECHANGE|CHANGEFORFREE|LIKELY|CHANCEOF", text) and not re.search("MAXINTOX|HANDSIZE", text) else 0    # these are only nice to have. Room to drink, cards and levels help in every match
        rich = coins >= price + need
        self.note(f"soul: {says[:150]}, costs {price}, coins {self.coins}")
        self.walk_at = time.time()    # the search goes on from here
        if yes and rich and self.tried["soul"] < 4:
            self.bought += 1
            self.chat(f"you swallow a soul that Femme puked up. It says: {says[:120]}")
            return self.tap(yes[1:3], "Swallow", 1.5)
        self.near += 1
        if not self.press_word("DONTSWALLOW", "DONT", x=(0, .4), wait=1.2):
            self.key("esc", .8)

    def do_talk(self):
        self.walk_at, self.match_over = 0.0, ""
        self.new_turn()
        self.press_word("CHALLENGEFEM", "CHALLENGEMM", wait=1.5)

    def steer(self, dx, dy=0):
        """Looks around with the mouse."""
        for _ in range(8):
            with self.input:
                self.check()
                self.at = None
                self.pc.turn(dx / 8, dy / 8)
            time.sleep(.012)
        self.at = self.pc.cursor()

    def do_explore(self):
        """He may walk through the bar: first to a soul, if he can pay for it, and then back to Femme."""
        now = time.time()
        if not self.walk_at:
            self.walk_at, self.walks, self.near = now, 0, 0
            self.note("walks through the bar")
        self.walks += 1
        self.tried.pop("soul", None)
        if self.walks > 110:
            self.walk_at, self.walks = 0.0, 0
            raise playany.Quit("I can't find my way back to Femme. Sit down on the stool for me, then say \"go on\".")
        shop = self.walks < 45 and self.near == 0 and self.bought < 3 and (self.coins or 0) >= 50
        at = glow(self.pic, "soul" if shop else "femme")
        if not at:
            self.steer(330)
            if self.walks % 11 == 0:    # once around and nothing there, so he goes somewhere else
                self.hold("w", .8)
            return self.pause(.15)
        x, y, tall = at
        if abs(x - .5) > .06:
            return self.steer((x - .5) * 700, (y - .5) * 200 if abs(y - .5) > .2 else 0)
        if tall > .3 or self.walks % 4 == 0:
            self.key("e", .7)
        if tall < .6:
            self.hold("w", .45 if tall < .3 else .2)
        elif self.walks % 5 == 0:    # something is in the way
            self.hold(random.choice("ad"), .4)
