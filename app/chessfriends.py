"""The user's friends can play chess against Bebop on Lichess, on a bot account of his own. Lichess made these accounts for programs, and everybody sees the word BOT beside the name.
Chess.com has nothing like that, there it would be cheating.

It runs beside everything else and never touches the mouse or the screen. Lichess tells him about challenges and moves, chessbrain.py finds his moves on this PC.
The key is locked by Windows like the other keys (brains.windows_lock). He takes at most 6 games at once, only normal chess, only games that don't count for points,
and in the game's chat he only writes finished, harmless lines from chesstalk.py."""
import base64
import json
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import actions
import brains
import chesstalk

HERE = Path(__file__).parent
FILE = HERE / "chess friends.json"
LOG = HERE / "chess friends log.txt"
SITE = "https://lichess.org"
NEW_KEY = SITE + "/account/oauth/token/create?scopes[]=bot:play&description=Bebop"
MOST = 6    # games at once
IDLE = 120    # after this many seconds without a move of the other one a game doesn't count for that anymore, because many just walk away
PAUSE, SOON, LINES = 12, 5, 25    # seconds between two lines in a chat, the same for big moments, and how many in one game before the last one
CHECK = 8.0    # seconds between two looks at whose turn it is
BREAK = 5.0    # seconds before he connects again
REFUSED = 3    # after so many times "400" in a row he leaves a game alone: Lichess has games that a bot account may not play, such as one from the lobby

WITH = r"(?:(?:play )?(?:chess )?(?:with|for|against) (?:my |the )?friends?(?: (?:in|on|at))?(?: (?:chess|lichess))?|lichess(?: bot| account)?|(?:the )?(?:friends|friend) chess|chess friends)"
ON = re.compile(rf"(?:(?:turn|switch) on|start|open|enable|set ?up|activate|connect(?: to)?) {WITH}|(?:turn|switch) {WITH} on|let (?:my |the )?friends? (?:play|challenge|fight) (?:chess )?(?:against |with |vs )?(?:you|bebop|him)(?: (?:in|at|on) (?:chess|lichess))?"
                r"|play (?:(?:chess|a game|a game of chess) )?(?:against|with|vs) (?:my |the )?friends?(?: (?:in|at|on) (?:chess|lichess))?")
OFF = re.compile(rf"(?:(?:turn|switch) off|stop|close|disable|disconnect(?: from)?) {WITH}|(?:turn|switch) {WITH} off|stop playing (?:chess )?(?:against|with) (?:my )?friends?")
LINK = re.compile(r"(?:(?:what(?:'s| is)|give me|copy|show me|send me|get) )?(?:the |your |a |bebop's )?(?:chess|lichess|challenge) link(?: for (?:my )?friends?)?")
KEY = re.compile(r"(?:add|change|new|paste|enter|replace) (?:the |your |a |my )?(?:new )?lichess (?:key|token)")
HOW = re.compile(r"(?:is )?(?:lichess|chess with (?:my )?friends)(?: (?:on|running|working))|who(?: are|'s| is)? (?:you )?(?:playing|play) (?:you )?on lichess|how (?:are|is) (?:the|your) (?:lichess|friends?) games?(?: going)?")


def wants(line):
    """"on", "off", "link", "key", "how", "trash", "nice" or ""."""
    talk = chesstalk.wants(line)
    if talk:
        return talk
    t = " ".join(re.sub(r"[^\w' ]", " ", actions.plain(line).lower()).replace("li chess", "lichess").replace("lee chess", "lichess").replace("leeches", "lichess").replace("leechess", "lichess").split())
    t = re.sub(r"^(?:(?:no|it's|i said|i mean|you will|you should|now|go) )+(?=play|let)", "", t)
    return next((what for what, rule in (("off", OFF), ("on", ON), ("link", LINK), ("key", KEY), ("how", HOW)) if rule.fullmatch(t)), "")


class Wrong(Exception):
    """Something the user has to know. The text is what Bebop says."""


ASKS = re.compile(r"(?:so )?(?:are (?:you|we) (?:winning|losing)|who(?:'s| is) winning|how(?:'s| is) (?:the|your) (?:chess )?(?:game|match)(?: going)?|how are you doing in chess|did you win(?: yet)?)")


def asks(line):
    """Is it about a game that is going on? Only counts while he plays one."""
    return bool(ASKS.fullmatch(" ".join(re.sub(r"[^\w' ]", " ", actions.plain(line).lower()).split())))


def load():
    try:
        got = json.loads(FILE.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def keep(**new):
    data = {**load(), **new}
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(FILE)


def note(line):
    """Into "chess friends log.txt", to see later what he wrote and what Lichess said to it."""
    try:
        if LOG.exists() and LOG.stat().st_size > 200_000:
            LOG.write_text("", encoding="utf-8")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%m-%d %H:%M:%S')} {line}\n")
    except OSError:
        pass


def key():
    try:
        return brains.windows_lock(base64.b64decode(load()["key"]), False).decode()
    except (KeyError, OSError, ValueError):
        return ""


def set_key(value):
    keep(key=base64.b64encode(brains.windows_lock(value.strip().encode(), True)).decode(), name="")


def call(path, body=None, timeout=20, stream=False):
    """Asks Lichess. body is a dict for a POST. With stream it returns the open answer."""
    data = urllib.parse.urlencode(body).encode() if body is not None else None
    req = urllib.request.Request(SITE + path, data, {"Authorization": "Bearer " + key(), "Accept": "application/x-ndjson" if stream else "application/json", "User-Agent": "Bebop chess bot"})
    r = urllib.request.urlopen(req, timeout=timeout)
    if stream:
        return r
    with r:
        return json.loads(r.read() or b"{}")


def account():
    """{name, bot, games} of the account behind the key."""
    try:
        got = call("/api/account")
    except urllib.error.HTTPError as e:
        raise Wrong("Lichess doesn't accept that key. Make a new one and say \"add lichess key\"." if e.code in (401, 403) else f"Lichess answered with error {e.code}. Try again later.") from None
    except (OSError, ValueError):
        raise Wrong("I couldn't reach Lichess. Check your internet.") from None
    return {"name": got["username"], "bot": got.get("title") == "BOT", "games": (got.get("count") or {}).get("all", 0)}


def make_bot():
    """Turns the account into a bot account. That can't be undone, so the window asks the user first."""
    try:
        call("/api/bot/account/upgrade", {})
    except urllib.error.HTTPError as e:
        raise Wrong("Lichess didn't make it a bot account. It has to be a new account that has never played a game.") from e
    except OSError:
        raise Wrong("I couldn't reach Lichess. Check your internet.") from None


def link():
    name = load().get("name")
    return f"{SITE}/?user={name}#friend" if name else ""


class Friends:
    """Waits for challenges and plays. tell(line) is called from other threads."""

    def __init__(self, tell, brain):
        self.tell, self.brain, self.stopped, self.games, self.lock = tell, brain, threading.Event(), {}, threading.Lock()
        self.closed = set(load().get("leave") or [])    # games that Lichess doesn't let him play, also from before he was restarted
        self.no_chat = 0    # no lines before this time, because Lichess asked for a break
        self.name, self.taken = load().get("name", ""), {}    # taken: challenges he accepted, and when
        note(f"---- on as {self.name}")
        threading.Thread(target=self.listen, daemon=True).start()
        threading.Thread(target=self.look_after, daemon=True).start()

    def stop(self):
        self.stopped.set()    # the threads notice it with the next line, and Lichess sends an empty one every few seconds

    def status(self):
        with self.lock:
            rows = [f"{g['who']} and {'winning' if g.get('score', 0) >= 150 else 'losing, but only a little' if g.get('score', 0) <= -150 else 'it is about even'}" for g in self.games.values()]
        return "I'm on Lichess. " + (f"Right now I'm playing {', and also '.join(rows)}." if rows else "Nobody is playing me right now.")

    def look_after(self):
        """Asks Lichess every few seconds whose turn it is. If a game waits for him and he doesn't know it, he connects to that game again."""
        late = {}
        while not self.stopped.wait(CHECK):
            try:
                rows = call("/api/account/playing", timeout=10).get("nowPlaying", [])
            except urllib.error.HTTPError as e:
                note(f"can't ask for the games, {e.code}")
                self.stopped.wait(65 if e.code == 429 else 30)
                continue
            except (OSError, ValueError, AttributeError):
                continue
            for row in rows:
                game = row.get("gameId")
                with self.lock:
                    known = self.games.get(game)
                if game in self.closed:
                    continue
                if game and known is None:
                    note(f"{game} was missing")
                    self.start(game)
                elif known and row.get("isMyTurn") and not known.get("busy"):
                    late[game] = late.get(game, 0) + 1
                    if late[game] > 1:    # twice in a row, so it isn't just a move that came this moment
                        note(f"{game} waits for me, so I connect again")
                        known["again"], late[game] = True, 0
                else:
                    late[game] = 0

    def lines(self, path, game=None):
        """What Lichess sends, one thing at a time. It sends an empty line every few seconds, so silence means the connection is gone."""
        r = call(path, timeout=30, stream=True)
        try:
            for raw in r:
                if self.stopped.is_set() or game and game.pop("again", False):
                    return
                if raw.strip():
                    yield json.loads(raw)
        finally:
            r.close()

    def listen(self):
        wait = BREAK
        while not self.stopped.is_set():
            try:
                for e in self.lines("/api/stream/event"):
                    wait = BREAK
                    if e.get("type") == "challenge":
                        self.challenge(e["challenge"])
                    elif e.get("type") == "gameStart":
                        self.start(e["game"].get("gameId") or e["game"]["id"])
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    return self.tell("Lichess doesn't accept my key anymore, so your friends can't play me. Say \"add lichess key\" to fix it.")
                wait = 65 if e.code == 429 else wait    # Lichess wants a full minute of quiet then
            except Exception as e:    # the connection broke
                note(f"lost the connection: {type(e).__name__}")
            self.stopped.wait(wait)
            wait = min(120, wait * 2)

    def challenge(self, c):
        who = c["challenger"] or {}
        if who.get("id", "").lower() == self.name.lower() or c["id"] in self.taken:    # his own
            return
        clock = c.get("timeControl", {})
        with self.lock:
            full = len({i for i, g in self.games.items() if time.time() - g.get("at", 0) < IDLE} | {i for i, at in self.taken.items() if time.time() - at < 20}) >= MOST    # a game starts a moment after he said yes
        no = "standard" if c["variant"]["key"] != "standard" else "casual" if c.get("rated") else "tooFast" if clock.get("type") == "clock" and clock.get("limit", 0) + 40 * clock.get("increment", 0) < 120 else "later" if full else ""
        note(f"challenge {c['id']} from {who.get('name')}: {c['variant']['key']}, {'rated' if c.get('rated') else 'casual'}, {clock}: {no or 'yes'}")
        why = {"standard": "I only play normal chess. They should pick Standard.", "casual": "it was set to Rated. They have to pick Casual.", "tooFast": "that's too fast for me. It has to be at least 2 minutes."}
        try:
            if no:
                call(f"/api/challenge/{c['id']}/decline", {"reason": no})
                if no == "later":
                    self.tell(f"{who.get('name', 'Somebody')} challenged me on Lichess, but I'm in {MOST} games already. They can try again in a moment.")
                else:
                    self.tell(f"{who.get('name', 'Somebody')} challenged me on Lichess, but {why[no]}")
            else:
                self.taken[c["id"]] = time.time()
                call(f"/api/challenge/{c['id']}/accept", {})
        except OSError as e:    # taken back already
            note(f"challenge {c['id']}: {type(e).__name__} {getattr(e, 'code', '')}")
            self.taken.pop(c["id"], None)

    def start(self, game):
        with self.lock:
            if game in self.games or game in self.closed:
                return
            self.games[game] = {"who": "somebody", "at": time.time()}
        threading.Thread(target=self.play, args=(game,), daemon=True).start()

    def play(self, game):
        """One game, from the first move to the end."""
        import chess
        brain, first, white, tries, over, talk = None, True, True, 0, False, Talk(self, game)
        refused = 0
        fine = True    # did Lichess take his last move?
        try:
            while not self.stopped.is_set() and not over and tries < 30:
                try:
                    for e in self.lines(f"/api/bot/game/stream/{game}", self.games[game]):
                        refused = 0
                        if e["type"] == "gameFull":
                            white = (e["white"].get("id") or "").lower() == self.name.lower()
                            foe = e["black" if white else "white"]
                            who = foe.get("name") or (f"the Lichess computer, level {foe['aiLevel']}," if foe.get("aiLevel") else "somebody")
                            self.games[game]["who"] = who
                            if first and len(e["state"]["moves"].split()) < 2:
                                self.tell(f"{who} started a chess game with me on Lichess. I'm {'White' if white else 'Black'}.")
                                talk.write("start")
                            note(f"{game} against {who}, I'm {'White' if white else 'Black'}, {len(e['state']['moves'].split())} moves so far")
                            first, tries, state = False, 0 if fine else tries, e["state"]
                        elif e["type"] == "gameState":
                            state = e
                        else:
                            if e["type"] == "chatLine" and e.get("room") == "player" and e.get("username", "").lower() != self.name.lower() and chesstalk.QUIET.search(e.get("text", "")):
                                talk.hush()
                            continue
                        seen, board = time.time(), chess.Board()
                        for m in state["moves"].split():
                            board.push_uci(m)
                        if state["status"] not in ("started", "created"):
                            over = True
                            self.ended(who, white, state, board)
                            talk.end(state, white)
                            break
                        if board.turn != white or board.is_game_over():
                            continue
                        self.games[game]["at"] = time.time()
                        brain = brain or self.brain()
                        left, more = (state["wtime"], state["winc"]) if white else (state["btime"], state["binc"])
                        seconds = max(.2, min(4.0, left / 1000 / 35 + more / 1000 * .6))
                        self.games[game]["busy"] = True
                        try:
                            got = brain.ask(board, seconds, self.stopped.wait)
                            move = got.get("move") or next(iter(board.legal_moves)).uci()
                            fine = self.move(game, move)
                        finally:
                            self.games[game]["busy"] = False
                        if not got.get("move"):    # the brain is gone: a new one for the next move
                            note(f"{game} no move from the brain")
                            brain.close()
                            brain = None
                        if not fine:    # maybe he saw an old position: Lichess sends the whole game again
                            break
                        talk.about(board, chess.Move.from_uci(move), got, seen)
                        self.games[game]["score"] = got.get("score", 0) if got.get("depth") else self.games[game].get("score", 0)
                except urllib.error.HTTPError as e:
                    note(f"{game} stream: {e.code}")
                    if e.code == 404:
                        break
                    refused = refused + 1 if e.code == 400 else 0
                    said = e.read()[:150].decode("utf-8", "replace") if refused else ""
                    never = "Bot API" in said    # Lichess says it plainly, so there's no need to ask again
                    if refused >= REFUSED or never:    # it once asked every 5 seconds for hours, for a game from the lobby
                        note(f"{game} can't be played by a bot, so I leave it alone: {said}")
                        self.closed.add(game)
                        if never:
                            keep(leave=((load().get("leave") or []) + [game])[-20:])
                        break
                    tries += 1
                    self.stopped.wait(65 if e.code == 429 else BREAK)
                except Exception as e:    # the connection broke: Lichess sends the whole game again
                    note(f"{game} {type(e).__name__}: {str(e)[:120]}")
                    tries += 1
                    self.stopped.wait(BREAK / 2)
                else:
                    if not over:
                        tries += 1
                        self.stopped.wait(BREAK / 5)
        finally:
            if brain:
                brain.close()
            with self.lock:
                self.games.pop(game, None)
                self.taken[game] = 0

    def move(self, game, move):
        """True if Lichess took the move."""
        for wait in (0, 1, 3):
            if self.stopped.wait(wait):
                return False
            try:
                call(f"/api/bot/game/{game}/move/{move}", {})
                note(f"{game} plays {move}")
                return True
            except urllib.error.HTTPError as e:
                note(f"{game} move {move} refused, {e.code}: {e.read()[:120].decode('utf-8', 'replace')}")
                if e.code == 400:    # the game ended in the meantime, or it isn't his turn anymore
                    return False
                if e.code == 429:
                    self.stopped.wait(60)
            except (OSError, ValueError) as e:
                note(f"{game} move {move}: {type(e).__name__}")
        return False

    def write(self, game, text):
        """A line in the chat of a game, where only the two players see it. True if Lichess took it."""
        if time.time() < self.no_chat:
            return False
        try:
            call(f"/api/bot/game/{game}/chat", {"room": "player", "text": text[:140]}, timeout=8)
            note(f"{game} writes: {text}")
            return True
        except urllib.error.HTTPError as e:
            note(f"{game} chat refused, {e.code}: {text}")
            if e.code == 429:
                self.no_chat = time.time() + 120
        except (OSError, ValueError):
            pass
        return False

    def ended(self, who, white, state, board):
        note(f"over against {who}: {state['status']}, winner {state.get('winner')}")
        how, n = state["status"], (len(board.move_stack) + 1) // 2
        if how in ("aborted", "noStart"):
            return self.tell(f"My chess game with {who} was called off.")
        if not state.get("winner"):
            return self.tell(f"My chess game with {who} is a draw after {n} moves.")
        won = (state["winner"] == "white") == white
        why = {"mate": "by checkmate", "resign": "because they gave up" if won else "because somebody pressed resign for me", "outoftime": "on time", "timeout": "because they left" if won else "because I was gone too long"}.get(how, "")
        self.tell(" ".join(f"{'I beat' if won else 'I lost against'} {who} on Lichess {why} after {n} moves.".split()))


class Talk:
    """His lines in the chat of one game: he answers the moves of the other player, never says a line twice, and is silent once they ask for quiet."""

    def __init__(self, friends, game):
        self.friends, self.game, self.lines = friends, game, chesstalk.Lines(chesstalk.CHAT)
        self.at, self.n, self.quiet, self.score, self.moved = 0.0, 0, False, None, 0.0

    def write(self, kind, piece="", square="", mine="queen", last=False, gap=None):
        """True if he wrote something."""
        if self.quiet or load().get("nice") or not last and (self.n >= LINES or time.time() - self.at < (PAUSE if gap is None else gap) or not self.lines.fresh(kind)):
            return False
        self.at, self.n = time.time(), self.n + 1
        self.friends.write(self.game, self.lines.pick(kind, piece, square, mine))
        return True

    def hush(self):
        if not self.quiet:
            self.quiet = True
            if self.n:
                self.friends.write(self.game, chesstalk.HUSH)

    def about(self, board, move, got, seen):
        """After his own move. board is still the position before it, with the other one's move as the last. seen: when that move came."""
        import chess
        score = got.get("score", 0) if got.get("depth") else None    # depth 0 is a move he knows by heart
        swing = score - self.score if score is not None and self.score is not None and max(abs(score), abs(self.score)) < 90_000 else None
        spent, self.score, self.moved = seen - self.moved if self.moved else 0, score, time.time()
        after = board.copy()
        after.push(move)
        if after.is_game_over():    # the end has a line of its own
            return
        kinds, piece, square, _ = chesstalk.their_move(board, swing, spent)
        prey, mine = chesstalk.board_prey(board, move), chess.piece_name(board.piece_type_at(move.from_square))
        big = [x for x in kinds if x[0] in ("blunder", "lost", "queened", "checked")]
        for kind, one in big:
            if self.write(kind, one, square, mine, gap=SOON):
                return
        if prey > 1 and self.write("took", chess.piece_name(prey), gap=SOON) or after.is_check() and self.write("check"):
            return
        feel = chesstalk.mood(score) if score is not None else "even"
        if feel == "mate" and self.write("mate"):
            return
        for kind, one in kinds:
            if (kind, one) not in big and self.write(kind, one, square, mine):
                return
        if feel not in ("even", "mate") and random.random() < .3 and self.write(feel):
            return
        if square:
            self.write("move", piece, square, mine)

    def end(self, state, white):
        if state["status"] in ("aborted", "noStart"):
            return
        won = state.get("winner")
        self.write("draw" if not won else "won" if (won == "white") == white else "defeat", last=True)
