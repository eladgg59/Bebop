"""Games that a mod gives to Bebop as text, so he doesn't have to read the screen. playany.py plays them.

Each link looks at the game and offers only moves that are allowed right now, best ones marked. The model picks one of them by its number.
What has only one right answer, such as cashing out or a hand that wins the round, is done without asking the model.

  - Balatro: github.com/coder/balatrobot (127.0.0.1:12346). Its cheats for testing (add, set, load) are never used.
  - Slay the Spire 2: github.com/Gennadiyev/STS2MCP (127.0.0.1:15526). Only single player: nothing here can open multiplayer, profiles or settings.
"""
import itertools
import json
import re
import urllib.error
import urllib.request
from collections import Counter

HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def clean(text, most=170):
    """A game's own text without its color marks."""
    return " ".join(re.sub(r"\[/?[a-z_#=0-9 ]+\]|\{[^}]*\}", "", str(text or ""), flags=re.I).split())[:most]


class View:
    """What one look at the game gives."""

    def __init__(self, screen, text="", moves=(), auto=None, end="", busy=False, saved=False):
        self.screen, self.text, self.moves, self.auto, self.end = screen, text, list(moves), auto, end    # moves: [(what it does, order)], auto: an order with nothing to think about
        self.busy, self.saved = busy, saved    # is the game still moving, and is there a saved run that he'd replace or go on with


# ---- Balatro
RANKS = "23456789TJQKA"
CHIPS = {**{r: int(r) for r in "23456789"}, "T": 10, "J": 10, "Q": 10, "K": 10, "A": 11}
BASE = {"Flush Five": (160, 16), "Flush House": (140, 14), "Five of a Kind": (120, 12), "Straight Flush": (100, 8), "Four of a Kind": (60, 7), "Full House": (40, 4), "Flush": (35, 4),
        "Straight": (30, 4), "Three of a Kind": (30, 3), "Two Pair": (20, 2), "Pair": (10, 2), "High Card": (5, 1)}


def enhanced(card, kind):
    return str((card.get("modifier") or {}).get("enhancement") or "").upper() == kind


def rank(card):
    return (card.get("value") or {}).get("rank") if not (card.get("state") or {}).get("hidden") and not enhanced(card, "STONE") else None


def suits(card):
    return set("HDCS") if enhanced(card, "WILD") else {(card.get("value") or {}).get("suit")}


def poker(cards):
    """(name of the poker hand, the cards of it that score)."""
    good = [c for c in cards if rank(c)]
    stones = [c for c in cards if enhanced(c, "STONE")]
    if not good:
        return "High Card", stones
    n = Counter(rank(c) for c in good)
    many = n.most_common()
    of = lambda *rs: [c for c in good if rank(c) in rs] + stones
    flush = len(good) == 5 and bool(set.intersection(*(suits(c) for c in good)))
    at = sorted(RANKS.index(r) for r in n)
    straight = len(at) == 5 and (at[4] - at[0] == 4 or at == [0, 1, 2, 3, 12])
    if many[0][1] == 5:
        return ("Flush Five" if flush else "Five of a Kind"), cards
    if len(many) == 2 and many[0][1] == 3 and many[1][1] == 2:
        return ("Flush House" if flush else "Full House"), cards
    if straight and flush:
        return "Straight Flush", cards
    if many[0][1] == 4:
        return "Four of a Kind", of(many[0][0])
    if flush:
        return "Flush", cards
    if straight:
        return "Straight", cards
    if many[0][1] == 3:
        return "Three of a Kind", of(many[0][0])
    if len(many) > 1 and many[1][1] == 2:
        return "Two Pair", of(many[0][0], many[1][0])
    if many[0][1] == 2:
        return "Pair", of(many[0][0])
    return "High Card", of(max(n, key=RANKS.index))


def worth(cards, levels):
    """(points without the jokers, name of the hand). The jokers can only add to it in most cases, so it's a careful guess."""
    name, scoring = poker(cards)
    level = levels.get(name) or {}
    chips, mult = level.get("chips") or BASE[name][0], level.get("mult") or BASE[name][1]
    for c in scoring:
        if (c.get("state") or {}).get("debuff"):
            continue
        m = c.get("modifier") or {}
        chips += (50 if enhanced(c, "STONE") else CHIPS.get(rank(c), 0)) + (30 if enhanced(c, "BONUS") else 0) + (50 if m.get("edition") == "FOIL" else 0)
        mult += (4 if enhanced(c, "MULT") else 0) + (10 if m.get("edition") == "HOLO" else 0)
        if enhanced(c, "GLASS"):
            mult *= 2
        if m.get("edition") == "POLYCHROME":
            mult *= 1.5
    return int(chips * mult), name


def short(card):
    v, extra = card.get("value") or {}, [str(x).lower() for k, x in (card.get("modifier") or {}).items() if k in ("seal", "edition", "enhancement") and x]
    if (card.get("state") or {}).get("hidden"):
        return "a hidden card"
    name = f"{'10' if v.get('rank') == 'T' else v.get('rank')}{v.get('suit')}" if v.get("rank") else card.get("label", "?")
    return name + (f" ({', '.join(extra)})" if extra else "") + (" (doesn't count)" if (card.get("state") or {}).get("debuff") else "")


def throw_away(hand):
    """Which cards to discard, and what for: [(why, places)]. Never the ones that are worth keeping."""
    places, out = range(len(hand)), []
    by_suit = {s: [i for i in places if s in suits(hand[i]) and rank(hand[i])] for s in "HDCS"}
    s = max(by_suit, key=lambda x: len(by_suit[x]))
    if 3 <= len(by_suit[s]) < 5:
        out.append((f"to get a flush, you keep {len(by_suit[s])} cards of one suit", [i for i in places if i not in by_suit[s]]))
    n = Counter(rank(c) for c in hand if rank(c))
    same = [i for i in places if rank(hand[i]) and n[rank(hand[i])] > 1]
    if same:
        out.append(("to make your pairs bigger, you keep every pair", [i for i in places if i not in same]))
    have = {RANKS.index(r): next(i for i in places if rank(hand[i]) == r) for r in n}
    for low in range(8, -1, -1):
        four = [have[k] for k in range(low, low + 5) if k in have]
        if len(four) == 4:
            out.append(("to get a straight, you keep 4 cards in a row", [i for i in places if i not in four]))
            break
    order = sorted(places, key=lambda i: RANKS.index(rank(hand[i])) if rank(hand[i]) else 99)
    if not out:
        out.append(("to get better cards, you keep the high ones", order[:5]))
    return [(why, sorted(lose, key=order.index)[:5]) for why, lose in out if lose]


class Balatro:
    NAME, URL = "Balatro", "http://127.0.0.1:12346"
    NEEDS = "Balatro needs the mods Lovely, Steamodded and BalatroBot"

    def __init__(self, url=None):
        self.url, self.deck, self.refused, self.where = url or self.URL, "RED", {}, None

    def ask(self, method, **params):
        """(answer, what went wrong)."""
        body = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1}).encode()
        with HTTP.open(urllib.request.Request(self.url, body, {"Content-Type": "application/json"}), timeout=30) as r:
            got = json.load(r)
        return got.get("result"), clean((got.get("error") or {}).get("message"))

    def alive(self):
        try:
            return bool(self.ask("health")[0])
        except (OSError, ValueError):
            return False

    def do(self, order):
        method, params = order
        _, wrong = self.ask(method, **params)
        if wrong and method in ("use", "pack") and re.search(r"select|target|require", wrong, re.I) and self.hand:    # it wants cards of his hand: the best ones
            best = sorted(range(len(self.hand)), key=lambda i: -(CHIPS.get(rank(self.hand[i]), 0)))
            for k in (1, 2, 3):
                _, wrong = self.ask(method, **params, **{"cards" if method == "use" else "targets": sorted(best[:k])})
                if not wrong:
                    break
        if wrong:
            self.refused[json.dumps(order)] = wrong
        return wrong

    def look(self):
        s, wrong = self.ask("gamestate")
        if not s:
            raise OSError(wrong or "Balatro gave no state")
        cards = lambda area: (s.get(area) or {}).get("cards") or []
        self.hand, state, r = cards("hand"), s.get("state"), s.get("round") or {}
        here = (state, s.get("round_num"), s.get("money"), len(cards("jokers")), len(cards("consumables")), r.get("hands_left"), r.get("discards_left"))
        if here != self.where:    # something changed, so what was refused may work now
            self.where, self.refused = here, {}
        money, blinds = s.get("money") or 0, s.get("blinds") or {}
        blind = next((b for b in blinds.values() if b.get("status") in ("SELECT", "CURRENT")), {})
        about = lambda c: f"{c.get('label')}: {clean((c.get('value') or {}).get('effect'))}"
        text = f"Ante {s.get('ante_num')} of 8, round {s.get('round_num')}, ${money}.\nYour jokers: " + ("; ".join(map(about, cards("jokers"))) or "none") + ".\nYour consumables: " + ("; ".join(map(about, cards("consumables"))) or "none") + "."
        if blind:
            text += f"\nThe blind: {blind.get('name')}, needs {blind.get('score')} points. {clean(blind.get('effect'))}"
        if s.get("won") and s.get("ante_num", 0) >= 8 or state == "GAME_OVER":
            return View(state, text, auto=("menu", {}), end="won" if s.get("won") else "lost")
        if state == "MENU":
            return View(state, "The main menu.", auto=("start", {"deck": self.deck, "stake": "WHITE"}), saved=True)
        if state == "ROUND_EVAL":
            return View(state, text, auto=("cash_out", {}))
        moves = []
        for i, c in enumerate(cards("consumables")):
            order = ("use", {"consumable": i})
            if c.get("set") == "PLANET" and json.dumps(order) not in self.refused:    # it only ever makes a hand better
                return View(state, text, auto=order)
            moves.append((f"use {about(c)}", order))
        if state == "BLIND_SELECT":
            moves.insert(0, ("play this blind, for money and the shop. Nearly always the best (BEST)", ("select", {})))
            if blind.get("type") in ("SMALL", "BIG"):
                moves.append((f"skip this blind and its shop, and get {blind.get('tag_name')}: {clean(blind.get('tag_effect'))}", ("skip", {})))
        elif state == "SELECTING_HAND":
            return self.cards(s, r, blind, text, moves)
        elif state == "SHOP":
            room = lambda area: (s.get(area) or {}).get("count", 0) < (s.get(area) or {}).get("limit", 0)
            for area, key in (("shop", "card"), ("vouchers", "voucher"), ("packs", "pack")):
                for i, c in enumerate(cards(area)):
                    price = (c.get("cost") or {}).get("buy", 0)
                    if price > money or c.get("set") == "JOKER" and not room("jokers") or c.get("set") in ("TAROT", "PLANET", "SPECTRAL") and not room("consumables"):
                        continue
                    moves.append((f"buy {about(c)} for ${price}" + (" (you need jokers: GOOD)" if c.get("set") == "JOKER" and len(cards("jokers")) < 3 else ""), ("buy", {key: i})))
            if not room("jokers"):
                moves += [(f"sell your joker {about(c)} for ${(c.get('cost') or {}).get('sell')}, to make room", ("sell", {"joker": i})) for i, c in enumerate(cards("jokers")) if not (c.get("modifier") or {}).get("eternal")]
            if money >= r.get("reroll_cost", 5) + 5:
                moves.append((f"pay ${r.get('reroll_cost', 5)} for new things in the shop", ("reroll", {})))
            moves.append((f"leave the shop and keep ${money} (you get $1 for every $5 you keep, up to $5)", ("next_round", {})))
        elif state == "SMODS_BOOSTER_OPENED":
            moves = [(f"take {about(c)}", ("pack", {"card": i})) for i, c in enumerate(cards("pack")) if c.get("set") != "JOKER" or (s.get("jokers") or {}).get("count", 0) < (s.get("jokers") or {}).get("limit", 5)]
            moves.append(("take nothing", ("pack", {"skip": True})))
        else:    # cards are moving
            return View(state, text, busy=True)
        moves = [m for m in moves if json.dumps(m[1]) not in self.refused]
        return View(state, text, moves, busy=not moves)

    def cards(self, s, r, blind, text, moves):
        hand, levels = self.hand, s.get("hands") or {}
        if not hand:
            return View("SELECTING_HAND", text, busy=True)
        need, left, throws = max(0, (blind.get("score") or 0) - (r.get("chips") or 0)), r.get("hands_left") or 0, r.get("discards_left") or 0
        text += f"\nYou have {r.get('chips')} points and need {need} more, with {left} hands and {throws} discards left.\nYour cards: " + ", ".join(map(short, hand)) + "."
        kinds = {}
        for n in range(1, min(5, len(hand)) + 1):
            for some in itertools.combinations(range(len(hand)), n):
                points, name = worth([hand[i] for i in some], levels)
                if (points, n) > kinds.get(name, (0, 0, ()))[:2]:    # more cards throw away bad ones for free
                    kinds[name] = (points, n, some)
        best = sorted(((p, name, some) for name, (p, _, some) in kinds.items()), reverse=True)
        order = lambda some: ("play", {"cards": self.filled(list(some), hand)})
        if best and best[0][0] >= need and json.dumps(order(best[0][2])) not in self.refused:
            return View("SELECTING_HAND", text, auto=order(best[0][2]))
        slow = best and best[0][0] * left < need
        plays = [(f"play {name}: {', '.join(short(hand[i]) for i in some)}, about {p} points before jokers" + (" (BEST hand)" if k == 0 else ""), order(some)) for k, (p, name, some) in enumerate(best[:3])]
        drops = [(f"discard {', '.join(short(hand[i]) for i in lose)} {why}" + (" (GOOD, your hands are too weak now)" if slow and k == 0 else ""), ("discard", {"cards": sorted(lose)})) for k, (why, lose) in enumerate(throw_away(hand))] if throws else []
        moves = [m for m in (drops + plays if slow else plays + drops) + moves if json.dumps(m[1]) not in self.refused]
        return View("SELECTING_HAND", text, moves, busy=not moves)

    @staticmethod
    def filled(some, hand):
        """The cards to play. Low cards that don't change the hand go with it, so new ones come."""
        name = poker([hand[i] for i in some])
        for i in sorted((i for i in range(len(hand)) if i not in some and rank(hand[i])), key=lambda i: RANKS.index(rank(hand[i]))):
            if len(some) < 5 and RANKS.index(rank(hand[i])) < 7:
                now = poker([hand[k] for k in (*some, i)])
                if now[0] == name[0] and [c.get("id") for c in now[1]] == [c.get("id") for c in name[1]]:
                    some = [*some, i]
        return sorted(some)


# ---- Slay the Spire 2
NOT_MINE = re.compile(r"multiplayer|host|join|load|abandon|profile|settings|quit|compendium|timeline|delete|daily|custom|credits|unready", re.I)


class Spire:
    NAME, URL = "Slay the Spire 2", "http://127.0.0.1:15526/api/v1/singleplayer"
    NEEDS = "Slay the Spire 2 needs the mod STS2 MCP"

    def __init__(self, url=None):
        self.url, self.refused, self.where, self.picked = url or self.URL, {}, None, False

    def ask(self, body=None):
        req = urllib.request.Request(self.url, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
        try:
            with HTTP.open(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 409:
                raise PermissionError("that's a multiplayer run, and I only play alone.") from None
            try:
                return {"status": "error", **json.loads(e.read())}
            except ValueError:
                raise OSError(f"the mod gave error {e.code}") from None

    def alive(self):
        try:
            return bool(self.ask())
        except PermissionError:
            return True
        except (OSError, ValueError):
            return False

    def do(self, order):
        got = self.ask(order)
        wrong = clean(got.get("message") or got.get("error") or "it didn't work") if got.get("status") == "error" else ""
        if wrong:
            self.refused[json.dumps(order)] = wrong
        elif order.get("action") == "menu_select" and order.get("option") not in ("singleplayer", "standard", "confirm", "embark", "back", "main_menu"):
            self.picked = True    # the character
        return wrong

    @staticmethod
    def damage(enemy):
        """How much an enemy says it will hit for: "11" or "5x3"."""
        out = 0
        for i in enemy.get("intents") or []:
            m = re.search(r"(\d+)(?:\s*[x×]\s*(\d+))?", str(i.get("label") or ""))
            if m and "attack" in str(i.get("type")).lower():
                out += int(m[1]) * int(m[2] or 1)
        return out

    def look(self):
        s = self.ask()
        kind, p, run = s.get("state_type") or "unknown", s.get("player") or {}, s.get("run") or {}
        part = s.get("battle" if kind in ("monster", "elite", "boss") else kind) or {}
        enemies = [e for e in (s.get("battle") or {}).get("enemies") or [] if (e.get("hp") or 0) > 0]
        here = json.dumps([kind, part, p.get("hand"), p.get("energy"), p.get("gold"), p.get("hp"), s.get("menu_screen")], sort_keys=True, default=str)
        if here != self.where:
            self.where, self.refused = here, {}
        if (kind, part.get("prompt")) != self.asks:
            self.asks, self.taken = (kind, part.get("prompt")), set()
        powers = lambda who: ", ".join(f"{x.get('name')} {x.get('amount')}" for x in who.get("status") or [])
        text = ""
        if p:
            text = (f"Act {run.get('act')}, floor {run.get('floor')}. You are {p.get('character', 'the hero')} with {p.get('hp')} of {p.get('max_hp')} HP and {p.get('gold')} gold.\nRelics: "
                    + (", ".join(x.get("name", "") for x in p.get("relics") or []) or "none") + ".")
        moves = []
        add = lambda says, action, **more: moves.append((says, {"action": action, **more}))
        card = lambda c: f"{c.get('name')} ({c.get('type')}, costs {c.get('cost')}): {clean(c.get('description'))}"
        fight = kind in ("monster", "elite", "boss")
        potions = [(q, e) for q in p.get("potions") or [] for e in (enemies if q.get("target_type") == "AnyEnemy" else [None]) if q.get("can_use_in_combat", True)] if fight else []
        if kind == "menu":
            return self.menu(s)
        if kind == "game_over":
            won = bool(re.search(r"victor|won\b|\bwin\b", json.dumps(part), re.I))
            return View(kind, text, auto={"action": "menu_select", "option": "main_menu"}, end="won" if won else "lost")
        if fight:
            if not part.get("is_play_phase") or part.get("turn") != "player":
                return View(kind, text, busy=True)
            hits, block = sum(map(self.damage, enemies)), p.get("block") or 0
            text += f"\nYou have {p.get('energy')} energy and {block} block." + (f" On you: {powers(p)}." if powers(p) else "")
            text += "\nEnemies: " + "; ".join(f"{e.get('name')} {e.get('hp')}/{e.get('max_hp')} HP, {e.get('block') or 0} block" + (f", {powers(e)}" if powers(e) else "") + ", will "
                                             + (", ".join(f"{i.get('title') or i.get('type')} {i.get('label') or ''}".strip() for i in e.get("intents") or []) or "do something unknown") for e in enemies)
            text += f"\nThey hit for {hits} this turn and you block {block}, so you lose {max(0, hits - block)} HP if you stop now" + (". That KILLS you: block or kill first!" if hits - block >= (p.get("hp") or 1) else ".")
            for c in p.get("hand") or []:
                if c.get("can_play"):
                    for e in enemies if c.get("target_type") == "AnyEnemy" else [None]:
                        does = re.search(r"deal (\d+) damage(?: (\d+) times)?", clean(c.get("description")), re.I)
                        kills = e and does and int(does[1]) * int(does[2] or 1) >= e["hp"] + (e.get("block") or 0)
                        add(card(c) + (f" on {e.get('name')} with {e.get('hp')} HP" if e else "") + (" (KILLS it)" if kills else ""), "play_card", card_index=c["index"], **({"target": e["entity_id"]} if e else {}))
            if not moves:    # nothing can be played, so there's nothing to think about
                return View(kind, text, auto={"action": "end_turn"})
            for q, e in potions:
                add(f"drink or throw {q.get('name')}: {clean(q.get('description'))}" + (f" on {e.get('name')}" if e else "") + " (keep it for hard fights)", "use_potion", slot=q["slot"], **({"target": e["entity_id"]} if e else {}))
            add("end your turn, what's left of your energy is lost", "end_turn")
        elif kind == "hand_select":
            text += f"\n{clean(part.get('prompt'))}"
            if part.get("can_confirm"):
                return View(kind, text, auto={"action": "combat_confirm_selection"})
            taken = {c.get("index") for c in part.get("selected_cards") or []}
            for c in part.get("cards") or []:
                if c["index"] not in taken:
                    add(f"choose {card(c)}", "combat_select_card", card_index=c["index"])
        elif kind == "rewards":
            full = len(p.get("potions") or []) >= (p.get("max_potion_slots") or 3)
            for i in part.get("items") or []:
                order = {"action": "claim_reward", "index": i["index"]}
                if json.dumps(order) not in self.refused and not (i.get("type") == "potion" and full):
                    if i.get("type") == "card" and self.skipped == (run.get("act"), run.get("floor")):    # he looked at these cards and wants none
                        continue
                    return View(kind, text, auto=order)
            return View(kind, text, auto={"action": "proceed"})
        elif kind == "card_reward":
            for c in part.get("cards") or []:
                add(f"take {card(c)}", "select_card_reward", card_index=c["index"])
            if part.get("can_skip"):
                add("take no card, a small deck is good too", "skip_card_reward")
                self.skipped = run.get("act"), run.get("floor")
        elif kind == "map":
            for o in part.get("next_options") or []:
                then = ", ".join(sorted({x.get("type", "") for x in o.get("leads_to") or []}))
                add(f"go to {o.get('type')}" + (f", after that {then}" if then else ""), "choose_map_node", index=o["index"])
        elif kind == "event":
            text += f"\n{part.get('event_name')}: {clean(part.get('body'), 500)}"
            if part.get("in_dialogue"):
                return View(kind, text, auto={"action": "advance_dialogue"})
            for o in part.get("options") or []:
                if not o.get("is_locked"):
                    add(f"{clean(o.get('title'))}: {clean(o.get('description'))}" + (f" ({o['relic_name']}: {clean(o.get('relic_description'))})" if o.get("relic_name") else ""), "choose_event_option", index=o["index"])
        elif kind == "rest_site":
            if part.get("can_proceed"):
                return View(kind, text, auto={"action": "proceed"})
            for o in part.get("options") or []:
                if o.get("is_enabled"):
                    add(f"{o.get('name')}: {clean(o.get('description'))}", "choose_rest_option", index=o["index"])
        elif kind in ("shop", "fake_merchant"):
            shop = part.get("shop") or part
            for i in shop.get("items") or []:
                if i.get("is_stocked") and i.get("can_afford"):
                    c = i.get("category")
                    add(f"buy {'to remove one bad card from your deck' if c == 'card_removal' else str(i.get(f'{c}_name')) + ': ' + clean(i.get(f'{c}_description'))} for {i.get('price', i.get('cost'))} gold", "shop_purchase", index=i["index"])
            add("leave the shop", "proceed")
        elif kind == "treasure":
            for x in part.get("relics") or []:
                add(f"take {x.get('name')}: {clean(x.get('description'))}", "claim_treasure_relic", index=x["index"])
            if not moves and part.get("can_proceed"):
                return View(kind, text, auto={"action": "proceed"})
        elif kind == "card_select":
            text += f"\n{clean(part.get('prompt'))}"
            if part.get("can_confirm"):
                return View(kind, text, auto={"action": "confirm_selection"})
            for c in part.get("cards") or []:
                if c["index"] not in self.taken:
                    add(f"choose {card(c)}", "select_card", index=c["index"])
            if part.get("can_cancel") or part.get("can_skip"):
                add("choose nothing", "cancel_selection")
        elif kind == "bundle_select":
            if part.get("can_confirm"):
                return View(kind, text, auto={"action": "confirm_bundle_selection"})
            for b in part.get("bundles") or []:
                add("take " + "; ".join(card(c) for c in b.get("cards") or []), "select_bundle", index=b["index"])
        elif kind == "relic_select":
            for x in part.get("relics") or []:
                add(f"take {x.get('name')}: {clean(x.get('description'))}", "select_relic", index=x["index"])
        elif kind == "crystal_sphere":
            cells = part.get("clickable_cells") or []
            if cells:
                c = cells[len(cells) // 2]
                return View(kind, text, auto={"action": "crystal_sphere_click_cell", "x": c["x"], "y": c["y"]})
            return View(kind, text, auto={"action": "crystal_sphere_proceed"} if part.get("can_proceed") else None, busy=not part.get("can_proceed"))
        moves = [m for m in moves if json.dumps(m[1]) not in self.refused]
        return View(kind, text, moves, busy=not moves)

    skipped, taken, asks = None, set(), None    # where he took no card, the cards he clicked on a grid, and what that grid is for

    def chose(self, order):
        """A card on a grid can be clicked a second time, and that lets it go again."""
        if order.get("action") == "select_card":
            self.taken = {*self.taken, order["index"]}

    def menu(self, s):
        names = [(o.get("name"), o.get("enabled", True)) if isinstance(o, dict) else (o, True) for o in s.get("options") or []]
        can = [n for n, on in names if on and n]
        low, where = {str(n).lower(): n for n in can}, str(s.get("menu_screen") or "")
        pick = lambda n: {"action": "menu_select", "option": low[n]}
        text = f"The menu: {where or 'main'}."
        if where == "tutorial_prompt" and "no" in low:
            return View("menu", text, auto=pick("no"))
        if where == "character_select":
            if self.picked:
                self.picked = False
                for n in ("embark", "confirm"):
                    if n in low:
                        return View("menu", text, auto=pick(n))
            who = [n for n in can if not NOT_MINE.search(n) and n.lower() not in ("back", "confirm", "embark", "random")]
            return View("menu", "You choose your character for a new run.", [(f"play as {str(n).replace('_', ' ').title()}", pick(n.lower())) for n in who], busy=not who)
        for n in ("continue", "singleplayer", "standard"):
            if n in low:
                return View("menu", text, auto=pick(n), saved=n == "continue")
        ok = [n for n in low if not NOT_MINE.search(n)]
        return View("menu", text + " " + clean(s.get("message")), [(f"press {n}", pick(n)) for n in ok], busy=not ok)


LINKS = {"balatro": Balatro, "slaythespire2": Spire}


def named(name):
    """The link for a game, or None."""
    return LINKS.get(re.sub(r"[^a-z0-9]", "", name.lower().replace("two", "2").replace(" ii", " 2")))
