"""Relative-date helper ('today', 'yesterday', '3 days ago').

Person 2's NLU only understands absolute dates (2026-12-05, 05/12/2026, 5 Dec 2026).
Users naturally say 'yesterday', so the dialogue layer handles these and hands the
ISO string to nlu.validate() like any other date.
"""
import re
from datetime import date, timedelta
from typing import Optional

_NUM_WORDS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
              "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def parse_relative_date(text: str, today: date) -> Optional[str]:
    t = " ".join((text or "").lower().split())
    if re.search(r"\bday before yesterday\b", t):
        return (today - timedelta(days=2)).isoformat()
    if re.search(r"\byesterday\b", t):
        return (today - timedelta(days=1)).isoformat()
    if re.search(r"\b(today|this morning|this afternoon|tonight|last night)\b", t):
        d = today - timedelta(days=1) if "last night" in t else today
        return d.isoformat()
    m = re.search(r"\b(\d{1,3}|" + "|".join(_NUM_WORDS) + r")\s+days?\s+(?:ago|back)\b", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _NUM_WORDS[m.group(1)]
        return (today - timedelta(days=n)).isoformat()
    if re.search(r"\blast week\b", t):
        return (today - timedelta(days=7)).isoformat()
    return None
