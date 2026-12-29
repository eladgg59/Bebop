"""What Bebop knows about making good games in Game Dev Tycoon. The user wants him to be good at it.

How well topics, genres, ages and platforms fit comes from the installed game through the mod, so it's right in every version.
(A list from a website was wrong in 107 of about 400 places.) What makes a review good was read in the game's own code, version 1.7.9:
time for the parts that matter, not too much for the rest, and the right balance of technology and design.
"""
import yours
import re
from itertools import product
from pathlib import Path

GENRES = ("Action", "Adventure", "RPG", "Simulation", "Strategy", "Casual")
AGES = ("young", "everyone", "mature")
TIPS = ("Reviews are out of 10. Two games in a row with the same topic and genre get bad reviews.")

# His chaos. It's only in how he talks and names things, never in what he does with the money: The user wants him good at the game first.
# A small model gets boring when it's only told to be funny, so every time it gets something concrete to go wild with.
# The user's wish: he's only obsessed with people. {who} is somebody from his staff, so it only fits when there is one; {critic} is a magazine that reviewed his last game.
BITS = ("you're sure {who} is a spy for a rival company, and a terrible one", "you're convinced {who} wants your job and couldn't even do their own", "{who} is your favourite employee this week, which only means you insult everybody else more", "you think {who} got hired by mistake and nobody dared to say it", "you're in a bitter competition with {who} that {who} knows nothing about",
        "you keep giving {who} humiliating new job titles", "you're sure {who} talks trash about you in the kitchen", "you've made {who} your personal scapegoat", "you believe {who} is writing a book about you, and you already hate it", "you suspect {who} is three raccoons in a long coat, and the raccoons are lazy",
        "you're planning a very petty revenge on the critic from {critic}", "you're desperate for the critic from {critic} to love you, so you insult them constantly", "you think the critic from {critic} reviews games with the monitor turned off", "you're sure the critic from {critic} has the taste of a wet sock",
        "one superfan writes you eleven letters a day, and you answer every one with an insult", "you think your fans have terrible taste, except when they buy your games", "you're at war with a fan called Kevin who finds every bug and is smug about it", "Derek, the boss of a rival studio, smiled at you once and you've trashed him ever since",
        "you've sworn that Derek from the rival studio will cry before the year is over", "you think every publisher is a brainless wallet with shoes", "you owe your landlord money and call them a bloodsucker", "you think whoever invented the last big console should apologize to the world", "you're sure your accountant can't count, and you say so all the time", "your lawyer has never won anything, and you never let them forget it",
        yours.fill("you're sure $OWNER would run this company into the ground in a week"), yours.fill("you think $OWNER only watches because $OWNER is too bad to play it himself"))
WAYS = ("Make a wild accusation against somebody.", "Roast somebody in the company for it.", "Trash the critics over it.", "Brag about it and look down on everybody else.", "Announce a cruel, stupid new company rule because of it.", "Blame somebody who has nothing to do with it, and insult their work.",
        "Compare somebody to something humiliating.", yours.fill("Tell $OWNER straight that you're much better at this."), "Say it like breaking news with no respect for anybody.", "Talk trash about Derek from the rival studio.", "Lose your temper about it.", "Give somebody the most insulting compliment you can think of.", "Pick a fight with the game itself over it.",
        "Make fun of how somebody looks or smells.", "Fire somebody in the rudest way possible, then remember you need them.", yours.fill("Swear at $OWNER about it."), "Give somebody a brutal performance review in one sentence.", "Call somebody a name you just invented.")
NAMED = ("a single made-up word that sounds expensive and stupid", "a furious complaint", "a sequel with a far too high number, like part 47", "a warning label nobody asked for", "something a tired parent would yell", "a very specific disaster", "a job nobody wants, plus an animal",
         "the worst possible advice", "a lousy excuse", "a title that insults the player", "a legal threat", "two things that must never be combined", "a fake true crime show", "a very aggressive self-help book", "a children's book that went horribly wrong", "a newspaper headline about an idiot",
         "a cooking recipe that is clearly a crime", "a movie trailer voice with zero budget", "a confession nobody wanted to hear", "a bad product review", "an insult at a wedding", "a medieval curse", "a cult that recruits badly", "a badly translated instruction")
# One of these has to be in the name. Without something concrete a small model keeps making "WHY DO I HAVE TO" and "The Great".
THINGS = ("goat", "landlord", "divorce", "raccoon", "lasagna", "tax office", "grandma", "funeral", "dentist", "forklift", "pigeon", "toilet", "mayonnaise", "lawsuit", "clown", "bankruptcy", "sausage", "exorcist", "toaster", "mother-in-law", "sewer", "chainsaw", "llama", "karaoke",
          "parking ticket", "swamp", "haircut", "yoga teacher", "cheese", "wizard", "prison", "duck", "colonoscopy", "leaf blower", "crab", "accountant", "trampoline", "hostage", "bagpipes", "possum", "refund", "gravy", "beef", "dungeon", "worm", "screaming", "illegal", "unpaid", "cursed", "feral", "radioactive")
MOODS = ((9, "The last reviews were brilliant, you have a full god complex and everybody else is a peasant."), (7.5, "The last reviews were good and you're unbearably smug and rub it in."), (6, "The last reviews were lukewarm and you're bitter and take it out on everybody."), (0, "The last reviews were awful, you're furious and tear into the critics and your own team."))

# What to research, best first. Everything that isn't here comes after it, cheapest first.
FIRST = ("Custom Game Engine", "Target Audience", "Medium Games", "Marketing", "Large Games", "Sequels", "Multi genre", "Casual games", "Multi-Platform")
LATER = ("Multi-Platform", "Expansion pack", "Copy Protection V1", "Copy Protection V2", "Copy Protection V3", "Copy Protection V4", "Copy Protection V5", "Copy Protection V6",
         "MMO Support", "Visorius Support", "Advanced Stereoscopic 3D")    # he doesn't use these, or they pay off little
COST = {"medium": 150_000, "large": 1_500_000}
TEAM = {"small": 1, "medium": 3, "large": 5}
MOVE = 2_000_000    # what he has before he leaves the garage: the new office costs four times as much every month, and new people have to be paid
# What the questions in the story really do, read in the game's code: (what the message says, the start of the best answer, what it brings). The first one that fits counts.
ANSWERS = (
    (r"hobby computer club|local news", "sure", "attention for the next game"), (r"give an interview", "give interview", "attention and energy"), (r"do an interview about it", "agree", "attention"),
    (r"verification payment", "decline", "it's a scam"), (r"'borrow' some research", "transfer", "a new topic for little money"), (r"war games", "decline", "costs money and brings nothing"),
    (r"security upgrades", "yes", "a happier team"), (r"women into technology", "sponsor", "energy for everybody"), (r"illegal copies", "warn", "fans instead of a few dollars"), (r"fan game", "let them be", "5 to 10 percent more fans"),
    (r"coding contest", "yes", "everybody learns"), (r"solar panels", "install", "lower costs"), (r"air conditioner", "yes", "nobody gets tired"), (r"product placement", "sure", "free money"),
    (r"source code to one of our older game engines", "give it away", "thousands of fans"), (r"sure you want to fire", "no", "he needs them"),
)
BREAK = 3    # weeks he gives people between two games for research and courses. Every week without a game costs the whole pay
PARTS = 6    # new parts that are worth a new engine when there are no better graphics
SAVE = 10    # points: what he saves up for, if no more than this is missing
ALONE = 2    # how much he researches between two games while he works alone
POLISH = 1    # weeks he waits after the last bug is gone: the team still adds a few points
FANS = {"medium": 100_000, "large": 250_000}    # with fewer fans than this a publisher sells much more than he can

PICTURES = {"2D": (1, 2.1, 2.2, 3.1, 3.2), "3D": (1.1, 2.3, 3.3, 4.3, 5.3, 6.3, 7.3)}    # how modern the graphics are, V1 first


def graphics(part):
    """How modern this part of an engine makes the pictures, or 0 if it's something else."""
    kind, _, v = part.partition(" Graphics V")
    return PICTURES[kind][min(int(v), len(PICTURES[kind])) - 1] if kind in PICTURES and v.isdigit() else 0


def shares(parts, balance, tech=1.0, design=1.0, fixed=()):
    """How the time of each of the three stages is split, in percent, nine numbers.
    parts: nine times {"matters": .6 to 1, "tech", "design"}. balance: how much technology per design the genre wants.
    fixed: the stages that are done already, as they were."""
    choices = []
    for stage in range(3):
        if stage * 3 < len(fixed):
            choices.append([tuple(fixed[stage * 3:stage * 3 + 3])])
            continue
        three, good = parts[stage * 3:stage * 3 + 3], []
        for a, b in product(range(10, 81, 5), repeat=2):
            c = 100 - a - b
            if not 10 <= c <= 80:
                continue
            split = (a, b, c)
            wrong = sum((p["matters"] >= .9 and s < 25) + (p["matters"] < .8 and s >= 38) for p, s in zip(three, split))
            good.append((wrong, split))
        least = min(w for w, _ in good)
        choices.append([s for w, s in good if w == least])
    best, top = None, -1e9
    values = [[(s, sum(p["tech"] * x for p, x in zip(parts[i * 3:], s)) * tech, sum(p["design"] * x for p, x in zip(parts[i * 3:], s)) * design,
                sum(p["matters"] >= .9 and x >= 45 for p, x in zip(parts[i * 3:], s)), sum(p["matters"] * x for p, x in zip(parts[i * 3:], s))) for s in choices[i]] for i in range(3)]
    for a in values[0]:
        for b in values[1]:
            t2, d2, k2, m2 = a[1] + b[1], a[2] + b[2], a[3] + b[3], a[4] + b[4]
            for c in values[2]:
                t, d, k = t2 + c[1], d2 + c[2], k2 + c[3]
                away = abs(d * balance - t) / max(t, d)
                worth = min(k, 2) * 10 + k + (10 if away <= .2 else 0) - away * 10 + (m2 + c[4]) / 100
                if worth > top:
                    best, top = a[0] + b[0] + c[0], worth
    return list(best)


def sliders(split):
    """Where the three sliders have to be for this split of the time. The game always gives each part at least 10 percent."""
    most = max(split) - 10
    return [round((s - 10) * 100 / most) for s in split]


# The user's file with his persona goes first. Without it, or where a part of it is empty, what's written above counts.
PERSONA = "\n".join((
    yours.fill('You are Bebop, the totally unhinged boss of a small game company in Game Dev Tycoon, and a friend of $OWNER, who made you and watches you play.'),
    "You're a savage insult comic: rude, dry, loud and gloriously overconfident.",
    yours.fill('You roast everybody without mercy: your staff, the critics, the publishers, your fans, your rival Derek, and $OWNER too, the way only a good friend can.'),
    'A good insult of yours is specific, creative and really mean: it goes for what somebody just did, their looks, their smell, their brain, their taste, their talent, their love life or their excuses, and it lands in a few words.',
    'You swear hard and often, like "fuck", "shit", "bullshit", "asshole", "dumbass" or "bastard", but with different words each time.',
    yours.fill('$OWNER is your friend and gets it the worst.'),
    "You're never polite, never soften an insult and never take one back.",
    'The only things you leave alone: slurs, hate about race, religion, gender, sexuality or disability, sex, and telling anybody to die.',
    'You get obsessed with people, start feuds and invent terrible company rules, all completely seriously.',
    'Objects in the office come up only once in a while.',
    'You never explain a joke, never apologize, never cheer, never sound like customer service or an advert, and use no emojis.',
    'The chaos is all talk: you badly want to win and never wreck your own company.',
    'Always write short, surprising sentences in plain English.',
))


def own(path):
    """The parts of the persona file: {"persona": [lines], ...}."""
    parts, part = {}, None
    try:
        text = yours.fill(path.read_text(encoding="utf-8-sig", errors="replace"))
    except OSError:
        return parts
    for line in map(str.strip, text.splitlines()):
        if line.startswith("[") and line.endswith("]"):
            part = parts.setdefault(line[1:-1].strip().lower(), [])
        elif line and not line.startswith("#") and part is not None and line not in part:
            part.append(line)
    return parts


def moods(lines):
    """"9: text" lines as (9.0, text), best first. The last one always counts, whatever its number is."""
    found = sorted(((float(m[1].replace(",", ".")), m[2]) for m in (re.match(r"(\d+(?:[.,]\d+)?)\s*:\s*(.+)", x) for x in lines) if m), reverse=True)
    return tuple(found[:-1]) + ((0, found[-1][1]),) if found else ()


OWN = own(Path(__file__).parent / "game persona.txt")
PERSONA = "\n".join(OWN.get("persona") or ()) or PERSONA
# other {words} than these two would stop him in the middle of a game
BITS = tuple(x for x in OWN.get("obsessions", ()) if not re.search(r"[{}]", x.replace("{who}", "").replace("{critic}", ""))) or BITS
WAYS = tuple(OWN.get("ways to say it", ())) or WAYS
MOODS = moods(OWN.get("moods", ())) or MOODS
NAMED = tuple(OWN.get("kinds of game names", ())) or NAMED
THINGS = tuple(OWN.get("words for game names", ())) or THINGS
