"""Finds good chess moves. chessplay.py starts this as a small program of its own, so Bebop's window stays smooth while he thinks.
It reads one line of JSON at a time, {"start": position, "moves": [...], "seconds": 3}, and answers with {"move", "score", "depth"}. Nothing goes online.
score is in hundredths of a pawn for the side that moves, and near 100000 when there is a forced mate."""
import json
import random
import sys
import time

import chess

MATE = 100_000
VALUE = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 335, chess.ROOK: 500, chess.QUEEN: 950, chess.KING: 0}
# how good each square is for a piece, seen from White with rank 8 first
SQUARES = {
    chess.PAWN: [0, 0, 0, 0, 0, 0, 0, 0, 50, 50, 50, 50, 50, 50, 50, 50, 10, 10, 20, 30, 30, 20, 10, 10, 5, 5, 10, 26, 26, 10, 5, 5, 0, 0, 0, 22, 22, 0, 0, 0, 5, -5, -10, 0, 0, -10, -5, 5, 5, 10, 10, -22, -22, 10, 10, 5, 0, 0, 0, 0, 0, 0, 0, 0],
    chess.KNIGHT: [-50, -40, -30, -30, -30, -30, -40, -50, -40, -20, 0, 0, 0, 0, -20, -40, -30, 0, 10, 15, 15, 10, 0, -30, -30, 5, 15, 20, 20, 15, 5, -30, -30, 0, 15, 20, 20, 15, 0, -30, -30, 5, 10, 15, 15, 10, 5, -30, -40, -20, 0, 5, 5, 0, -20, -40, -50, -40, -30, -30, -30, -30, -40, -50],
    chess.BISHOP: [-20, -10, -10, -10, -10, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10, -10, 0, 5, 10, 10, 5, 0, -10, -10, 5, 5, 10, 10, 5, 5, -10, -10, 0, 10, 10, 10, 10, 0, -10, -10, 10, 10, 10, 10, 10, 10, -10, -10, 5, 0, 0, 0, 0, 5, -10, -20, -10, -10, -10, -10, -10, -10, -20],
    chess.ROOK: [0, 0, 0, 0, 0, 0, 0, 0, 5, 10, 10, 10, 10, 10, 10, 5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, 0, 0, 0, 7, 7, 3, 0, 0],
    chess.QUEEN: [-20, -10, -10, -5, -5, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10, -10, 0, 5, 5, 5, 5, 0, -10, -5, 0, 5, 5, 5, 5, 0, -5, 0, 0, 5, 5, 5, 5, 0, -5, -10, 5, 5, 5, 5, 5, 0, -10, -10, 0, 5, 0, 0, 0, 0, -10, -20, -10, -10, -5, -5, -10, -10, -20],
    chess.KING: [-30, -40, -40, -50, -50, -40, -40, -30] * 4 + [-20, -30, -30, -40, -40, -30, -30, -20, -10, -20, -20, -20, -20, -20, -20, -10, 20, 20, -5, -10, -10, -5, 20, 20, 20, 35, 10, -5, 0, 5, 35, 20]}
KING_LATE = [-50, -40, -30, -20, -20, -30, -40, -50, -30, -20, -10, 0, 0, -10, -20, -30, -30, -10, 20, 30, 30, 20, -10, -30, -30, -10, 30, 40, 40, 30, -10, -30, -30, -10, 30, 40, 40, 30, -10, -30, -30, -10, 20, 30, 30, 20, -10, -30, -30, -30, 0, 0, 0, 0, -30, -30, -50, -30, -30, -30, -30, -30, -30, -50]
TABLE = {(p, True): [SQUARES[p][s ^ 56] + VALUE[p] for s in range(64)] for p in SQUARES}
TABLE.update({(p, False): [SQUARES[p][s] + VALUE[p] for s in range(64)] for p in SQUARES})
LATE = {True: [KING_LATE[s ^ 56] for s in range(64)], False: KING_LATE}
FILES = chess.BB_FILES
PASSED = [0, 8, 14, 28, 50, 85, 130, 0]
AHEAD = {c: [0] * 64 for c in (True, False)}    # the squares that must be free of enemy pawns
for s in range(64):
    f, r = s & 7, s >> 3
    near = sum(FILES[k] for k in (f - 1, f, f + 1) if 0 <= k < 8)
    AHEAD[True][s] = near & sum(chess.BB_RANKS[k] for k in range(r + 1, 8))
    AHEAD[False][s] = near & sum(chess.BB_RANKS[k] for k in range(0, r))
# the first moves that good players choose, so his games don't all look the same
BOOK = {"": "e2e4 e2e4 d2d4 g1f3", "e2e4": "e7e5 e7e5 c7c5 e7e6", "d2d4": "d7d5 g8f6", "e2e4 e7e5": "g1f3", "e2e4 c7c5": "g1f3", "e2e4 e7e6": "d2d4", "e2e4 c7c6": "d2d4", "d2d4 d7d5": "c2c4 g1f3", "d2d4 g8f6": "c2c4", "g1f3 d7d5": "d2d4",
        "e2e4 e7e5 g1f3": "b8c6", "e2e4 e7e5 g1f3 b8c6": "f1c4 f1b5", "e2e4 c7c5 g1f3": "d7d6 b8c6"}


class Late(Exception):
    """The time is up."""


def evaluate(b):
    """The position in hundredths of a pawn, for the side that moves."""
    total, heavy = 0, chess.popcount(b.knights | b.bishops) + 2 * chess.popcount(b.rooks) + 4 * chess.popcount(b.queens)
    white, black = b.occupied_co[True], b.occupied_co[False]
    for side, mine, foe, sign in ((True, white, black, 1), (False, black, white, -1)):
        n = 0
        for kind, bits in ((1, b.pawns), (2, b.knights), (3, b.bishops), (4, b.rooks), (5, b.queens)):
            t = TABLE[kind, side]
            for s in chess.scan_reversed(bits & mine):
                n += t[s]
        pawns, foes = b.pawns & mine, b.pawns & foe
        for s in chess.scan_reversed(pawns):
            if not AHEAD[side][s] & foes:
                n += PASSED[s >> 3 if side else 7 - (s >> 3)] * (2 if heavy < 8 else 1)
        if chess.popcount(b.bishops & mine) > 1:
            n += 30
        for s in chess.scan_reversed(b.rooks & mine):
            if not FILES[s & 7] & pawns:
                n += 20 if not FILES[s & 7] & foes else 10
        for f in FILES:
            k = chess.popcount(f & pawns)
            if k > 1:
                n -= 14 * (k - 1)
        king = b.king(side)
        if king is not None:
            n += LATE[side][king] if heavy < 9 else SQUARES[6][king ^ 56 if side else king] + 9 * chess.popcount(chess.BB_KING_ATTACKS[king] & pawns)
        total += sign * n
    if heavy < 9 and abs(total) > 300:    # the winner drives the other king to the edge and brings his own
        win = total > 0
        lone, own = b.king(not win), b.king(win)
        if lone is not None and own is not None:
            push = 12 * (max(3 - (lone & 7), (lone & 7) - 4) + max(3 - (lone >> 3), (lone >> 3) - 4)) + 5 * (14 - chess.square_manhattan_distance(lone, own))
            total += push if win else -push
    return (total if b.turn else -total) + 8


class Search:
    def __init__(self):
        self.seen = {}

    def best(self, b, seconds, deepest=40):
        self.end, self.nodes, self.kill, self.good = time.time() + seconds, 0, {}, {}
        if len(self.seen) > 400_000:
            self.seen.clear()
        moves = list(b.legal_moves)
        if not moves:
            return None, 0, 0
        pick, score, depth, begun = moves[0], 0, 0, time.time()
        for d in range(1, deepest + 1):
            try:
                pick, score = self.root(b, d, moves, pick)
                depth = d
            except Late:
                break
            if abs(score) > MATE - 200 or len(moves) == 1 or time.time() - begun > seconds * .55:
                break
        return pick, score, depth

    def root(self, b, depth, moves, first):
        low, pick = -MATE * 2, first
        moves.sort(key=lambda m: (m == first, self.worth(b, m, None, 0)), reverse=True)
        try:
            for m in moves:
                b.push(m)
                try:
                    if b.is_repetition(2) or b.halfmove_clock >= 99 or b.is_insufficient_material():    # a draw is bad when he is winning, and good when he is losing
                        score = 0
                    else:
                        score = -self.go(b, depth - 1, -MATE * 2, -low, 1)
                finally:
                    b.pop()
                if score > low:
                    low, pick = score, m
        except Late:
            if low > -MATE * 2 and pick != first:    # it had already found something better than before
                self.found = pick
            raise
        return pick, low

    def worth(self, b, m, hint, ply):
        if m == hint:
            return 10_000_000
        prey = b.piece_type_at(m.to_square)
        if prey:
            return 1_000_000 + 10 * VALUE[prey] - VALUE[b.piece_type_at(m.from_square)] // 10
        if m.promotion:
            return 900_000 + m.promotion
        if m in self.kill.get(ply, ()):
            return 800_000
        return self.good.get((m.from_square, m.to_square), 0)

    def go(self, b, depth, low, high, ply, skipped=False):
        self.nodes += 1
        if not self.nodes & 255 and time.time() > self.end:
            raise Late
        if ply < 4 and b.is_repetition(2) or b.halfmove_clock >= 100 or not b.pawns | b.rooks | b.queens and b.is_insufficient_material():
            return 0
        check = b.is_check()
        if check:
            depth += 1
        if depth <= 0:
            return self.calm(b, low, high, ply)
        key = b._transposition_key()
        was, hint = self.seen.get(key), None
        if was:
            d, kind, score, hint = was
            if abs(score) > MATE - 500:    # counted from here, so the nearer mate wins
                score += -ply if score > 0 else ply
            if d >= depth and (kind == 0 or kind == 1 and score >= high or kind == 2 and score <= low):
                return score
        if depth >= 3 and not check and not skipped and b.occupied_co[b.turn] & ~(b.pawns | b.kings) and evaluate(b) >= high:
            b.push(chess.Move.null())
            try:
                score = -self.go(b, depth - 3, -high, -high + 1, ply + 1, True)
            finally:
                b.pop()
            if score >= high:
                return high
        top, pick, start, n = -MATE * 2, None, low, 0
        for m in sorted(b.legal_moves, key=lambda m: self.worth(b, m, hint, ply), reverse=True):
            quiet = not b.piece_type_at(m.to_square) and not m.promotion
            b.push(m)
            n += 1
            try:
                if n == 1:
                    score = -self.go(b, depth - 1, -high, -low, ply + 1)
                else:    # the later moves are rarely better, so they get a quicker look first
                    less = 1 if depth >= 3 and n > 4 and quiet and not check else 0
                    score = -self.go(b, depth - 1 - less, -low - 1, -low, ply + 1)
                    if score > low and (less or score < high):
                        score = -self.go(b, depth - 1, -high, -low, ply + 1)
            finally:
                b.pop()
            if score > top:
                top, pick = score, m
            if score > low:
                low = score
            if low >= high:
                if quiet:
                    self.kill[ply] = (m, *self.kill.get(ply, ())[:1])
                    k = m.from_square, m.to_square
                    self.good[k] = min(700_000, self.good.get(k, 0) + depth * depth)
                break
        if not n:
            return -MATE + ply if check else 0
        keep = top + (ply if top > 0 else -ply) if abs(top) > MATE - 500 else top
        self.seen[key] = depth, 0 if start < top < high else 1 if top >= high else 2, keep, pick
        return top

    def calm(self, b, low, high, ply):
        """Looks on until nothing is being taken anymore."""
        self.nodes += 1
        if not self.nodes & 255 and time.time() > self.end:
            raise Late
        score = evaluate(b)
        if score >= high or ply > 40:
            return score
        low = max(low, score)
        takes = [m for m in b.generate_legal_captures()]
        for m in sorted(takes, key=lambda m: self.worth(b, m, None, 0), reverse=True):
            prey = b.piece_type_at(m.to_square) or 1
            if score + VALUE[prey] + 200 < low and not m.promotion:    # even for free it wouldn't help
                continue
            b.push(m)
            try:
                got = -self.calm(b, -high, -low, ply + 1)
            finally:
                b.pop()
            if got >= high:
                return got
            low = max(low, got)
        return low


def think(search, ask):
    b = chess.Board(ask.get("start") or chess.STARTING_FEN)
    for m in ask.get("moves", ()):
        b.push_uci(m)
    book = BOOK.get(" ".join(ask.get("moves", ()))) if not ask.get("start") or ask["start"] == chess.STARTING_FEN else None
    if book:
        return {"move": random.choice(book.split()), "score": 0, "depth": 0}
    search.found = None
    move, score, depth = search.best(b, float(ask.get("seconds", 3)))
    return {"move": (search.found or move).uci() if move else "", "score": score, "depth": depth}


def main():
    search = Search()
    for line in sys.stdin:
        try:
            out = think(search, json.loads(line))
        except Exception as e:
            out = {"move": "", "wrong": f"{type(e).__name__}: {e}"}
        print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
