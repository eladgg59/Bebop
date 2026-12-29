"""What Bebop knows about Bloons TD 6: towers, upgrades, prices, bloons and rounds. Checked against bloonswiki.com and the notes of version 58 on 2026-12-26.

btd6.py works out from this what is coming, what his towers can't pop yet and which steps help, and gives the model only the facts for the
round he's in, because a small model gets lost in long lists. It still picks the tower, the spot and the upgrade itself.
When the game changes, this is the only file to update.
"""
import re
from itertools import product

VERSION = "2026-12-26, fourth: Bebop's own ideas"

# name: (key, price on Medium, how far it reaches as a part of the picture's width, what it's good for, upgrades: three paths of (name, price on Medium))
TOWERS = {
    "dart monkey": ("q", 200, .092, "cheap, only for the first rounds unless you upgrade it far", (
        (("Sharp Shots", 140), ("Razor Sharp Shots", 200), ("Spike-o-pult", 320), ("Juggernaut", 1800)),
        (("Quick Shots", 100), ("Very Quick Shots", 190), ("Triple Shot", 450)),
        (("Long Range Darts", 90), ("Enhanced Eyesight", 200), ("Crossbow", 575), ("Sharp Shooter", 2050), ("Crossbow Master", 21500)))),
    "tack shooter": ("r", 260, .066, "short reach, very strong inside a bend or between two pieces of track", (
        (("Faster Shooting", 150), ("Even Faster Shooting", 220), ("Hot Shots", 600), ("Ring of Fire", 3500), ("Inferno Ring", 45500)),
        (("Long Range Tacks", 100), ("Super Range Tacks", 225)),
        (("More Tacks", 150), ("Even More Tacks", 150), ("Tack Sprayer", 450), ("Overdrive", 3200), ("The Tack Zone", 20000)))),
    "boomerang monkey": ("w", 315, .124, "hits many bloons in one throw", (
        (("Improved Rangs", 200), ("Glaives", 280), ("Glaive Ricochet", 600), ("M.O.A.R Glaives", 2000), ("Glaive Lord", 32500)),
        (("Faster Throwing", 175), ("Faster Rangs", 250)),
        (("Long Range Rangs", 100), ("Red Hot Rangs", 300), ("Kylie Boomerang", 1300), ("MOAB Press", 2700)))),
    "bomb shooter": ("e", 375, .115, "blasts groups, but can't hurt black bloons", (
        (("Bigger Bombs", 250), ("Heavy Bombs", 650)),
        (("Faster Reload", 250), ("Missile Launcher", 400), ("MOAB Mauler", 1000), ("MOAB Assassin", 3450), ("MOAB Eliminator", 26000)),
        (("Extra Range", 200), ("Frag Bombs", 300), ("Cluster Bombs", 700), ("Recursive Cluster", 2500)))),
    "sniper monkey": ("z", 350, 9, "reaches the whole map from any spot, one strong shot at a time", (
        (("Full Metal Jacket", 350), ("Large Calibre", 1300), ("Deadly Precision", 2200), ("Maim MOAB", 6300)),
        (("Night Vision Goggles", 250), ("Shrapnel Shot", 450)),
        (("Fast Firing", 450), ("Even Faster Firing", 450), ("Semi-Automatic", 2700), ("Full Auto Rifle", 4100), ("Elite Defender", 14900)))),
    "wizard monkey": ("a", 250, .115, "good all-rounder, but its fire can't hurt purple bloons", (
        (("Guided Magic", 175),),
        (("Fireball", 300), ("Wall of Fire", 800), ("Dragon's Breath", 3300), ("Summon Phoenix", 6000)),
        (("Intense Magic", 300), ("Monkey Sense", 300), ("Shimmer", 1300), ("Necromancer", 3000), ("Prince of Darkness", 26500)))),
    "ninja monkey": ("d", 400, .115, "fast, one of the best towers for the first 40 rounds", (
        (("Ninja Discipline", 350), ("Sharp Shurikens", 350), ("Double Shot", 900), ("Bloonjitsu", 2750), ("Grandmaster Ninja", 35000)),
        (("Distraction", 250),),
        (("Seeking Shuriken", 300), ("Caltrops", 450), ("Flash Bomb", 2250), ("Sticky Bomb", 5000)))),
    "druid": ("g", 400, .1, "throws thorns, and later lightning or vines that grab bloons", (
        (("Hard Thorns", 350), ("Heart of Thunder", 850), ("Druid of the Storm", 1700), ("Ball Lightning", 4500)),
        (("Thorn Swarm", 250), ("Heart of Oak", 350), ("Druid of the Jungle", 1050), ("Jungle's Bounty", 4900)),
        (("Druidic Reach", 100), ("Heart of Vengeance", 300), ("Druid of Wrath", 600), ("Poplust", 2350)))),
    "alchemist": ("f", 550, .13, "weak alone, but its brew makes the towers beside it much stronger", (
        (("Larger Potions", 250), ("Acidic Mixture Dip, towers beside it pop lead too", 350), ("Berserker Brew, a big boost for towers beside it", 1400), ("Stronger Stimulant, an even bigger boost", 2850)),
        (("Stronger Acid", 250), ("Perishing Potions", 475)),
        ())),
    "spike factory": ("j", 1000, .098, "puts spikes on the track that catch what got through, best near the exit", (
        (("Bigger Stacks", 800), ("White Hot Spikes", 600), ("Spiked Balls", 2300)),
        (("Faster Production", 600), ("Even Faster Production", 800), ("MOAB SHREDR", 2500), ("Spike Storm", 8000)),
        ())),
    "super monkey": ("s", 2500, .144, "very strong and very expensive, for after round 40", (
        (("Laser Blasts", 2000), ("Plasma Blasts", 2500)),
        (("Super Range", 1500), ("Epic Range", 1900), ("Robo Monkey", 7500), ("Tech Terror", 25000)),
        (("Knockback", 3000), ("Ultravision", 1200), ("Dark Knight", 5600)))),
    "banana farm": ("h", 1250, .115, "doesn't shoot. It makes money every round, so later you can buy much stronger towers", (
        (("Increased Production", 500), ("Greater Production", 600)),
        (),
        (("EZ Collect", 250), ("Banana Salvage", 400), ("Marketplace, twice the money and nobody has to pick up bananas", 2700), ("Central Market, a lot more money", 15000)))),
    "monkey village": ("k", 1200, .115, "doesn't shoot. Towers beside it get faster and reach further, and later they all see camo", (
        (("Bigger Radius", 400), ("Jungle Drums, towers beside it shoot faster", 1500)),
        (("Grow Blocker", 250), ("Radar Scanner, towers beside it see camo", 2000)),
        ())),
    "hero": ("u", 600, .144, "gets stronger by itself every round, so the earlier the better, only one", ((), (), ())),
}

# The upgrades that are worth it together. A tower only gets steps that lead to one of these, so no money goes into dead ends.
BUILDS = {
    "dart monkey": {(0, 2, 5): "long, fast shots with critical hits", (4, 0, 2): "rolls big spiked balls through whole groups"},
    "tack shooter": {(2, 0, 5): "a storm of tacks", (5, 2, 0): "a ring of fire"},
    "boomerang monkey": {(5, 0, 2): "glaives that bounce through whole groups", (0, 2, 4): "pushes MOABs back"},
    "bomb shooter": {(0, 5, 2): "missiles against MOABs", (2, 0, 4): "explosions against big groups"},
    "sniper monkey": {(4, 2, 0): "one very hard shot, stuns MOABs", (0, 2, 5): "shoots very fast"},
    "wizard monkey": {(0, 2, 5): "wall of fire and an army of the undead", (0, 4, 2): "breathes fire, and a phoenix"},
    "ninja monkey": {(5, 0, 1): "throws many shurikens very fast", (2, 0, 4): "bombs that stun and hurt MOABs"},
    "druid": {(4, 0, 2): "a storm of ball lightning", (1, 4, 0): "vines that eat bloons and give money", (2, 0, 4): "gets angrier the more it pops"},
    "alchemist": {(4, 2, 0): "the brew for the towers beside it"},
    "spike factory": {(2, 4, 0): "fast spikes that hurt MOABs", (3, 2, 0): "strong spikes against ceramic bloons"},
    "super monkey": {(2, 0, 3): "plasma blades against everything", (2, 4, 0): "two plasma guns with a long reach"},
    "banana farm": {(2, 0, 4): "a lot of money every round"},
    "monkey village": {(2, 2, 0): "makes every tower beside it better"},
    "hero": {(0, 0, 0): ""},
}
SUPPORT = ("banana farm", "monkey village")    # these don't pop bloons
ROOM = {"banana farm": .036, "monkey village": .03, "super monkey": .025}    # how much ground they take, as a part of the picture's width. Others take .0215

# What a tower needs before it can hurt a kind of bloon: () is from the start, otherwise one of these (path, upgrade)
POWERS = {
    "dart monkey": {"camo": [(2, 2)], "lead": [(0, 4)], "moab": [(2, 4), (0, 4)]},
    "tack shooter": {"lead": [(0, 3)], "moab": [(2, 4), (0, 4)]},
    "boomerang monkey": {"lead": [(2, 2)], "moab": [(2, 4), (0, 4)]},
    "bomb shooter": {"lead": (), "moab": [(1, 3), (2, 4)]},
    "sniper monkey": {"camo": [(1, 1)], "lead": [(0, 1)], "moab": [(0, 3), (2, 3)]},
    "wizard monkey": {"camo": [(2, 2)], "lead": [(1, 1)], "moab": [(1, 3), (2, 4)]},
    "ninja monkey": {"camo": (), "lead": [(2, 3)], "moab": [(0, 4), (2, 4)]},
    "alchemist": {"lead": ()},
    "spike factory": {"camo": (), "lead": [(0, 2)], "moab": [(1, 3), (0, 3)]},
    "super monkey": {"camo": [(2, 2)], "lead": [(0, 2)], "moab": ()},
    "banana farm": {}, "monkey village": {}, "druid": {"lead": [(0, 1)]},
    "hero": {"hero": ()},
}
HEROES = {"sauda": "Sauda, a sword fighter. She sees camo from the start, but can't hurt lead until very late. Her reach is short: put her where two pieces of track are close together"}
KINDS = {"camo": "sees camo", "lead": "pops lead", "camo lead": "sees camo and pops lead", "moab": "is strong against MOABs", "hero": "is your hero"}

# (the round it comes, what is needed, from how many towers, how many rounds before he starts to care, why)
NEEDS = (
    (12, "hero", 1, 11, "Your hero gets stronger by itself every round, so build it early."),
    (24, "camo", 1, 6, "Camo bloons come in round 24. Towers that don't see camo never shoot at them."),
    (28, "lead", 1, 8, "Lead bloons come in round 28. Darts, tacks, boomerangs, shurikens and swords bounce off lead."),
    (33, "camo", 2, 5, "33 camo bloons come in round 33."),
    (37, "lead", 2, 6, "15 lead bloons come in round 37, and 14 more in round 38."),
    (40, "moab", 1, 11, "In round 40 comes a MOAB, a big blimp with 200 health. Weak towers hardly scratch it."),
    (53, "moab", 2, 10, "Several MOABs at once come from round 53 on."),
    (59, "camo lead", 1, 12, "50 bloons that are camo and lead at once come in round 59. One tower must do both."),
    (63, "moab", 3, 9, "75 lead and 122 ceramic bloons come in round 63, with BFBs, even bigger blimps, before and after."),
)
# A plan that has beaten Monkey Meadow on Hard, from gamesteed.org: (round it was bought, tower, upgrades). He sees its next steps marked, and may still
# do something else. It also carried him through all 80 rounds without losing a life on 2026-12-26. It has few towers, and each one covers something: the ninja camo, the alchemist lead, the wizard both.
PLAN = ((3, "hero", (0, 0, 0)), (5, "ninja monkey", (0, 0, 0)), (9, "ninja monkey", (2, 0, 0)), (13, "ninja monkey", (3, 0, 0)), (15, "alchemist", (0, 0, 0)), (18, "alchemist", (2, 0, 0)),
        (23, "alchemist", (3, 0, 0)), (27, "alchemist", (3, 2, 0)), (32, "wizard monkey", (0, 1, 3)), (39, "wizard monkey", (0, 2, 4)), (39, "ninja monkey", (4, 0, 1)), (45, "super monkey", (1, 2, 0)),
        (51, "super monkey", (2, 3, 0)), (51, "alchemist", (4, 2, 0)), (69, "wizard monkey", (0, 2, 5)), (79, "super monkey", (2, 4, 0)))
# What comes after that plan. In the first game he won he had nothing left to buy from it, and put $70,000 into eight more ninjas
LATER = ((80, "spike factory", (0, 0, 0)), (80, "spike factory", (2, 3, 0)), (80, "monkey village", (0, 0, 0)), (80, "monkey village", (2, 2, 0)), (80, "spike factory", (2, 4, 0)), (80, "ninja monkey", (5, 0, 1)))
# Towers that the plan doesn't need. Every game he falls for one of them and buys it when things go well
CRUSHES = ("dart monkey", "tack shooter", "boomerang monkey", "bomb shooter", "sniper monkey", "druid")
ONLY_FOR_FUN = ("druid",)
BIG = 48    # from this round on he may save for something very expensive, as long as nothing gets through

# Farming: a farm gives $20 a banana. (how many upgrades on the first path, on the third): money every round. The numbers of a Marketplace with fewer upgrades on the first path are worked out
FARM = {**{(a, c): 80 + 40 * a for a in range(3) for c in range(3)}, **{(a, 3): 320 + 40 * a for a in range(3)}, **{(a, 4): 1000 + 200 * a for a in range(3)}}
FARM_ORDER = ((0, 1), (0, 2), (2, 1), (2, 2), (2, 3), (2, 4))    # (path, upgrade): more bananas first, then the Marketplace
FARMS = 3    # no more than this many
# The normal rounds
ROUNDS = """20 red|35 red|25 red, 5 blue|35 red, 18 blue|5 red, 27 blue|15 red, 15 blue, 4 green|20 red, 20 blue, 5 green|10 red, 20 blue, 14 green|30 green|102 blue
10 red, 10 blue, 12 green, 3 yellow|15 blue, 10 green, 5 yellow|50 blue, 23 green|49 red, 15 blue, 10 green, 9 yellow|20 red, 15 blue, 12 green, 10 yellow, 5 pink|40 green, 8 yellow|12 regrow yellow|80 green|10 green, 9 yellow, 15 pink|6 black
40 yellow, 14 pink|16 white|7 black, 7 white|20 blue, 1 camo green|25 regrow yellow, 10 purple|23 pink, 4 zebra|100 red, 60 blue, 45 green, 45 yellow|6 lead|65 yellow|9 lead
8 black, 8 white, 10 zebra|15 black, 20 white, 10 purple|20 camo red, 13 camo yellow|160 yellow, 6 zebra|35 pink, 30 black, 25 white, 5 rainbow|140 pink, 20 camo green|25 black, 25 white, 7 camo white, 10 zebra, 15 lead|42 pink, 17 white, 10 zebra, 14 lead, 2 ceramic|10 black, 10 white, 20 zebra, 20 rainbow|1 MOAB
60 black, 60 zebra|6 rainbow, 5 camo rainbow|10 rainbow, 7 ceramic|50 zebra|180 pink, 10 camo purple, 4 fortified lead, 25 rainbow|6 fortified ceramic|70 camo pink, 12 ceramic|40 pink, 30 camo purple, 40 rainbow, 3 fortified ceramic|343 green, 20 zebra, 30 rainbow, 18 ceramic|20 red, 8 fortified lead, 20 ceramic, 2 MOAB
10 rainbow, 15 camo ceramic|25 rainbow, 10 ceramic, 2 MOAB|80 camo pink, 3 MOAB|35 ceramic, 2 MOAB|45 ceramic, 1 MOAB|40 camo rainbow, 1 MOAB|40 rainbow, 4 MOAB|15 ceramic, 10 fortified ceramic, 5 MOAB|50 camo lead, 30 ceramic|1 BFB
150 zebra, 5 MOAB|250 purple, 15 camo rainbow, 7 MOAB|75 lead, 122 ceramic|9 MOAB|100 zebra, 70 rainbow, 50 ceramic, 3 MOAB, 2 BFB|11 MOAB|13 fortified camo ceramic, 8 MOAB|4 MOAB, 1 BFB|40 black, 40 fortified lead, 50 ceramic|120 camo white, 200 rainbow, 4 MOAB
30 ceramic, 10 MOAB|38 ceramic, 2 BFB|8 MOAB, 2 BFB|135 ceramic, 1 BFB|28 lead, 3 fortified MOAB, 7 BFB|60 regrow ceramic|11 MOAB, 5 BFB|80 purple, 150 rainbow, 75 ceramic, 72 camo ceramic, 1 BFB|500 regrow rainbow, 6 BFB|1 ZOMG""".replace("\n", "|").split("|")

ENOUGH = ((8, 3), (15, 4), (24, 5), (32, 6), (45, 8), (60, 10), (999, 14))    # (before this round, this many towers are enough): more money goes into upgrades


TOUGH = re.compile(r"MOAB|BFB|ZOMG|ceramic")


def tough(round_):
    """Is this a round to use abilities in?"""
    return bool(TOUGH.search(ROUNDS[min(round_, len(ROUNDS)) - 1])) and round_ > 38


def value(tower, usual=1):
    """What a tower and its upgrades cost together."""
    _, cost, _, _, paths = TOWERS[tower["name"]]
    return (cost + sum(price for p, n in enumerate(tower["level"]) for _, price in paths[p][:n])) * usual


def farm_next(level):
    """The next upgrade for a farm: its path, or None when it has everything."""
    return next((p for p, n in FARM_ORDER if level[p] < n), None)


def farm_pays(level, cost, left, usual=1):
    """After how many rounds the next step of a farm has paid for itself, or None if the game is over before it did. level None means building one, and then
    its first two upgrades count too. left is how many rounds are left. EZ Collect and Banana Salvage only pay together with the Marketplace after them."""
    if level is None:
        gain, cost = FARM[2, 0], cost + 1100 * usual
    else:
        p = farm_next(level)
        if p is None:
            return None
        to = 3 if p == 2 and level[2] < 3 else level[p] + 1
        cost += sum(TOWERS["banana farm"][4][2][n][1] for n in range(level[2] + 1, 3)) * usual if p == 2 and level[2] < 3 else 0
        gain = FARM[(level[0], to) if p == 2 else (to, level[2])] - FARM[level[0], level[2]]
    rounds = -(-cost // gain)
    return int(rounds) if rounds + 4 <= left else None


def behind(towers, round_, locked=()):
    """Is a step of the plan overdue? Then the money isn't free for farming yet."""
    for first, name, level in PLAN:
        t = best(name, towers)
        if first < round_ and name not in locked and (not t or any(t["level"][p] < level[p] for p in range(3)) and any(t["level"][p] < level[p] for p in steps_to(name, t["level"]))):
            return True
    return False


def enough(round_):
    return next(n for before, n in ENOUGH if round_ < before)


def coming(round_, rounds, ahead=3):
    """What the next rounds bring, in one line."""
    return "; ".join(f"round {r}: {ROUNDS[r - 1]}" for r in range(round_, min(round_ + ahead, rounds + 1, len(ROUNDS) + 1)))


def best(name, towers):
    """His most upgraded tower of this kind, or None."""
    return max((t for t in towers if t["name"] == name), key=lambda t: sum(t["level"]), default=None)


def next_steps(towers, round_, locked=()):
    """The next thing in the plan that he doesn't have yet, and a second one if that's due soon too: [(name, None) to build it, or (name, path)]."""
    out = []
    for first, name, level in PLAN + LATER:
        if out and first > round_ + 3:
            break
        t = best(name, towers)
        if name in locked or any(name == n for n, _ in out):
            continue
        if not t:
            out.append((name, None))
        elif any(t["level"][p] < level[p] for p in range(3)):
            paths = [p for p in steps_to(name, t["level"]) if t["level"][p] < level[p]]
            if not paths:    # it went another way
                continue
            out.append((name, max(paths, key=lambda p: (level[p] - t["level"][p]))))
        if len(out) == 2:
            break
    return out


def steps_to(name, level):
    """The paths that lead on to one of this tower's good builds. A tower that is already off them gets everything the rules allow."""
    return [p for p in range(3) if any(all(level[q] + (q == p) <= b[q] for q in range(3)) for b in BUILDS[name])]


def ways(name, kind):
    """What this tower needs for a kind of bloon: [{path: upgrade}], where {} is nothing at all. [] if it never can."""
    if kind == "camo lead":
        return [{p: max(a.get(p, 0), b.get(p, 0)) for p in {*a, *b}} for a, b in product(ways(name, "camo"), ways(name, "lead"))]
    got = POWERS[name].get(kind)
    return [] if got is None else [{p: n} for p, n in got] or [{}]


def can(name, level, kind):
    return any(all(level[p] >= n for p, n in way.items()) for way in ways(name, kind))


def path_to(name, level, kind):
    """The shortest way for this tower to a power: [(path, upgrade)], [] if it has it, None if it can't get there."""
    best = None
    for way in ways(name, kind):
        end = [max(level[p], way.get(p, 0)) for p in range(3)]
        if any(all(end[p] <= b[p] for p in range(3)) for b in BUILDS[name]) or end == list(level):
            left = [(p, n) for p in range(3) for n in range(level[p] + 1, end[p] + 1)]
            if best is None or sum(TOWERS[name][4][p][n - 1][1] for p, n in left) < sum(TOWERS[name][4][p][n - 1][1] for p, n in best):
                best = left
    return best


def powers(name, level):
    """What this tower can do right now, in words."""
    return [KINDS[k] for k in ("camo", "lead", "moab") if can(name, level, k)]


def gains(name, level, path):
    """What the next upgrade on this path adds, in words."""
    after = [n + (p == path) for p, n in enumerate(level)]
    return [w for w in powers(name, after) if w not in powers(name, level)]


def goal(name, level):
    """The builds this tower can still become."""
    return [(b, say) for b, say in BUILDS[name].items() if all(level[p] <= b[p] for p in range(3)) and any(b)]


def missing(towers, round_, rounds):
    """What his towers can't do yet although it's coming soon: [(round, kind, how many more, why)]."""
    out = []
    for first, kind, many, ahead, why in NEEDS:
        if first <= rounds and round_ >= first - ahead:
            left = many - sum(can(t["name"], t["level"], kind) for t in towers)
            if left > 0 and all(kind != k for _, k, _, _ in out):
                out.append((first, kind, left, why))
    return out
