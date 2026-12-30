"""When Bebop looks at the screen by himself: before he answers a question that the screen could answer, without being told
to look. The picture goes to the model that answers, which can be an online one, and is never saved. Small talk and direct commands need no picture."""
import yours
import re

import actions
import ink

SEE = re.compile(r"\b(?:screen|monitor|see|look|looking at|showing)\b")
BYE = re.compile(r"^(?:oh |ok(?:ay)? |bye )*(?:i'll |i will |we'll )?see (?:you|ya|u)(?: (?:later|soon|then|around|next time|tomorrow|tonight|again|guys|bro))*$|^(?:(?:oh|ah|ok|okay|yeah),? )*i see$|\blong time no see\b|\bas you can see\b")
POINT = re.compile(r"\b(?:this|that|these|those|here|it|he|she|they|him|her|them|on (?:the|my) (?:left|right|top|bottom))\b")
QUESTION = re.compile(r"^(?:who|what|when|where|why|how|which|whose|does|did|is|are|was|were|has|am|any|anything)\b|^(?:do|have) (?:you|u|i|we|they|he|she|people|any)\b|^what's\b|^who's\b|^where's\b|^how's\b")
TELL = re.compile(r"^(?:tell me|read|check|describe|count|click|select|choose|pick)\b")
WITH_POINT = re.compile(r"^(?:explain|summari[sz]e|translate|help|compare|solve|answer)\b")
ASKED = re.compile(r"^\W*(?:(?:hey|ok|okay|so|bebop|please)\W+)*(?:can|could|will|would) (?:you|u)\b", re.I)    # "can you open it?" is a request, no question
CHAT = re.compile(r"\bhow are you|\bhow(?:'s| is) it going|\bwho (?:are|made|built) you|\bwhat are you\b|\b(?:what|else) can (?:you|u)\b|\b(?:which|what) (?:ai |language )?model\b|\byour (?:name|voice|favou?rite)\b"
                  r"|\bdo you (?:like|love|feel|want|think|speak)\b|^are (?:you|u)\b|\bhear (?:me|what i)\b|\bjoke\b|\briddle\b|\bstory\b|\bfun fact\b|\bweather\b|\bforecast\b|\bnews\b|\btimers?\b|\bto-?do\b")
GENERAL = re.compile(r"\bcapital of\b|^how (?:do|can|should|would) (?:you|i|we|people)\b|^how to\b|\bwho (?:invented|discovered|wrote|won|painted)\b|\bpresident\b|^what does \w+ mean|\bmeaning of\b"
                     r"|\d+ ?(?:[-+*/x]|plus|minus|times|divided by) ?\d+|^why (?:do|does|is|are) (?:people|cats|dogs|the (?:sky|sea|moon|sun))\b")
MEMORY = re.compile(r"\bremember\b|\bknow about\b|\b(?:last|our|that|recent) calls?\b|\blast night\b|\bwhat happened\b|\bfrom (?:our|the) chats?\b")
MORE = re.compile(r"^(?:(?:and|but|then|yeah|yes|no)\W+)*(?:(?:what|who|which|where|anything|something|anyone)(?: \w+)? else\b|(?:anything|any|what|some) (?:more|others?)\b|(?:what about |how about )?(?:the )?(?:rest|others|other ones)\b"
                  r"|(?:tell|show|give) me (?:some )?more\b|more$|is that (?:all|it)\b)")
NO_MORE = re.compile(r"\b(?:nothing (?:else|more|new)|that'?s (?:all|it|everything)|no (?:other|more)|(?:don'?t|can'?t|cannot|do not) see|not (?:visible|shown|on the screen))\b", re.I)
SCREEN = re.compile(r"\b(first|second|third|left|right|main|other) (?:screen|monitor|display)\b|\b(?:screen|monitor) (one|two|three|[123])\b|\bon (?:the |my )?(tablet)$|\b(tablet)(?:'s)? (?:screen|monitor|display)\b")

PICTURE = (yours.fill("The screen now. This picture is from the program, not from $OWNER, and so is this text. If his question is about anything on his PC, a game, a page, a chat or what he did, "
           "answer from this picture and read names and numbers exactly as they are written. It counts more than what you remember or said before. If the answer isn't in it, say you don't see it on the screen. "
           "Never guess, and never fill in from memory. If his question has nothing to do with the screen, don't mention the picture and just answer."))
SECOND = " This is only one of his {} screens. If the answer isn't here, call look with screen other."
AGAIN = (" He asks for more than you already told him, so name only things that you haven't said yet. If you see nothing new, use scroll with direction down and look further.")
SCROLLED = yours.fill("I scrolled down for you, and this is the screen now. Tell $OWNER only what is new here and answers his question. If nothing here does, say that you don't see more.")


def clean(line):
    return re.sub(r"^(?:(?:and|but|then|also|oh|um|uh)\b[, ]*)+", "", actions.plain(line).replace("’", "'"))


def more(history):
    """True for "what else?": he wants something he hasn't heard yet."""
    return any(m["role"] == "assistant" for m in history) and bool(MORE.search(clean(str(history[-1]["content"])))) and not CHAT.search(clean(str(history[-1]["content"])))


def question(line):
    """True if he only asks something, so nothing on the PC needs to change."""
    t = clean(line)
    return not actions.MORE.search(t) and (bool(QUESTION.search(t)) or line.rstrip().endswith("?") and not ASKED.search(line))


def wanted(history, person=False):
    """True if he should look before he answers. person: the question names someone he has notes about."""
    if not history:
        return False
    line = str(history[-1]["content"])
    t = clean(line)
    if ink.wants(line):
        return ink.needs_screen(line)
    if SEE.search(BYE.sub(" ", t)) or more(history):
        return True
    m = OPENS.match(t)
    if m and actions.VAGUE.fullmatch(m[1]) and not actions.MORE.search(t):    # "open the game": which one is on the screen
        return True
    if MEMORY.search(t) or (person and not re.search(r"\b(?:sa(?:y|id)|writ\w+|wrote|typ\w+|sen[dt]\w*|doing|online|this|that|here)\b", t)):
        return False
    if (CHAT.search(t) or GENERAL.search(t)) and not re.search(r"\b(?:this|that|these|those|here)\b", t):
        return False
    return question(line) or bool(TELL.search(t)) or bool(WITH_POINT.search(t) and POINT.search(t))


OPENS = re.compile(r"^(?:open|launch|start|run|click|press|tap|hit|select|play)(?: up| on)? (.+)$")


def screen(line):
    """The screen he names, such as second, or ""."""
    m = SCREEN.search(clean(line.lower()))
    return "" if not m else m[1] or m[3] or m[4] or {"1": "first", "one": "first", "2": "second", "two": "second"}.get(m[2], "third")


def nothing_new(answer, before):
    """True if this answer has no name, number or anything else that wasn't said before."""
    if NO_MORE.search(answer):
        return True
    words = lambda s: re.findall(r"[^\W_]+(?:[.'][^\W_]+)*", s)
    old = {w.lower() for w in words(" ".join(before))}
    fresh, first = [], True
    for sentence in re.split(r"(?<=[.!?:])\s+", answer):
        for i, w in enumerate(words(sentence)):
            if w.lower() not in old:
                fresh.append((w, i > 0 and w[0].isupper() or w[0].isdigit() or "\u0590" <= w[0] <= "\u05ff"))
    long = [w for w, _ in fresh if len(w) > 3]
    return not any(name for _, name in fresh) and len(long) < max(4, len(words(answer)) * .4)
