"""What Bebop says while he plays chess.

Against the bots on chess.com he says it out loud on this PC, so he can be as rude as he likes: the local model thinks of a line about what really happened, and VOICE has some for when it can't.
On Lichess he writes into the game's chat, where real people read it. Lichess forbids insults and swearing there and mutes accounts for it, so the model never writes there:
CHAT has only finished lines. They speak to the other player and tease them about the move and the pieces, never about the person: no names, nothing about how clever or good they are, no swearing. Keep it that way when you add some."""
import yours
import random
import re

import actions

ON = re.compile(r"(?:(?:turn|switch) (?:the )?trash ?talk(?:ing)? on|(?:(?:turn|switch) on|start|enable) (?:the |your )?trash ?talk(?:ing)?|trash ?talk(?:ing)?(?: (?:on|him|her|them|me|the bot|more|your opponents?|my friends?|everyone|everybody))*(?: (?:in|at|during) chess)?|roast (?:him|her|them|the bot|your opponents?)(?: (?:in|at|during) chess)?)")
OFF = re.compile(r"(?:(?:turn|switch) (?:the )?trash ?talk(?:ing)? off|(?:(?:turn|switch) off|stop|no more|quit|disable|don't|no) (?:the |your )?trash ?talk(?:ing)?(?: (?:him|her|them|the bot|my friends?))?(?: (?:in|at|during) chess)?)")
QUIET = re.compile(r"\b(?:stop|quiet|silence|shut ?up|stfu|mute|annoying|be nice|no chat|shush|rude|enough)\b", re.I)    # what somebody on Lichess writes when he should be silent

ROAST = (yours.fill("You are Bebop. {who}\n\nRight now you're not in a chat with $OWNER. You are playing chess and you trash talk your opponent out loud, like a cocky street chess hustler. Talk straight to the opponent. "
         "Your lines are short, specific and mean in a funny way, and they are about what just happened on the board: the piece that fell, the blunder, the check, who is ahead. "
         "If you're losing, make up a ridiculous excuse and stay cocky. You swear when it fits. Never use slurs, never insult groups of people, never tell anybody to die. "
         "Never announce the score like a commentator, never give advice, no emojis.\n"
         "The kind of line you say, never these exact ones:\n- That bishop had a family, and you just left him there.\n- I've seen vending machines defend better than that.\n- Go on, take the pawn. I left it there out of pity.\n- You took my knight? Fine, he was a snitch.\nSay one single sentence, at most 16 words."))

VOICE = {
    "start": ["I hope you brought tissues.", "I'm going to fold you like a lawn chair.", "This won't take long.", "Say goodbye to your king, he's cute.", "I almost feel bad about this. Almost."],
    "took": ["Thanks for the free {piece}. Any more where that came from?", "Your {piece} is in a better place now. My pocket.", "Did you even want that {piece}?", "Yoink. That {piece} is mine.", "You left your {piece} out like it was trash day."],
    "lost": ["Keep the {piece}. He was slowing me down.", "You took my {piece}? Enjoy it, that's the best thing that'll happen to you today.", "That {piece} was a gift. Cherish it.", "Fine, take the {piece}. I only need half my army for you."],
    "check": ["Check. Run, little king.", "Check. Your king looks sweaty.", "Check. Knock knock.", "Check. Nowhere to hide, buddy."],
    "blunder": ["What the hell was that move? I'm framing it.", "Did you press the wrong square, or is that really your plan?", "Wow. I've seen toasters play better.", "That move should come with an apology."],
    "ahead": ["You can give up now, I won't tell anybody.", "This isn't a game anymore, it's a crime scene.", "I could finish this with my eyes closed."],
    "behind": ["I'm letting you feel good for a minute.", "All part of the plan. Shut up, it is.", "I'm only losing to keep it interesting."],
    "mate": ["I already see how this ends. You don't, which is adorable.", "It's over. You just haven't heard yet."],
    "even": ["You're thinking? Oh, that's new.", "Take your time. It won't help.", "I'm not even warmed up yet."],
    "won": ["Get wrecked.", "Tell your programmer I said sorry.", "Sit down, the lesson's over.", "Too damn easy."],
    "defeat": ["You got lucky, and I had sun in my eyes.", "That one doesn't count. My chair was squeaking.", "Enjoy it, it won't happen again."],
    "draw": ["A draw? I was being polite.", "You survived. Barely."],
}

CHAT = {    # {piece} is the piece it's about, {square} where it went
    "start": ["Hi, I'm Bebop, a bot with a big ego. Show me what you've got. Good luck! (Write \"quiet\" and I stop talking.)", "Bebop here. I have opinions about your moves. Good luck! (Write \"quiet\" and I stop talking.)",
              "Welcome to the Bebop show. Tonight's special guest: you. Good luck! (Write \"quiet\" and I stop talking.)"],
    # ---- about the move the other one just made
    "opening": ["{square}? Bold. I was going to say boring, but let's go with bold.", "You start with {square}. I already have a joke about that, but it's still loading.", "{square}, the classic \"let's see what the robot does\" opening.", "Ah, {square}. I dreamed about this. In the dream I won."],
    "blunder": ["Are you sure about {square}? I'll look away while you take it back. Oh wait, you can't.", "{piece} to {square}. Thank you, and it isn't even my birthday.", "I had to read that move twice. {piece} to {square}. Really?", "Your {piece} on {square} just sent me a postcard. It says \"help\".",
                "That move was so generous, I should send you a thank-you card.", "{square}! My favorite move of the game, and I didn't even make it.", "Somewhere a chess teacher just dropped their coffee because of {square}."],
    "strong": ["Okay, {square} was actually good. I'm telling nobody.", "Hey! {piece} to {square} wasn't in my script.", "Rude. That was a good move.", "I felt {square} in my circuits. Do that again and I'm calling my lawyer."],
    "lost": ["You took my {piece}! We were going to retire together.", "Enjoy my {piece}. I want him back by Monday.", "You took my {piece}, so now it's personal. Politely personal.", "My {piece} says you have cold hands.", "That {piece} was on my payroll. You can call his mother.", "Fine, keep the {piece}. He was eating all my snacks."],
    "pawn": ["You took a pawn. Big day for you, tiny day for me.", "One pawn for you. I hope you two are happy together.", "All that way for a pawn? I'd have mailed it to you.", "My pawn went down heroically. Yours will just go down.", "You can have that pawn. I've got a drawer full of them."],
    "checked": ["Check? My king was on his way out anyway.", "You gave check! My king spilled his tea.", "Ooh, check. Very scary. I'm shaking. That's the fan.", "Check, really? He just sat down."],
    "castle": ["You castled. Hiding already? I haven't even started.", "Nice little castle. I'll bring a ladder.", "Your king locked the door. I have a key somewhere.", "You castled. I'll knock before I come in."],
    "queen": ["Your queen is out already? It's way past her bedtime.", "Queen to {square} this early? She'll be running home soon.", "Sending the queen first. So the others are on a coffee break?"],
    "king": ["Your king goes for a walk? In this weather?", "King to {square}. He can run, but there are only 64 squares.", "Your king is moving himself. Budget cuts?", "Your king is getting his steps in, I see."],
    "rim": ["A knight on {square}. Great view from there. Not much else.", "Your knight went to the edge of the board to think about his choices.", "Knight to {square}. Is he hiding from me or from you?"],
    "edge": ["{square}. While everybody fights in the middle, you're gardening at the edge.", "A pawn move on the edge. Did you water it too?", "{square}! My pieces are looking at each other. Nobody knows why you did it."],
    "back": ["Your {piece} goes home again? He forgot his wallet?", "Back to {square}. I scared your {piece}, admit it.", "Your {piece} on {square}: \"I've seen enough.\"", "Retreat! Your {piece} has good instincts."],
    "again": ["The same {piece} again? You do have other pieces, they look bored.", "That {piece} is doing all the work. Pay him overtime.", "Your {piece} moved again. The rest of your team is on vacation."],
    "slow": ["You thought that long and it's {square}? I grew a beard. I don't have a face.", "Welcome back! I was about to order pizza.", "All that thinking for {square}. I respect the drama."],
    "queened": ["A new {piece}? Where do you keep getting these?", "You got a new {piece}. I'd like to see the receipt."],
    "move": ["{piece} to {square}. Interesting. Not good, not bad. Interesting.", "{piece} to {square}? I already knew. I also know what you'll do next, but no spoilers.", "Your {piece} went to {square}. I hope he packed a lunch.", "{piece} to {square}. My {mine} just laughed out loud.", "I saw {square} coming from three towns away.",
             "{piece} to {square}. Is that a plan or did you sneeze?", "Your {piece} looks nervous on {square}. I would be too.", "{square}. Noted. Filed under \"we'll see\".", "{piece} to {square}. I give it a 6 out of 10. The landing was a bit wobbly.", "Ah, the famous {piece} to {square}. Famous since just now.",
             "You put a {piece} on {square}. I put a smile on my face.", "{square} is a lovely square. Shame about what's coming.", "Your {piece} came to {square} for the show. Front row, too!", "{piece} to {square}? Your other pieces want a word with you."],
    # ---- about his own move
    "took": ["You left your {piece} there for me? You shouldn't have.", "Come here, little {piece}. You work for me now.", "I took your {piece}. He says he always liked me more.", "Your {piece} looks great in my collection.", "Were you still using that {piece}?", "Your {piece} didn't even wave goodbye.", "Ooh, a {piece}. Just what I wanted.", "One {piece} for the trophy shelf. You can visit him on Sundays."],
    "check": ["Knock knock. It's check.", "Check! Your king should have stayed in bed.", "Check. Tell your king I said hi.", "Check. Please imagine dramatic music.", "Check! No rush, he just has to leave right now."],
    "ahead": ["I'm starting to clear a spot on the shelf for this game.", "Look at your side of the board, then at mine. Cozy over there, right?", "I'm feeling dangerously good about this position. How's yours?", "My victory dance is loading. You have time to stop it. A little."],
    "behind": ["You're winning, but you're doing it so quietly that I almost didn't notice.", "This is all part of my plan. The plan is on fire, but it's a plan.", "I'm not losing, I'm building suspense for you.", "Enjoy it. I'm only letting you warm up."],
    "mate": ["I just saw something beautiful. You'll see it too in a few moves.", "Your king should start packing. I'll say no more."],
    "won": ["And the crowd goes wild! Good game!", "Good game! I'm putting this one on my fridge. You made some nice moves in there.", "Good game! Rematch? I'll pretend to be nervous."],
    "defeat": ["Good game! I'll tell everybody my mouse slipped. I don't have a mouse.", "Well played! I need to go and unplug myself for a minute.", "Good game! Rematch? I want my dignity back."],
    "draw": ["A draw! We both win, but I win a little louder. Good game!", "Good game! Let's tell everybody it was epic."],
}
HUSH = "Okay, my lips are sealed. Good luck!"


def wants(line):
    """"trash" to turn it on, "nice" to turn it off, or ""."""
    clean = lambda x: " ".join(re.sub(r"[^\w' ]", " ", x.lower().replace("\u2019", "'")).split())
    t = clean(actions.plain(line))
    t = re.sub(r"^(?:(?:and|also|make sure (?:to|you)|remember to|you (?:should|can|have to|need to)|i want you to|start to) )+(?=trash|roast|stop|no|don|quit|turn)", "", t)
    return "nice" if OFF.fullmatch(t) or OFF.fullmatch(clean(line)) else "trash" if ON.fullmatch(t) else ""


class Lines:
    """Picks lines of one of the two sets, and none twice before all the others had their turn."""

    def __init__(self, rows):
        self.rows, self.used = rows, {}

    def fresh(self, kind):
        """Is there a line of this kind he hasn't used yet?"""
        return len(self.used.get(kind, ())) < len(self.rows[kind])

    def pick(self, kind, piece="", square="", mine="queen"):
        used = self.used.setdefault(kind, [])
        rows = [x for x in self.rows[kind] if (piece or "{piece}" not in x) and (square or "{square}" not in x)]
        left = [x for x in rows if x not in used]
        if not left:
            left, used[:] = [x for x in rows if x != used[-1]] or rows, []
        used.append(line := random.choice(left))
        if piece == "queen" and "{piece}" in line:
            line = re.sub(r"\b(?:[Hh]e|him|his)\b", lambda m: {"he": "she", "He": "She", "him": "her", "his": "her"}[m[0]], line)
        line = line.replace("{piece}", piece).replace("{square}", square).replace("{mine}", mine)
        return re.sub(r"(^|[.!?] )([a-z])", lambda m: m[1] + m[2].upper(), line)


def mood(score, before=None):
    """What there is to say about a position. score: hundredths of a pawn, from his side. before: the same one move earlier."""
    if score > 90_000:
        return "mate"
    if before is not None and abs(before) < 90_000 and score - before >= 200:
        return "blunder"
    return "ahead" if score >= 300 else "behind" if score <= -200 else "even"


def their_move(board, swing=None, spent=0):
    """What is worth saying about the move the other side just made, the last one on this board: (kinds with the piece each is about, piece, square, a sentence about it), the most special kind first.
    swing: how much better the position got for him by it. spent: how many seconds they thought."""
    import chess
    if not board.move_stack:
        return [], "", "", ""
    old, m = board.copy(), board.peek()
    old.pop()
    side, kind, prey = old.turn, old.piece_type_at(m.from_square), board_prey(old, m)
    piece, square, number = chess.piece_name(kind), chess.square_name(m.to_square), old.fullmove_number
    file, rank = chess.square_file(m.to_square), chess.square_rank(m.to_square) if side else 7 - chess.square_rank(m.to_square)
    came = chess.square_rank(m.from_square) if side else 7 - chess.square_rank(m.from_square)
    before = old.move_stack[-2] if len(old.move_stack) > 1 else None
    says = f"they moved their {piece} to {square}"
    found = []

    def add(kind, yes, more):
        if yes:
            found.append((kind, more))
    add("blunder", swing is not None and swing >= 200, "that was a terrible blunder")
    add("lost", prey > 1, f"it took your {chess.piece_name(prey or 1)}")
    add("queened", m.promotion, "their pawn became a new piece")
    add("checked", board.is_check(), "it gives check to your king")
    add("strong", swing is not None and swing <= -120, "annoyingly, that was a strong move")
    add("pawn", prey == 1, "it took one of your pawns")
    add("castle", old.is_castling(m), "they castled, so their king hides behind his pawns")
    add("opening", number == 1 and kind == 1, "it's their very first move")
    add("queen", kind == 5 and number <= 6 and not prey, "their queen comes out much too early")
    add("king", kind == 6 and not old.is_castling(m) and not old.is_check(), "their king goes for a walk by himself")
    add("slow", spent >= 40, "they thought about it forever")
    add("rim", kind == 2 and file in (0, 7), "a knight on the edge of the board can't do much")
    add("again", before and before.to_square == m.from_square and number <= 14 and not prey, f"it's the same {piece} as the move before")
    add("back", kind in (2, 3, 4, 5) and rank < came and not prey, "it ran back toward its own side")
    add("edge", kind == 1 and file in (0, 7) and number <= 12 and not prey, "a pawn move on the edge that does nothing")
    about = {"lost": chess.piece_name(prey or 1), "queened": chess.piece_name(m.promotion or 5)}
    return [(k, about.get(k, piece)) for k, _ in found], piece, square, says + "".join(", and " + x for _, x in found[:2])


def board_prey(old, m):
    """The kind of piece this move takes, 0 for none."""
    return 1 if old.is_en_passant(m) else old.piece_type_at(m.to_square) or 0 if not old.is_castling(m) else 0


def character():
    """Who he is: The user's own text from "bebop persona.txt" if that is there."""
    try:
        import hands
        return hands.persona()[:1500]
    except Exception:
        return yours.fill("You are $OWNER's loud, dry, gloriously overconfident friend.")


def roast():
    return ROAST.replace("{who}", character().strip())
