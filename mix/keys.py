"""Turning messy export/API strings into stable join keys.

The export carries no track ids, so a track is identified by (artist, title) and the
same song arrives as 'Let It Be', 'Let It Be - Remastered 2009' and 'Let It Be (Remastered)'.
Noise qualifiers are dropped; meaningful ones ('10 Minute Version', 'Taylor's Version') are kept,
because collapsing those would merge different recordings into one track.
"""
from __future__ import annotations

import re
import unicodedata

_PAREN = re.compile(r"[\(\[]([^\)\]]*)[\)\]]")
_NOISE = re.compile(
    r"^(?:feat|ft|featuring|with|remaster|remastered|deluxe|explicit|official|audio|lyric|lyrics|"
    r"hd|hq|mono|stereo|radio edit|bonus track|prod|from)\b",
    re.IGNORECASE,
)
_ARTIST_SPLIT = re.compile(r"\s+(?:feat\.?|ft\.?|featuring|with)\s+|[,&/]|\s+x\s+", re.IGNORECASE)
_NONWORD = re.compile(r"[^\w\s]")


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    # punctuation is dropped rather than replaced with a space so that "AC/DC" folds to
    # the same thing as "ACDC" instead of splitting into two tokens
    s = _NONWORD.sub("", s.casefold())
    return re.sub(r"\s+", " ", s).strip()


_DASH_TAIL = re.compile(r"\s+[-\u2013\u2014]\s+")


def _strip_version_tail(base: str) -> str:
    """'let it be - remastered 2009' -> 'let it be', but 'all too well - 10 minute version'
    keeps its tail, because that tail names a different recording."""
    parts = _DASH_TAIL.split(base)
    while len(parts) > 1 and _NOISE.match(parts[-1].strip()):
        parts.pop()
    return " ".join(p.strip() for p in parts if p.strip())


def title_key(title: str) -> str:
    quals: list[str] = []

    def keep(m: re.Match) -> str:
        inner = (m.group(1) or "").strip()
        if _NOISE.match(inner):
            return " "
        q = fold(inner)
        if q:
            quals.append(q)
        return " "

    # the version tail has to be stripped from the RAW title: fold() deletes the dash itself
    raw = _strip_version_tail(_PAREN.sub(keep, str(title or "")))
    base = fold(raw)
    return base + ("|" + "|".join(sorted(quals)) if quals else "")


def artist_key(artist: str) -> str:
    first = _ARTIST_SPLIT.split(str(artist or ""))[0]
    return fold(first)


def export_key(artist: str, title: str) -> str:
    return f"{artist_key(artist)}|{title_key(title)}"


def has_persian(s: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF\u0750-\u077F]", str(s or "")))
