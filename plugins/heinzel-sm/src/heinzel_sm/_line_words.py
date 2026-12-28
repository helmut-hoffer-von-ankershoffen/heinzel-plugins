"""What the person reads of the line, in German or in English.

An answer of the option is always one of these sentences, never a claim that something was done: hz asks an AI once more
when its answer reads like a deed, and these do not. The real answer comes later, word for word.
"""

import re
from collections.abc import Iterable
from datetime import datetime
from typing import Final

LAST: Final = 5
"""So many of the newest typed messages decide the language."""
_LETTERS: Final = 80
"""So much of a message stands above its answer."""
_GERMAN_WORDS: Final = (
    "aber als also am auch auf aus bei bin bis bist bitte da dann das dass dein deine dem den der des die dir doch du "
    "ein eine einen einer es für gibt gut habe haben hast hat heute hier ich ihr im ist ja jetzt kann kannst kein "
    "keine können mach machen mal man mehr mein meine mich mir mit morgen muss nach nein nicht nichts noch nur nun ob "
    "oder ohne schon sehr sein sich sie sind so soll sollte über um und uns vom von vor wann warum was weil wenn wer "
    "werden wie wieder will wir wird wo zu zum zur"
)
_ENGLISH_WORDS: Final = (
    "a about after all also an and any are as at back be because but by can could did do does don't for from get give "
    "go good had has have he here how i if in into is it it's its just let like make me more my need new no not now "
    "of off on one or our out please put say see she should show so some take than thank thanks that the them then "
    "there they this to today tomorrow up us use want was we what when where which who why will with would yes you "
    "your"
)
_BOTH: Final = frozenset(_GERMAN_WORDS.split()) & frozenset(_ENGLISH_WORDS.split())
_GERMAN: Final = frozenset(_GERMAN_WORDS.split()) - _BOTH
_ENGLISH: Final = frozenset(_ENGLISH_WORDS.split()) - _BOTH
_MONTHS_GERMAN: Final = "Januar Februar März April Mai Juni Juli August September Oktober November Dezember"
_MONTHS_ENGLISH: Final = "January February March April May June July August September October November December"

NOT_WRITTEN: Final = (
    "The line can't be written on this Mac, so your words did not get through. Write them in the Claude chat.",
    "Die Leitung lässt sich hier nicht beschreiben, deine Worte kamen nicht an. Schreib sie in den Claude-Chat.",
)
GOT: Final = ("Got it, the answer comes here.", "Angekommen, die Antwort kommt hier.")
BUSY: Final = (
    "It waits on the line, the coordinator is busy.",
    "Es liegt in der Leitung, der Koordinator ist beschäftigt.",
)
HINT: Final = (
    "Kept as a hint, because you did not type it here.",
    "Als Hinweis aufgehoben, denn du hast es nicht hier getippt.",
)
ONLY: Final = (
    "This Heinzel only hands on what its person writes here.",
    "Dieser Heinzel gibt nur weiter, was sein Mensch hier schreibt.",
)


def is_german(texts: Iterable[str]) -> bool:
    """Whether most of these messages are German, by their small words; English when nothing tells."""
    votes = [_leans(text) for text in texts]
    return votes.count(1) > votes.count(-1)


def _leans(text: str) -> int:
    words = re.findall(r"[^\W\d_]+(?:'t|'s)?", text.casefold().replace("\u2019", "'"))
    german = sum(word in _GERMAN for word in words) + (re.search(r"[äöüß]", text.casefold()) is not None)
    english = sum(word in _ENGLISH for word in words)
    return (german > english) - (german < english)


def said(sentence: tuple[str, str], *, german: bool) -> str:
    """The sentence in the person's language."""
    return sentence[german]


def nobody(last: datetime | None, now: datetime, *, german: bool) -> str:
    """Nobody is there, since when, and the other way."""
    if last is None:
        if german:
            return "Noch war niemand da, deine Worte sind aufgehoben. Wenn es eilt, schreib in den Claude-Chat."
        return "Nobody has been there yet, your words are kept. If it can't wait, write in the Claude chat."
    since = moment(last, now, german=german)
    if german:
        return f"Seit {since} ist niemand da, deine Worte sind aufgehoben. Wenn es eilt, schreib in den Claude-Chat."
    return f"Nobody is there since {since}, your words are kept. If it can't wait, write in the Claude chat."


def moment(at: datetime, now: datetime, *, german: bool = False) -> str:
    """The time on this Mac's clock, with the day before it when it was not today."""
    here = at.astimezone(now.tzinfo) if now.tzinfo else at
    clock = f"{here:%H:%M}"
    if here.date() == now.date():
        return clock
    month = (_MONTHS_GERMAN if german else _MONTHS_ENGLISH).split()[here.month - 1]
    return f"{here.day}. {month}, {clock}" if german else f"{here.day} {month}, {clock}"


def begins(text: str) -> str:
    """How a message begins, on one line."""
    line = " ".join(text.split())
    return line if len(line) <= _LETTERS else line[:_LETTERS].rstrip() + "\u2026"


def brings(n: int, text: str, code: str, *, german: bool) -> str:
    """The task that brings an answer: hz shows it as a quote above the answer, and the option reads the code."""
    words = begins(text)
    if german:
        about = f"Die Antwort auf deine Nachricht {n}" + (f": \u201e{words}\u201c" if words else "")
    else:
        about = f"The answer to your message {n}" + (f': "{words}"' if words else "")
    return f"{about} [{code}]"
