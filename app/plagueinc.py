"""Bebop plays Plague Inc: Evolved by himself, only by looking at the screen. No mod, and he reads nothing inside the game.
The rules, prices and places of the buttons are written down here, and eyes.py reads the words and numbers, so he doesn't have to guess. The local model picks the name, the country and the final symptom, and it talks.
Everything he doesn't know (a new window, another language) goes to the normal player in playany.py."""
import difflib
import heapq
import random
import re
import time

import btd6
import eyes
import playany

# ---- the upgrades: name, tab (t transmission, s symptoms, a abilities), place in the tab, price at the start, "+" if it can be bought from the start or else what it needs besides a neighbor, infectivity, severity, lethality
ALL = {
    "air_1": ("Air 1", "t", 40, 9, "+", 4, 0, 0),
    "air_2": ("Air 2", "t", 46, 14, "", 7, 0, 0),
    "bird_1": ("Bird 1", "t", 1, 12, "+", 3, 0, 0),
    "bird_2": ("Bird 2", "t", 7, 18, "bird_1", 6, 0, 0),
    "blood_1": ("Blood 1", "t", 28, 8, "+", 2, 0, 0),
    "blood_2": ("Blood 2", "t", 22, 13, "", 4, 0, 0),
    "insect_1": ("Insect 1", "t", 6, 9, "+", 4, 0, 0),
    "insect_2": ("Insect 2", "t", 11, 20, "", 8, 0, 0),
    "livestock_1": ("Livestock 1", "t", 24, 7, "+", 2, 0, 0),
    "livestock_2": ("Livestock 2", "t", 19, 12, "", 4, 0, 0),
    "extreme_zoonosis": ("Extreme Zoonosis", "t", 13, 22, "bird_2,livestock_2,rodent_2", 5, 0, 0),
    "extreme_bioaerosol": ("Extreme Bioaerosol", "t", 47, 16, "air_2,water_2", 5, 0, 0),
    "extreme_hematophagy": ("Extreme Hematophagy", "t", 16, 24, "insect_2,blood_2", 5, 0, 0),
    "rodent_1": ("Rodent 1", "t", 3, 10, "+", 3, 0, 0),
    "rodent_2": ("Rodent 2", "t", 8, 16, "rodent_1", 6, 0, 0),
    "water_1": ("Water 1", "t", 43, 9, "+", 4, 0, 0),
    "water_2": ("Water 2", "t", 48, 15, "", 8, 0, 0),
    "heat_resistance_1": ("Heat Resistance 1", "a", 3, 11, "+", 0, 0, 0),
    "heat_resistance_2": ("Heat Resistance 2", "a", 8, 22, "heat_resistance_1", 0, 0, 0),
    "cold_resistance_1": ("Cold Resistance 1", "a", 1, 7, "+", 0, 0, 0),
    "cold_resistance_2": ("Cold Resistance 2", "a", 7, 12, "cold_resistance_1", 0, 0, 0),
    "environmental_hardening": ("Environmental Hardening", "a", 13, 30, "cold_resistance_2,heat_resistance_2", 0, 0, 0),
    "drug_resistance_1": ("Drug Resistance 1", "a", 5, 11, "+", 0, 0, 0),
    "drug_resistance_2": ("Drug Resistance 2", "a", 10, 25, "", 0, 0, 0),
    "genetic_reshuffle_1": ("Genetic ReShuffle 1", "a", 16, 17, "", 0, 0, 0),
    "genetic_reshuffle_2": ("Genetic ReShuffle 2", "a", 22, 21, "genetic_reshuffle_1", 0, 0, 0),
    "genetic_reshuffle_3": ("Genetic ReShuffle 3", "a", 27, 25, "", 0, 0, 0),
    "genetic__hardening_1": ("Genetic Hardening 1", "a", 11, 7, "", 0, 0, 0),
    "genetic__hardening_2": ("Genetic Hardening 2", "a", 17, 22, "genetic__hardening_1", 0, 0, 0),
    "nausea": ("Nausea", "s", 1, 2, "+", 1, 1, 0),
    "insomnia": ("Insomnia", "s", 6, 2, "+", 0, 3, 0),
    "coughing": ("Coughing", "s", 23, 4, "+", 3, 1, 0),
    "cysts": ("Cysts", "s", 28, 2, "+", 2, 2, 0),
    "rash": ("Rash", "s", 45, 3, "+", 2, 1, 0),
    "anaemia": ("Anaemia", "s", 50, 2, "+", 1, 1, 0),
    "vomiting": ("Vomiting", "s", 7, 3, "", 3, 1, 0),
    "paranoia": ("Paranoia", "s", 11, 4, "", 0, 4, 0),
    "pneumonia": ("Pneumonia", "s", 18, 3, "", 3, 2, 0),
    "hyper_sensitivity": ("Hyper sensitivity", "s", 22, 2, "", 1, 2, 0),
    "sneezing": ("Sneezing", "s", 29, 5, "", 5, 1, 0),
    "abscesses": ("Abscesses", "s", 33, 2, "", 4, 4, 0),
    "sweating": ("Sweating", "s", 40, 3, "", 2, 1, 0),
    "haemophilia": ("Haemophilia", "s", 44, 3, "", 4, 3, 0),
    "diarrhoea": ("Diarrhoea", "s", 8, 6, "", 6, 4, 1),
    "seizures": ("Seizures", "s", 10, 4, "", 1, 7, 3),
    "pulmonary_oedema": ("Pulmonary Oedema", "s", 13, 7, "", 5, 4, 2),
    "inflammation": ("Inflammation", "s", 16, 5, "", 2, 2, 2),
    "pulmonary_fibrosis": ("Pulmonary Fibrosis", "s", 19, 6, "", 3, 3, 2),
    "paralysis": ("Paralysis", "s", 21, 10, "", 1, 5, 1),
    "immune_suppression": ("Immune Suppression", "s", 30, 12, "", 2, 6, 4),
    "systemic_infection": ("Systemic Infection", "s", 32, 17, "", 6, 7, 6),
    "fever": ("Fever", "s", 35, 9, "", 4, 3, 3),
    "tumours": ("Tumours", "s", 38, 11, "", 2, 0, 4),
    "skin_lesions": ("Skin Lesions", "s", 41, 8, "", 11, 4, 0),
    "internal_haemorrhaging": ("Internal Haemorrhaging", "s", 43, 12, "", 0, 9, 7),
    "dysentery": ("Dysentery", "s", 3, 19, "", 8, 15, 8),
    "insanity": ("Insanity", "s", 4, 18, "", 6, 15, 0),
    "total_organ_failure": ("Total Organ Failure", "s", 25, 28, "", 0, 20, 25),
    "coma": ("Coma", "s", 26, 21, "", 0, 15, 2),
    "necrosis": ("Necrosis", "s", 47, 27, "", 10, 20, 13),
    "hemorrhagic_shock": ("Hemorrhagic Shock", "s", 48, 23, "", 0, 15, 15),
}
OWN = {
    "Bacteria": {
        "bacterial_resilience_1": ("Bacterial Resilience 1", "a", 36, 6, "+", 0, 0, 0),
        "bacterial_resilience_2": ("Bacterial Resilience 2", "a", 41, 7, "", 0, 0, 0),
        "bacterial_resilience_3": ("Bacterial Resilience 3", "a", 47, 9, "", 0, 0, 0),
    },
    "Virus": {
        "viral_instability_1": ("Viral Instability 1", "a", 36, 5, "+", 0, 0, 0),
        "viral_instability_2": ("Viral Instability 2", "a", 41, 5, "", 0, 0, 0),
        "viral_instability_3": ("Viral Instability 3", "a", 46, 6, "", 0, 0, 0),
    },
    "Fungus": {
        "air_1": ("Air 1", "t", 40, 8, "+", 4, 0, 0),
        "air_2": ("Air 2", "t", 46, 12, "", 7, 0, 0),
        "bird_1": ("Bird 1", "t", 1, 7, "+", 3, 0, 0),
        "bird_2": ("Bird 2", "t", 7, 7, "bird_1", 6, 0, 0),
        "extreme_zoonosis": ("Extreme Zoonosis", "t", 13, 17, "bird_2,livestock_2,rodent_2", 5, 0, 0),
        "extreme_bioaerosol": ("Extreme Bioaerosol", "t", 47, 12, "air_2,water_2", 5, 0, 0),
        "water_1": ("Water 1", "t", 43, 7, "+", 4, 0, 0),
        "water_2": ("Water 2", "t", 48, 12, "", 8, 0, 0),
        "spore_burst_1": ("Spore Burst", "a", 36, 1, "+", 1, 0, 0),
        "spore_burst_2": ("Spore Burst", "a", 30, 1, "spore_burst_1", 1, 0, 0),
        "spore_burst_3": ("Spore Burst", "a", 29, 1, "spore_burst_2", 1, 0, 0),
        "spore_burst_4": ("Spore Burst", "a", 34, 1, "spore_burst_3", 1, 0, 0),
        "spore_burst_5": ("Spore Burst", "a", 40, 1, "spore_burst_4", 1, 0, 0),
        "spore_burst_6": ("Spore Burst", "a", 41, 1, "spore_burst_5", 1, 0, 0),
        "spore_eruption": ("Spore Eruption", "a", 35, 2, "spore_burst_6", 2, 0, 0),
        "spore_burst_1_": ("Spore Burst", "a", 48, 1, "+", 1, 0, 0),
        "spore_burst_2_": ("Spore Burst", "a", 54, 1, "spore_burst_1_", 1, 0, 0),
        "spore_burst_3_": ("Spore Burst", "a", 55, 1, "spore_burst_2_", 1, 0, 0),
        "spore_burst_4_": ("Spore Burst", "a", 50, 1, "spore_burst_3_", 1, 0, 0),
        "spore_burst_5_": ("Spore Burst", "a", 44, 1, "spore_burst_4_", 1, 0, 0),
        "spore_burst_6_": ("Spore Burst", "a", 43, 1, "spore_burst_5_", 1, 0, 0),
        "spore_eruption_": ("Spore Eruption", "a", 49, 2, "spore_burst_6_", 2, 0, 0),
        "spore_hardening": ("Spore Hardening", "a", 42, 5, "spore_eruption,spore_eruption_", 3, 0, 0),
    },
}
SPREAD = {    # what he buys while nobody should notice him, in this order
    "Bacteria": ["water_1", "air_1", "drug_resistance_1", "water_2", "air_2", "cold_resistance_1", "extreme_bioaerosol", "heat_resistance_1", "bacterial_resilience_1", "bacterial_resilience_2", "bacterial_resilience_3", "cold_resistance_2", "drug_resistance_2"],
    "Virus": ["air_1", "water_1", "drug_resistance_1", "cold_resistance_1", "water_2", "air_2", "extreme_bioaerosol", "heat_resistance_1", "cold_resistance_2", "drug_resistance_2"],
    "Fungus": ["spore_burst_1", "water_1", "air_1", "drug_resistance_1", "spore_burst_2", "cold_resistance_1", "water_2", "spore_burst_3", "spore_burst_4", "air_2", "extreme_bioaerosol", "heat_resistance_1", "spore_burst_5", "spore_burst_6", "spore_eruption", "cold_resistance_2", "drug_resistance_2"],
}
MORE = ["bird_1", "bird_2", "insect_1", "rodent_1", "rodent_2", "livestock_1", "blood_1", "insect_2", "heat_resistance_2", "livestock_2"]    # when a few countries still have nobody infected
SLOWER = ["genetic__hardening_1", "genetic__hardening_2", "genetic_reshuffle_1", "genetic_reshuffle_2", "genetic_reshuffle_3"]    # against the cure
PLAGUES, LEVELS = ["Bacteria", "Virus", "Fungus"], ["Casual", "Normal", "Brutal"]
LANDS = {"China": (.775, .475), "India": (.703, .530), "Saudi Arabia": (.613, .505), "Egypt": (.565, .530), "Brazil": (.318, .610), "South Africa": (.550, .770), "Russia": (.700, .260), "USA": (.195, .390)}    # where they are when the whole map can be seen
STARTS = ["China", "India", "Saudi Arabia", "Egypt"]    # many people, or a harbor and an airport, and next to many others

# ---- places on the screen, from 0 to 1. The game keeps them at the same place at 16:9, and place() moves them for other shapes
OCEAN = (.400, .780)
TABS = {"t": (.803, .087), "s": (.876, .087), "a": (.949, .087)}
EXIT, EVOLVE, OK, NAME_BOX, REST = (.983, .034), (.622, .885), (.727, .560), (.508, .261), (.960, .560)
DNA, CURE, LEFT, RIGHT, PRICE = (.031, .962, .140, .990), (.879, .962, .940, .990), (.4025, .917, .495, .949), (.507, .917, .610, .949), (.5805, .790, .650, .822)
POINTS = (.0585, .955, .112, .995)    # the same points in the upgrade screen, where "DNA" stands in front of the number. With the box of the map he couldn't read them there
TITLE, WHAT, BUTTON = (.380, .845, .620, .882), (0, .700, .460, .765), (.550, .860, .700, .912)


def table(plague):
    """Every upgrade of one plague."""
    return {**ALL, **OWN.get(plague, {})}


def hexagon(place):
    """The middle of a hexagon in the upgrade screen. The game numbers them from top to bottom, six in one column and five in the next."""
    n = place - 1 + (place - 1) // 11
    return (960 - 646 + 81.5 * (n // 6)) / 1920, (540 - 360 + 94 * (n % 6) + 47 * (n // 6 % 2)) / 1080


def beside(place):
    """The places that touch this one."""
    n = place - 1 + (place - 1) // 11
    col, row = divmod(n, 6)
    out = []
    for c, r in ((col, row - 1), (col, row + 1), *((col + d, row + e) for d in (-1, 1) for e in ((-1, 0) if col % 2 == 0 else (0, 1)))):
        if 0 <= c <= 9 and 0 <= r < (6 if c % 2 == 0 else 5):
            k = c * 6 + r
            out.append(k - k // 12 + 1)
    return out


def can(key, own, techs):
    """Can it be bought now, if there are enough points?"""
    name, tab, place, price, needs, *_ = techs[key]
    if needs == "+":
        return True
    if needs and not all(k in own for k in needs.split(",")):
        return False
    return any(techs[k][1] == tab and techs[k][2] in beside(place) for k in own if k in techs)


def way(goal, own, techs, prices=None):
    """The cheapest list of upgrades that ends with this one."""
    prices = prices or {}
    tab, need = techs[goal][1], techs[goal][4]
    own, first = set(own), []
    if need not in ("", "+"):    # what it needs comes first, each with its own way there
        for k in need.split(","):
            for x in way(k, own, techs, prices):
                first.append(x)
                own.add(x)
    if goal in own or can(goal, own, techs):
        return first + ([] if goal in own else [goal])
    row = {k: v for k, v in techs.items() if v[1] == tab and k not in own}
    best, heap = {}, []
    for k in row:
        if can(k, own, techs):
            heapq.heappush(heap, (prices.get(k, row[k][3]), k, (k,)))
    while heap:
        cost, k, path = heapq.heappop(heap)
        if k in best:
            continue
        best[k] = path
        if k == goal:
            return first + list(path)
        for j in row:
            if j not in best and row[j][2] in beside(row[k][2]) and all(x in own or x in path for x in row[j][4].split(",") if x not in ("", "+")):
                heapq.heappush(heap, (cost + prices.get(j, row[j][3]), j, path + (j,)))
    return first + [goal]


def deadly(own, techs, prices=None):
    """The best ways to become deadly now: [(lethality for each point, the symptom, the way there)]."""
    prices, out = prices or {}, []
    for k, v in techs.items():
        if v[1] == "s" and v[7] > 1 and k not in own:
            path = way(k, own, techs, prices)
            out.append((sum(techs[x][7] for x in path) / max(1, sum(prices.get(x, techs[x][3]) for x in path)), k, path))
    return sorted(out, reverse=True)


def bubbles(pic):
    """The round bubbles on the map: [(x, y, size, "red" or "blue")]. They have a light rim and a red, orange or blue inside. The start pin of a country looks the same, only larger."""
    import cv2
    import numpy as np
    H, W = pic.shape[:2]
    k = 720 / H
    small = cv2.resize(pic, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if abs(k - 1) > .02 else pic
    h, w = small.shape[:2]
    hsv, gray = cv2.cvtColor(small, cv2.COLOR_BGR2HSV), cv2.medianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), 3)
    around, found = np.linspace(0, 2 * np.pi, 48, endpoint=False), []
    for low, high in ((14, 30), (30, 66)):
        circles = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, 1.2, 20, param1=120, param2=26, minRadius=low, maxRadius=high)
        for x, y, r in np.reshape(circles, (-1, 3)) if circles is not None else []:
            if not .08 < y / h < .97 or y / h > .83 and (x / w < .16 or .28 < x / w < .72 or x / w > .84):    # the game's own bars
                continue
            rim = 0
            for f in (.9, .96, 1, 1.05):
                p = hsv[np.clip((y + f * r * np.sin(around)).round().astype(int), 0, h - 1), np.clip((x + f * r * np.cos(around)).round().astype(int), 0, w - 1)]
                rim = max(rim, float(((p[:, 1] < 75) & (p[:, 2] > 120)).mean()))
            if rim < .5:
                continue
            y0, y1, x0, x1 = max(0, int(y - r * .7)), int(y + r * .7), max(0, int(x - r * .7)), int(x + r * .7)
            q = hsv[y0:y1, x0:x1].reshape(-1, 3).astype(int)
            strong = (q[:, 1] > 150) & (q[:, 2] > 60)
            red, blue = float((((q[:, 0] < 28) | (q[:, 0] > 168)) & strong).mean()), float(((q[:, 0] > 85) & (q[:, 0] < 125) & strong & (q[:, 2] > 110)).mean())
            if red > .2 or blue > .3 and rim > .72:
                found.append((rim, float(x / w), float(y / h), float(r / h), "red" if red > .2 else "blue"))
    out = []
    for rim, x, y, r, color in sorted(found, reverse=True):
        if all(abs(x - a) * w / h > .04 or abs(y - b) > .04 for a, b, *_ in out):
            out.append((x, y, r, color))
    return out


def flat(words):
    return re.sub(r"[^A-Z0-9]", "", words.upper())


class Plague(playany.Screen):
    def __init__(self, task):
        super().__init__(task)
        self.name = "Plague Inc Evolved"
        self.blind, self.pic, self.words, self.lost_at = False, None, [], 0
        self.fresh()

    def fresh(self):
        """Forgets the last game."""
        self.own, self.gone, self.prices, self.shut_out = set(), set(), {}, {}
        self.total, self.infected, self.dead_people, self.cure, self.points = 0, None, None, 0, 0
        self.odd_dna = None    # a number of points that seemed wrong, until it is read again
        self.killing, self.goal, self.wanted = False, "", []
        self.world_at, self.symptoms_at, self.bought_at, self.day, self.day_at = 0.0, time.time(), 0.0, "", time.time()
        self.told, self.tries, self.healthy_was, self.healthy_at = set(), 0, None, time.time()
        self.counted = False    # is the end of this game in his memory already

    def keep_game(self):
        """Writes down where he is, so he can go on after a pause."""
        self.memory["game"] = {"ideas": self.ideas, "own": sorted(self.own), "prices": self.prices, "total": self.total, "killing": self.killing, "goal": self.goal, "told": sorted(self.told)}
        if self.total:
            self.memory["people"] = self.total
        self.save()

    def pick_up(self):
        """Goes on with the game from before the pause."""
        was = self.memory.get("game") or {}
        if was and not self.ideas:
            self.ideas, self.own, self.prices, self.killing, self.goal, self.told = was["ideas"], set(was["own"]), was["prices"], was["killing"], was["goal"], set(was["told"])
            self.note(f"goes on with the game from before: {self.ideas}, {len(self.own)} upgrades")
        self.total = self.total or was.get("total") or self.memory.get("people", 0)

    # ---- starting
    def open(self):
        if not eyes.here():
            self.ui.step("Learning to read the screen")
            self.speak("Give me a minute or two, I'm getting my reading glasses. That's only this once.", True)
            wrong = eyes.install(lambda: bool(self.halted) or self.task.stop_flag.is_set())
            self.check()
            if wrong:
                self.note(f"can't install the reader: {wrong}")
                self.speak("I couldn't install the part that reads the screen, so I'll have to guess more. Check your internet for next time.", True)
                self.blind = True
        super().open()
        won = self.memory.setdefault("levels", {})
        self.note(f"plays by reading the screen: {not self.blind}, has won {won or 'nothing yet'}")

    def level(self):
        """Which plagues and levels fit him now. He starts with Bacteria on Normal, goes on when he wins and gets easier when he loses."""
        won, lost = self.memory.setdefault("levels", {}), self.memory.get("in_a_row", 0)
        locked = self.memory.get("locked", [])
        plagues = [p for i, p in enumerate(PLAGUES) if p not in locked and (i == 0 or won.get(PLAGUES[i - 1], -1) >= 1)]
        if lost >= 2:
            return ["Bacteria"], ["Casual"]
        best = min(won.get(p, 0) for p in plagues)
        return plagues, [LEVELS[1]] if best < 1 else LEVELS[1:]

    def decide(self):
        plagues, levels = self.level()
        self.guide["choices"] = f"name = a deadly plague\nplague = {' | '.join(plagues)}\ndifficulty = {' | '.join(levels)}\nfirst country = {' | '.join(STARTS)}"
        try:
            super().decide()
        except OSError as e:    # the local model is gone. He can play this game without it, he only gets quiet
            self.note(f"decides without the model: {e}")
            self.ideas = {"name": (self.ideas or {}).get("name") or f"Bebop {random.randint(2, 99)}", "plague": plagues[0], "difficulty": levels[0], "first country": random.choice(STARTS)}

    # ---- seeing and clicking
    def look(self):
        self.pic = eyes.pixels(self.shot())
        self.words = eyes.read(self.pic)
        return self.words

    def place(self, spot, side=""):
        """A place in the game's 16:9 layout, moved for a window with another shape. side: l and r are fixed to the left and right edge, everything else to the middle."""
        k = 16 / 9 / (self.area[2] / self.area[3])
        x = spot[0] * k if side == "l" else 1 - (1 - spot[0]) * k if side == "r" else .5 + (spot[0] - .5) * k
        return min(.999, max(0, x)), spot[1]

    def box(self, b, side=""):
        return *self.place(b[:2], side), *self.place(b[2:], side)

    def number(self, b, side=""):
        return eyes.number(self.pic, self.box(b, side))

    def dna(self, box=DNA):
        """How many points he has. A number that can't be right only counts when it's read a second time: he once believed he had 2334."""
        n = self.number(box, "l")
        if n is None or n > 999:
            return self.points
        if n > (self.points or 0) + 60 and n != self.odd_dna:
            self.odd_dna = n
            return self.points
        self.odd_dna = None
        return n

    def has(self, *parts, y=(0, 1), x=(0, 1), whole=False):
        """The first word on the screen that contains one of these, or is one of these."""
        for part in parts:
            for w in self.words:
                f = flat(w[0])
                if (f == part or not whole and part in f) and y[0] <= w[2] <= y[1] and x[0] <= w[1] <= x[1]:
                    return w
        return None

    def tap(self, spot, what="", wait=.12):
        self.act({"do": "click", "target": what or "a spot", "x": spot[0], "y": spot[1], "x2": 0, "y2": 0, "key": "", "seconds": 0})
        if what:
            self.note(f"clicks {what} at {spot[0]:.3f}, {spot[1]:.3f}")
        self.pause(wait)

    def key(self, key, wait=.2):
        self.in_front()
        self.moves += 1
        self.hold(key, .09)
        self.pause(wait)

    # ---- one step
    def turn(self):
        if self.blind:
            return super().turn()
        self.in_front()
        self.measure()
        self.look()
        step = self.where()
        if step != self.state:
            self.state = step
            self.note(f"screen: {step}" + (f", reads {[w[0] for w in self.words][:14]}" if step == "unknown" else ""))
            self.picture(step)
        if step == "unknown":
            self.lost_at += 1
            if self.lost_at <= 4:    # loading, or something that is just moving in
                return self.pause(.7)
            if self.lost_at == 5 and self.begun:
                return self.key("esc", .6)
            return super().turn()
        self.lost_at = 0
        self.ui.progress(f"{playany.NAME}: {self.line()[:60]}")
        getattr(self, "do_" + step)()

    def picture(self, name):
        try:
            img = self.shot()
            playany.FOLDER.mkdir(exist_ok=True)
            (img.scaledToWidth(1280) if img.width() > 1280 else img).save(str(playany.FOLDER / f"plague {name}.jpg"), "JPG", 85)
        except OSError:
            pass

    def where(self):
        """Which screen is this? It goes by the words that are on it."""
        if self.has("VICTORY", "DEFEAT", whole=True, y=(.15, .7)):
            return "result"
        if self.has("OK", whole=True, y=(.45, .7)):
            return "message"
        if self.has("SELECTAPLAGUETYPE", "PLAGUETYPE", y=(0, .15)):
            return "type"
        if self.has("GENETICCODE", y=(0, .15)):
            return "genes"
        if self.has("GAMEDIFFICULTY", y=(0, .5)):
            return "difficulty"
        if self.has("NAMEYOURPLAGUE"):
            return "naming"
        if self.has("SYMPTOMS", y=(.05, .13), x=(.7, 1)) and self.has("ABILITIES", "TRANSMISSION", y=(.05, .13), x=(.7, 1)):
            return "upgrades"
        if self.has("PAUSED") and self.has("CONTINUE", whole=True):
            return "paused"
        if self.has("DISEASE", whole=True, y=(.9, 1), x=(0, .2)) and self.has("WORLD", y=(.9, 1), x=(.75, 1)):
            return "playing"
        if self.has("POPULATION", y=(.85, .95)):
            return "choosing"
        if self.has("RETRY", whole=True, y=(.85, 1)) or self.has("EXIT", whole=True, y=(.9, 1), x=(.8, 1)):
            return "scores"
        if self.has("MAINGAME"):
            return "modes"
        if self.has("SINGLEPLAYER"):
            return "menu"
        if self.has("CONTINUE", "CLOSE", whole=True):
            return "other"
        return "unknown"

    def press_word(self, *parts, wait=.7, **k):
        w = self.has(*parts, **k)
        if w:
            self.tap(w[1:3], w[0], wait)
        return bool(w)

    # ---- the menus
    def do_menu(self):
        self.begun = False
        self.press_word("SINGLEPLAYER", wait=1)

    def do_modes(self):
        if not self.may_use_saves():
            raise playany.Quit("Okay, then I won't start a game.")
        self.press_word("MAINGAME", wait=.5)
        self.look()
        self.press_word("PLAY", whole=True, wait=1.2)

    def do_type(self):
        if not self.ideas:
            self.fresh()
            self.memory["game"] = {}
            return self.decide()
        want = self.ideas.get("plague", "Bacteria")
        w = self.has(flat(want), whole=True, x=(.5, 1))
        if w:
            self.tap(w[1:3], want, .8)
            self.look()
            if self.has("LOCKED", "UNLOCK", "TOUNLOCK", x=(.0, .9), y=(.1, .9)) and want != "Bacteria" and self.locked_near(want):
                self.note(f"{want} is locked")
                self.memory["locked"] = sorted({*self.memory.get("locked", []), want})
                self.ideas["plague"] = "Bacteria"
                return None
        elif want != "Bacteria":
            self.ideas["plague"] = "Bacteria"
            return None
        self.on("type")

    def locked_near(self, want):
        w = self.has(flat(want), whole=True, x=(.5, 1))
        return bool(w) and any(re.search(r"lock", t[0], re.I) and abs(t[2] - w[2]) < .09 for t in self.words)

    def on(self, screen):
        """Clicks Continue or Play, and once more if the same screen is still there."""
        for wait in (1, 1.6):
            w = self.has("CONTINUE", "PLAY", whole=True, y=(.85, 1), x=(.7, 1))
            if not w:
                return
            self.tap(w[1:3], w[0], wait)
            self.look()
            if self.where() != screen:
                return

    def do_genes(self):
        self.on("genes")

    def do_difficulty(self):
        want = flat(self.ideas["difficulty"]) if self.ideas else "NORMAL"
        fits = sorted((w for w in self.words if flat(w[0]) == want), key=lambda w: w[1])
        if fits:
            self.tap(fits[0][1:3], want.title(), .5)
            self.look()
        self.on("difficulty")

    def do_naming(self):
        if not self.ideas:
            self.decide()
        if self.named < 2:
            self.named += 1
            box = self.place(NAME_BOX)
            self.act({"do": "type", "target": "the name", "key": self.ideas["name"][:20], "seconds": 0, "x": box[0], "y": box[1], "x2": 0, "y2": 0})
            self.pause(.4)
            self.look()
            there = "".join(flat(w[0]) for w in self.words if .2 < w[2] < .32 and .3 < w[1] < .7)
            self.note(f"typed the name {self.ideas['name']!r}, the box says {there!r}")
            if difflib.SequenceMatcher(None, flat(self.ideas["name"]), there).ratio() < .6 and self.named < 2:
                return
        self.on("naming")

    def do_message(self):
        """The game's own windows: tips, news and events."""
        ok = self.has("OK", whole=True, y=(.45, .7))
        says = " ".join(w[0] for w in self.words if .3 < w[2] < ok[2] - .02 and .25 < w[1] < .8)[:200]
        self.note(f"message: {says}")
        self.tap(ok[1:3], "", .25)
        if self.begun and says and random.random() < .4:
            self.chat(f"the game says: {says}")

    def do_other(self):
        self.press_word("CONTINUE", "CLOSE", whole=True, wait=1)

    def do_paused(self):
        self.press_word("CONTINUE", whole=True, wait=.8)

    # ---- the start country
    def title(self):
        w = [w for w in self.words if TITLE[1] < w[2] < TITLE[3] and .38 < w[1] < .62]
        return flat(w[0][0]) if w else ""

    def do_choosing(self):
        if not self.ideas:
            self.decide()
        if self.title() == "WORLD":
            self.total = self.number(LEFT) or self.total
        self.tries += 1
        pin = next((b for b in sorted(bubbles(self.pic), key=lambda b: -b[2]) if b[3] == "red"), None)
        want = self.ideas.get("first country", "China")
        if self.tries > 6:    # this one doesn't work, so any other will do
            want = list(LANDS)[self.tries % len(LANDS)]
        fits = difflib.SequenceMatcher(None, self.title(), flat(want)).ratio() > .7
        if pin and (fits or self.tries > 4):
            self.tap(pin[:2], f"the start pin of {self.title().title()}", 1.5)
            return None
        x, y = self.place(LANDS[want])
        if fits and not pin and self.tries % 3 == 0:    # the country is chosen but he can't see the pin: it stands right above
            self.tap((x, y - random.uniform(.05, .1)), "above " + want, 1)
            return None
        self.tap((x + random.uniform(-.008, .008) * (self.tries > 1), y + random.uniform(-.01, .01) * (self.tries > 1)), want, .7)
        if self.tries > 25:
            raise playany.Quit("I can't get my plague into a country. Click one for me and press the red pin, then say \"go on\".")

    # ---- the game itself
    def line(self):
        """How it stands, in words."""
        if not self.begun:
            return "in the menus"
        people = lambda n: "nobody" if not n else f"{n / 1e9:.1f} billion" if n >= 1e9 else f"{n / 1e6:.0f} million" if n >= 1e6 else f"{n:,}"
        return f"{people(self.infected)} infected, {people(self.dead_people)} dead, cure {self.cure}%, {self.points} DNA"

    def status(self):
        score = f" I've won {self.wins} and lost {self.losses}." if self.wins or self.losses else ""
        return f"I'm playing Plague Inc: {self.line()}.{score}"

    def hint(self, line):
        """The user may name an upgrade, or tell him to get deadly."""
        super().hint(line)
        said = flat(line)
        for k, v in table((self.ideas or {}).get("plague", "Bacteria")).items():
            if len(flat(v[0])) > 3 and flat(v[0]) in said and k not in self.own:
                self.wanted = [k]
        if re.search(r"\b(?:kill|deadly|lethal)\b", line, re.I) and not re.search(r"\b(?:don'?t|not|later|wait)\b", line, re.I):
            self.killing = True

    def do_playing(self):
        if not self.begun:
            self.begun, self.began_at, self.counted = True, self.moves, False
            self.note("in the game")
            self.pick_up()
            self.keep_game()
            self.key("3")
            if not self.own:
                self.chat(f"your plague {(self.ideas or {}).get('name', '')} infected the first human. Now it has to spread without anybody noticing.", "", True)
        self.points = self.dna()
        cure = self.number(CURE, "r")
        if cure is not None and cure <= 100 and (cure >= self.cure - 30 or cure == 0):
            self.cure = cure
        for x, y, r, color in bubbles(self.pic)[:6]:
            self.tap((x, y), "", .04)
        self.count()
        now = self.has("20", y=(0, .07), x=(.85, .97))
        if now and now[0] != self.day:
            self.day, self.day_at = now[0], time.time()
        elif now and time.time() - self.day_at > 6:    # the clock stands still
            self.note("the clock stands still, so he presses 3")
            self.key("3")
            self.day_at = time.time()
        self.moments()
        if time.time() - self.bought_at > 2:
            self.shop()

    def count(self):
        """The numbers of the whole world. They're only there when no country is chosen."""
        if self.title() == "WORLD":
            sick, dead = self.number(LEFT), self.number(RIGHT)
            most = self.total or 9_000_000_000
            if sick is not None and sick <= most:
                self.infected = sick
            if dead is not None and dead <= most and dead >= (self.dead_people or 0) * .9:
                self.dead_people = dead
            self.world_at = time.time()
        elif time.time() - self.world_at > 5:
            self.tap(self.place(OCEAN), "", .15)

    def healthy(self):
        """How many people are still healthy, or None if he can't know."""
        if not self.total or self.infected is None:
            return None
        return max(0, self.total - self.infected - (self.dead_people or 0))

    def moments(self):
        """Things worth a word, each once in a game."""
        for name, yes, says in (("million", (self.infected or 0) > 1e6, "a million people have your plague"), ("billion", (self.infected or 0) > 1e9, "a billion people have your plague"),
                                ("cure", self.cure > 0, "the doctors started to work on a cure"), ("half", self.cure >= 50, "the cure is half done and you have to hurry"),
                                ("dead", (self.dead_people or 0) > 1e8, "a hundred million people are dead because of your plague")):
            if yes and name not in self.told:
                self.told.add(name)
                self.chat(f"{says}. {self.line()}", "", name == "billion")

    # ---- upgrades
    def plan_next(self):
        """What to buy now, or None to save up."""
        plague = (self.ideas or {}).get("plague", "Bacteria")
        techs, now = table(plague), time.time()
        free = lambda k: k not in self.own and now - self.shut_out.get(k, 0) > 40
        for k in self.wanted:
            if free(k):
                return next((x for x in way(k, self.own, techs, self.prices) if free(x)), None)
        h = self.healthy()
        if h is not None and (self.healthy_was is None or h < self.healthy_was * .97):    # only real progress counts
            self.healthy_was, self.healthy_at = h, now
        if not self.killing and self.begun:
            part = 1 if h is None else h / self.total
            if self.cure >= 35 and h is not None and part > .03:    # points against the cure give the plague time to reach the rest first
                k = next((k for k in SLOWER if free(k)), None)
                x = way(k, self.own, techs, self.prices)[0] if k else None
                if x and free(x) and self.points >= self.prices.get(x, techs[x][3]):
                    return x
            why = ("everybody is infected" if h is not None and h < 1000 else "the cure gets too close" if self.cure >= (75 if part > .1 else 65) or self.cure >= 45 and part < .03
                   else "the last healthy people can't be reached" if part < .05 and now - self.healthy_at > 90 and self.points > 70 else "")
            if why:
                self.killing = True
                self.note(f"gets deadly: {why}. {self.line()}")
                self.pick_end(techs, why)
        if self.killing:
            if self.cure >= 55:    # every point against the cure buys time
                k = next((k for k in SLOWER if free(k)), None)
                x = way(k, self.own, techs, self.prices)[0] if k else None
                if x and free(x) and self.points >= self.prices.get(x, techs[x][3]) + 5:
                    return x
            ways = [w for w in deadly(self.own, techs, self.prices) if free(w[1])]
            if self.goal and self.goal not in self.own:
                ways = [w for w in ways if w[1] == self.goal] + ways
            for _, _, path in ways:
                if all(free(x) for x in path):
                    return path[0]
            return None
        for i, k in enumerate(SPREAD[plague]):
            if i >= 9 and h is not None and h < self.total * .12 and self.points < 75 and now - self.healthy_at < 40:    # nearly everybody has it, so he saves up for the end
                return None
            if free(k):
                path = way(k, self.own, techs, self.prices)
                return path[0] if path and free(path[0]) else None
        if h is not None and h < self.total * .25 or self.points > 110:
            return next((k for k in MORE if free(k) and can(k, self.own, techs)), None) if self.points > 60 else None
        return None

    def pick_end(self, techs, why):
        """He chooses how the world ends: one of the best symptoms."""
        best = deadly(self.own, techs, self.prices)[:3]
        if not best:
            return
        names = [techs[k][0] for _, k, _ in best]
        try:
            got = self.ask(f"{self.line()}. In the game it's time for the final symptom, because {why}. Which one do you want?", None, {"pick": {"type": "string", "enum": names, "say": "one of: " + ", ".join(names)}}, 40, .9)
            self.goal = best[names.index(got["pick"])][1] if got["pick"] in names else best[0][1]
        except OSError:
            self.goal = best[0][1]
        self.chat(f"{why}, so now your plague turns deadly. You chose {techs[self.goal][0]} for the end. {self.line()}", "", True)

    def shop(self):
        """Buys everything he wants and can pay. The game stands still while the upgrade screen is open."""
        plague = (self.ideas or {}).get("plague", "Bacteria")
        techs, key = table(plague), self.plan_next()
        check = not self.killing and plague != "Virus" and self.points >= 2 and time.time() - self.symptoms_at > 75 and (self.infected or 0) > 1000
        if not check and (not key or self.points < self.prices.get(key, techs[key][3])):
            return
        if not self.go_upgrades():
            return
        got, tab = [], ""
        try:
            if check:
                tab = self.calm_down(techs)
            for _ in range(12):
                key = self.plan_next()
                if not key or self.points < self.prices.get(key, techs[key][3]):
                    break
                if techs[key][1] != tab:
                    tab = techs[key][1]
                    self.tap(self.place(TABS[tab], "r"), "", .35)
                how = self.buy(key, techs)
                self.note(f"{techs[key][0]}: {how}, {self.points} DNA left")
                if how == "bought":
                    got.append(techs[key][0])
                    self.wanted = [k for k in self.wanted if k != key]
                elif how == "not there":
                    self.shut_out[key] = time.time()
        finally:
            self.bought_at = time.time()
        self.leave()
        self.keep_game()
        if got:
            self.recent.append("you evolved " + ", ".join(got))
            self.chat(f"you evolved {', '.join(got)}. {self.line()}")

    def go_upgrades(self):
        for how in ("q", "click"):
            if how == "q":
                self.key("q", .5)
            else:
                self.tap(self.place((.122, .927), "l"), "DISEASE", .6)
            for _ in range(3):
                self.look()
                if self.where() == "upgrades":
                    self.points = self.dna(POINTS)
                    return True
                self.pause(.3)
        self.bought_at = time.time() + 6
        self.note(f"the upgrade screen didn't open, it's {self.where()}")
        return False

    def leave(self):
        """Back to the map, and time goes on."""
        for _ in range(3):
            self.tap(self.place(EXIT, "r"), "", .45)
            self.look()
            if self.where() != "upgrades":
                break
        if self.where() == "playing":
            self.key("3", .1)
        self.day_at = time.time()

    def panel(self, key, techs):
        """Clicks a hexagon and reads what the game says about it: "evolve", "devolve", or "" if it isn't there."""
        x, y = self.place(hexagon(techs[key][2]))
        self.tap((x, y), "", .22)
        for _ in range(3):
            self.pic = eyes.pixels(self.shot())
            name = "".join(flat(w[0]) for w in eyes.read(self.pic, self.box(WHAT, "l"), 110))
            if difflib.SequenceMatcher(None, name, flat(techs[key][0])).ratio() > .72:
                button = "".join(flat(w[0]) for w in eyes.read(self.pic, self.box(BUTTON, "l"), 130))
                price = self.number(PRICE, "l")
                if price is not None and "DEV" not in button and price < 100:
                    self.prices[key] = price
                return "devolve" if "DEV" in button else "evolve" if "EV" in button or "VOLVE" in button else "fixed"
            self.pause(.15)
        self.note(f"no {techs[key][0]} at {x:.3f}, {y:.3f}, it says {name!r}")
        return ""

    def buy(self, key, techs):
        self.points = self.dna(POINTS)
        what = self.panel(key, techs)
        if not what:
            return "not there"
        if what in ("devolve", "fixed"):
            self.own.add(key)
            return "has it already"
        if self.points < self.prices.get(key, techs[key][3]):
            return "too expensive"
        had = self.points
        for _ in range(2):
            self.tap(self.place(EVOLVE, "l"), "", .1)
            self.to(self.place(REST))    # the mouse must not hide anything
            self.pause(.45)
            self.pic = eyes.pixels(self.shot())
            self.points = self.dna(POINTS)
            button = "".join(flat(w[0]) for w in eyes.read(self.pic, self.box(BUTTON, "l"), 130))
            if self.points < had or "DEV" in button:
                self.own.add(key)
                self.gone.discard(key)
                return "bought"
        self.shut_out[key] = time.time()
        return "the button did nothing"

    def calm_down(self, techs):
        """Mutations give him symptoms that he didn't want. Early on they only wake up the doctors, so he takes them back while it's cheap."""
        self.symptoms_at = time.time()
        self.tap(self.place(TABS["s"], "r"), "", .35)
        todo, seen = [k for k, v in techs.items() if v[1] == "s" and v[4] == "+"], set()
        while todo and len(seen) < 16:
            k = todo.pop(0)
            seen.add(k)
            if self.panel(k, techs) != "devolve":
                self.own.discard(k)
                continue
            self.own.add(k)
            todo += [j for j, v in techs.items() if v[1] == "s" and j not in seen and j not in todo and v[2] in beside(techs[k][2])]
            price, have = self.number(PRICE, "l"), self.dna(POINTS)
            if price is not None and price <= min(4, have):
                self.tap(self.place(EVOLVE, "l"), "", .1)
                self.to(self.place(REST))
                self.pause(.4)
                self.pic = eyes.pixels(self.shot())
                self.points = self.dna(POINTS)
                if "DEV" not in "".join(flat(w[0]) for w in eyes.read(self.pic, self.box(BUTTON, "l"), 130)):
                    self.own.discard(k)
                    self.note(f"took back {techs[k][0]} for {price} DNA")
        return "s"

    def do_upgrades(self):
        """He's in the upgrade screen without a plan, for example after a pause."""
        self.leave()

    # ---- the end
    def do_result(self):
        how = "won" if self.has("VICTORY", whole=True, y=(.15, .7)) else "lost"
        if not self.counted:
            ideas = self.ideas or {}
            plague, level = ideas.get("plague", "Bacteria"), ideas.get("difficulty", "Normal")
            if how == "won":
                self.memory["levels"][plague] = max(self.memory["levels"].get(plague, 0), LEVELS.index(level))
                if level != "Casual":
                    self.memory["locked"] = []
            self.memory["in_a_row"] = 0 if how == "won" else self.memory.get("in_a_row", 0) + 1
            about = f"{ideas.get('name', 'Your plague')}, {plague} on {level}: {self.line()}. " + (f"It got deadly." if self.killing else "It never got deadly.")
            self.memory["game"] = {}
            self.ended(how, about)
            self.fresh()
            self.counted = True
        if not self.press_word("CONTINUE", whole=True, wait=1.2):
            self.key("enter", 1)

    def do_scores(self):
        """The table at the end. Exit goes to the main menu, where he starts a new game with a new name."""
        self.begun = False
        if not self.press_word("EXIT", whole=True, y=(.85, 1), wait=1.5):
            self.press_word("RETRY", whole=True, wait=1.5)


def first(*values):
    return next(v for v in values if v is not None)
