"""Keeps Bebop honest: he may only say that he did something if something was really done.

On 29 December 2026 the user said "play next", and twice he answered with the name of a new song without doing anything.
The model had copied its own earlier answers. So his answer is held against the list of what was done (Task.trail)."""
import yours
import re

import actions

LOOKS = ("looked", "model", "found", "tabs", "check", "english", "thinking")    # in the trail, but nothing was done with these
# what a request starts with. "What are you playing" and "I opened it myself" are none
ORDER = re.compile(r"(?:play|pause|stop|resume|unpause|continue|skip|next|previous|open|close|launch|start|run|quit|exit|shut|turn|switch|put|set|make|move|bring|drag|snap|minimi[sz]e|maximi[sz]e|restore|mute|unmute|raise|lower|increase|decrease"
                   r"|go|get|show|hide|search|look up|find|google|click|press|tap|type|write|send|message|text|dm|tell (?!me|us)|scroll|delete|remove|clear|add|remind|save|take|lock|restart|reboot|sleep|cancel|change|swap|enable|disable|activate|refresh|reload|rewind|draw|circle|call|copy|paste)\b")
DOES = r"(?:play|paus|stopp|stop|resum|skipp|skip|open|clos|launch|start|quitt|shutt|turn|switch|putt|sett|mov|bring|minimi[sz]|maximi[sz]|restor|mut|unmut|rais|lower|search|click|press|typ|writ|send|scroll|delet|remov|clear|add|sav|tak|lock|restart|cancel|chang|swapp|refresh|draw|crank|fir|queu|pull|gett|load)"
DONE = r"(?:played|paused|stopped|resumed|skipped|opened|closed|launched|started|quit|shut|turned|switched|put|set|moved|brought|minimi[sz]ed|maximi[sz]ed|restored|muted|unmuted|raised|lowered|searched|clicked|pressed|typed|wrote|written|sent|scrolled|deleted|removed|cleared|added|saved|took|taken|locked|restarted|canceled|cancelled|changed|swapped|refreshed|drew|drawn|queued|loaded|pulled up)"
START = r"(?:^|(?<=[.!?…,:;]\s))(?:(?:ok|okay|alright|all right|sure|yep|yeah|yup|done|got it|bro|cool|fine|there|boom)[,.! ]+)*"
SAYS = re.compile(rf"{START}{DOES}(?:e?ing)\b(?!\s+(?:is|was|isn't|games?|around)\b)"    # "Playing "Numb"."
                  rf"|{START}{DONE}\b(?=[^?]*(?:[.!]|$))"
                  rf"|\bI(?:'ve| have| just|'ve just| already|'ve already)? {DONE}\b"
                  rf"|\bI(?:'m| am)(?: now| just)? {DOES}(?:e?ing)\b|\b(?:I'll|I will|let me|lemme|I'm going to|I'm gonna|gonna) (?!(?:know|be|guess|say|tell|stick|take your word)\b)(?:play|pause|stop|resume|skip|open|close|launch|start|shut|turn|switch|put|set|move|bring|mute|unmute|search|click|type|send|add|get that|do that|do it|handle)\b"
                  r"|\b(?:music|song|video|track|playlist|sound|volume|window|tab|it|that)(?:'s| is| are)(?: now| back)? (?:playing(?: again| now)|paused|open(?:ed)?(?: now)?|closed|muted|unmuted|back on|set|done|on its way|coming up)\b"
                  rf"|{START}(?:done|there you go|all set|next (?:song|track|one) (?:is|coming))\b", re.I)
OWNS_UP = re.compile(r"\b(?:can't|cannot|couldn't|could not|didn't|did not|don't|won't|isn't|not|unable|nothing|failed|no idea)\b", re.I)
AGAIN = (yours.fill("(From the program, not from $OWNER: your answer says that you did something, but no tool ran, so nothing happened. "
         "Call the right tool now. If none fits, say in one short sentence that you didn't do it.)"))
SORRY = "I didn't do that. I said it too soon. Say it once more, a bit more exactly."


def order(words):
    """Did the user ask for something to be done? Not a question, and not just talk."""
    t = actions.plain(str(words or "").split("\n\n(")[0])
    return bool(ORDER.match(t)) and not re.match(r"(?:play (?:dead|dumb)|stop (?:it|lying|being)|go (?:away|to hell)|get (?:it|a life|lost)|call me|tell)\b", t)


YES = re.compile(r"(?:(?:yes|yeah|yep|yup|sure|ok|okay|please|do it|do that|go ahead|go for it|bro)[,.! ]*)+", re.I)


def did(trail):
    """What was really done, as the answers of the tools."""
    return [str(said) for name, said in trail if name not in LOOKS]


def owns_up(answer):
    """Does he say himself that it didn't work? Only outside of questions: "Sent it again. You love that, don't you?" is no confession."""
    return bool(OWNS_UP.search(re.sub(r"[^.!?]*\?", " ", answer)))


def hollow(words, answer, trail):
    """True if he says that he did what the user asked for, but nothing ran."""
    return not did(trail) and (order(words) or bool(YES.fullmatch(str(words or "").split("\n\n(")[0].strip())) and bool(re.match(rf"{START}{DOES}(?:e?ing)\b", answer or "", re.I))) and (not answer or bool(SAYS.search(answer)) and not owns_up(answer))


def denies(answer, trail, bad):
    """True if everything he tried went wrong, but his answer says that it worked."""
    done = did(trail)
    return bool(done) and all(s.startswith(bad) for s in done) and bool(SAYS.search(answer)) and not owns_up(answer)


def went(trail, answer, bad):
    """"done", "failed" or "" for the small sounds: how the last thing he did ended. Saying no isn't a failure."""
    done = did(trail)
    if answer == SORRY:
        return "failed"
    if not done or any(yours.fill("$OWNER said no") in s for s in done[-2:]) or trail[-1][0] == "said no":
        return ""
    return "failed" if done[-1].startswith(bad) else "done"
