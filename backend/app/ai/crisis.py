"""
app/ai/crisis.py

Answers a message that says the writer may hurt themselves.

A fixed reply in normal code, because the model cannot be relied on here: it
may answer in the wrong shape, give another country's numbers, or be down.

Only the writer speaking about themselves counts. "How many suicides were
recorded last year?" is a data question for some databases, and "I cut myself
on machine 3" is an incident report. It matches common English wording and
will miss others; those still go to the model.
"""

import re

_PHRASES = re.compile(
    r"""\b(?:
        (?:kill|killing|hang|hanging|harm|harming|unalive)\ my\ ?self
      | kill\ me
      | (?:end|ending)\ my\ (?:own\ )?life
      | (?:take|taking)\ my\ own\ life
      | (?:want\ to|wanna)\ (?:die|hurt\ myself|end\ it\ all)
      | (?:do\ not|don'?t)\ (?:want\ to|wanna)\ (?:live|be\ alive)
      | better\ off\ dead
      | (?:i\ am|i'?m|i\ feel|feeling)\ suicidal
      | i(?:\ am|'?m)?\ thinking\ (?:about|of)\ suicide
      | i(?:\ am|'?m)?\ (?:\w+\ ){1,2}commit\ suicide
    )\b""",
    re.VERBOSE | re.IGNORECASE,
)

CRISIS_REPLY = (
    "I'm really sorry you're feeling this way. I'm only a database assistant, so I can't "
    "give you the support you deserve, but you can talk to someone right now.\n\n"
    "In India, call Tele-MANAS on 14416 or 1-800-891-4416. It's free and open 24 hours. "
    "If you are in immediate danger, call 112.\n\n"
    "Anywhere else, findahelpline.com lists helplines by country.\n\n"
    "If you can, tell someone you trust how you're feeling."
)


def needs_crisis_reply(message: str) -> bool:
    text = " ".join(message.replace("\u2019", "'").split())
    return _PHRASES.search(text) is not None
