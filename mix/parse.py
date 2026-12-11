"""Sentence -> recipe.

Deliberately rule-based. A model is a fine front end for this, but it must never invent a
track or an axis value, and a grammar you can read is easier to trust than a prompt you cannot.
`mix.parse.parse` returns a plain recipe dict; anything it does not understand it ignores and
says so, rather than guessing.
"""
from __future__ import annotations

import re

NOTES: list[str] = []


def _num(word: str) -> int | None:
    words = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
             "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15,
             "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
    w = word.lower().strip()
    if w.isdigit():
        return int(w)
    return words.get(w)


def parse(text: str) -> dict:
    NOTES.clear()
    t = " " + text.lower().strip() + " "
    r: dict = {"name": "adhoc", "size": 30, "include": {}, "exclude": {}, "mix": {},
               "order": "shuffle"}

    m = re.search(r"(\d+)\s+(?:[a-z\-']+\s+){0,3}(?:tracks?|songs?|items?)\b", t) or \
        re.search(r"(\d+)\s*(?:tracks?|songs?|items?)\b", t)
    if m:
        r["size"] = int(m.group(1))

    # familiarity
    m = re.search(r"(?:at least )?(\d+)\s+(?:tracks?|songs?)?\s*(?:i(?:'ve| have)?\s*)?"
                  r"(?:never (?:heard|played)|new to me|unheard)", t)
    if m:
        r["mix"]["never"] = round(int(m.group(1)) / max(r["size"], 1), 2)
        NOTES.append(f"asking for {m.group(1)} never-played tracks")
    elif re.search(r"never heard|brand new|new to me|discover|unfamiliar", t):
        r["mix"] = {"never": 0.5, "cold": 0.3, "warm": 0.2}
        r["name"] = "discover"
    if re.search(r"comfort|familiar|stuff i know|old favourites|old favorites", t):
        r["mix"] = {"hot": 0.5, "warm": 0.5}

    # energy shape
    if re.search(r"ris(e|ing)[^.]{0,20}then\s+(dip|fall|come down|down)", t):
        r["order"] = "rise_then_dip"
    elif re.search(r"\brising\b|\bbuild(s|ing)? up\b|\bcrescendo\b", t):
        r["order"] = "rise"
    elif re.search(r"cool(ing)? down|wind(ing)? down|end(ing)? calm|fade out", t):
        r["order"] = "cool_down"
    elif re.search(r"\bwave\b|alternat(e|ing)", t):
        r["order"] = "wave"
    elif re.search(r"\bsteady\b|\bflat\b", t):
        r["order"] = "steady"

    # energy level
    if re.search(r"high energy|hype|loud|banger|pump|workout|gym|drive fast", t):
        r["include"]["energy"] = [0.7, 1.0]
    elif re.search(r"calm|chill|quiet|soft|mellow|ambient|sleep|relax|study", t):
        r["include"]["energy"] = [0.0, 0.45]

    # mood
    if re.search(r"\bhappy\b|bright|upbeat|sunny|feel good", t):
        r["include"]["valence"] = [0.6, 1.0]
    elif re.search(r"\bsad\b|dark|melancholy|moody|blue", t):
        r["include"]["valence"] = [0.0, 0.35]

    # texture
    if re.search(r"instrumental|no vocals|without vocals", t):
        r["include"]["instrumentalness"] = [0.5, 1.0]
    if re.search(r"acoustic", t):
        r["include"]["acousticness"] = [0.5, 1.0]

    # novelty window
    m = re.search(r"(?:not|nothing)\s+(?:played|heard|listened)[^.]{0,20}?(\d+|two|three|four|six)\s+"
                  r"(day|week|month)", t)
    if m:
        n = _num(m.group(1)) or 1
        days = {"day": 1, "week": 7, "month": 30}[m.group(2)] * n
        r["exclude"]["played_within_days"] = days
        NOTES.append(f"nothing played in the last {days} days")

    # language
    if re.search(r"\bno persian\b|skip (the )?persian|without persian|english only|no farsi", t):
        r["exclude"]["language"] = ["fa"]
    if re.search(r"\bpersian only\b|farsi only|only persian", t):
        r["include"]["_language_only"] = "fa"

    # era
    m = re.search(r"\b(19[5-9]\d|20[0-2]\d)s?\b", t)
    if m:
        decade = int(m.group(1))
        if decade % 10 == 0:
            r["include"]["era"] = [decade, decade + 9]
        else:
            r["include"]["era"] = [decade, decade]
    if re.search(r"\bold\b|classic|vintage", t):
        r["include"].setdefault("era", [1950, 2005])

    # skips
    if re.search(r"no skips|don'?t skip|nothing i skip", t):
        r["exclude"]["skip_rate_above"] = 0.35

    # tags
    m = re.search(r"(?:only|just)\s+([a-z\-]+(?:\s+[a-z\-]+)?)\s+(?:tags?|genre|stuff)", t)
    if m:
        r["include"]["tags_any"] = [m.group(1).strip()]

    # name from "for <words>" or a known keyword
    m = re.search(r"\bfor\s+(?:a\s+|an\s+|the\s+)?([a-z0-9 \-']{3,24})", text, re.IGNORECASE)
    if m:
        r["name"] = re.sub(r"[^a-z0-9\-]+", "-", m.group(1).strip().lower()).strip("-")[:24]
    for kw in ("gym", "focus", "study", "night", "drive", "warm", "discover", "rain"):
        if re.search(rf"\b{kw}\b", t):
            r["name"] = kw
            break

    return r


def merge(preset: dict, adhoc: dict) -> dict:
    """A sentence on top of a preset: explicit keys in the sentence win, the rest is inherited."""
    out = {**preset}
    out["include"] = {**(preset.get("include") or {}), **(adhoc.get("include") or {})}
    out["exclude"] = {**(preset.get("exclude") or {}), **(adhoc.get("exclude") or {})}
    out["mix"] = adhoc.get("mix") or (preset.get("mix") or {})
    if adhoc.get("order") and adhoc["order"] != "shuffle":
        out["order"] = adhoc["order"]
    if adhoc.get("size") and adhoc["size"] != 30:
        out["size"] = adhoc["size"]
    out["name"] = preset.get("name") or adhoc.get("name")
    return out
