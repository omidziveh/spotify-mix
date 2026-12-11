"""Artist tags from MusicBrainz (free, no key, 1 request/second, exact name match only).

Used only to answer `tags_any` constraints. An artist with no MusicBrainz match stays
untagged, and a recipe that constrains tags ignores untagged tracks rather than guessing.
"""
from __future__ import annotations

import sys
import time

import httpx

from .config import MUSICBRAINZ, UA
from .db import connect, now
from .keys import artist_key


def fetch(con, artists: list[str] | None = None, sleep: float = 1.1) -> dict:
    if artists is None:
        rows = con.execute(
            "SELECT DISTINCT t.artist FROM tracks t LEFT JOIN artist_tags g "
            "ON g.artist_key = LOWER(TRIM(t.artist)) WHERE g.artist_key IS NULL").fetchall()
        artists = [r["artist"] for r in rows]
    got = 0
    with httpx.Client(timeout=30.0, headers={"User-Agent": UA}) as client:
        for i, artist in enumerate(artists, 1):
            k = artist_key(artist)
            tags: list[str] = []
            try:
                r = client.get(MUSICBRAINZ, params={"query": f'artist:"{artist}"',
                                                    "fmt": "json", "limit": 1})
                hits = (r.json() or {}).get("artists") or []
                if hits and artist_key(hits[0].get("name", "")) == k:
                    tags = sorted({t.get("name", "") for t in hits[0].get("tags") or []} - {""})
            except Exception as exc:
                print(f"  mb error {type(exc).__name__}: {str(exc)[:60]}", file=sys.stderr)
            con.execute(
                "INSERT INTO artist_tags(artist_key,artist,tags,fetched_at) VALUES(?,?,?,?) "
                "ON CONFLICT(artist_key) DO UPDATE SET tags=excluded.tags, fetched_at=excluded.fetched_at",
                (k, artist, " ".join(tags), now()))
            if tags:
                got += 1
            con.commit()
            if i % 20 == 0:
                print(f"  {i}/{len(artists)} tagged={got}", file=sys.stderr)
            time.sleep(sleep)
    return {"asked": len(artists), "tagged": got}
