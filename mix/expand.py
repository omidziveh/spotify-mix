"""Grow the candidate pool beyond what is already known: same artists' other albums.

This is the honest half of discovery. Spotify's related/recommendations endpoints are closed,
so expansion walks the artist graph yourself — bounded, cached, and counted.
"""
from __future__ import annotations

import sys
import time
from collections import Counter

from .db import connect, upsert_track


def _year(date: str | None):
    try:
        return int(str(date)[:4])
    except (TypeError, ValueError):
        return None


def same_artist(con, client=None, albums_per_artist: int = 3, tracks_per_album: int = 8,
                max_artists: int = 60, max_new: int = 400) -> dict:
    known = {r[0] for r in con.execute("SELECT spotify_id FROM tracks")}
    seeds = []
    for r in con.execute(
            """SELECT t.artist_id, t.artist, SUM(k.plays) p
               FROM tracks t JOIN keys k ON k.spotify_id = t.spotify_id
               WHERE t.artist_id IS NOT NULL
               GROUP BY t.artist_id ORDER BY p DESC LIMIT ?""", (max_artists,)).fetchall():
        seeds.append(r)
    if client is None:
        from .config import spotify
        client = spotify()

    added = 0
    for i, r in enumerate(seeds, 1):
        if added >= max_new:
            break
        try:
            al = client.request("GET", f"/artists/{r['artist_id']}/albums",
                                params={"include_groups": "album,single", "limit": albums_per_artist})
        except Exception as exc:
            print(f"  albums error {type(exc).__name__}: {str(exc)[:70]}", file=sys.stderr)
            continue
        for album in (al.get("items") or [])[:albums_per_artist]:
            try:
                tr = client.request("GET", f"/albums/{album['id']}/tracks",
                                    params={"limit": tracks_per_album})
            except Exception:
                continue
            for it in tr.get("items") or []:
                if it.get("id") in known or added >= max_new:
                    continue
                artists = it.get("artists") or [{}]
                upsert_track(con, spotify_id=it["id"], name=it.get("name") or "",
                             artist=artists[0].get("name") or r["artist"],
                             artist_id=artists[0].get("id") or r["artist_id"],
                             album=album.get("name"), release_year=_year(album.get("release_date")),
                             duration_ms=it.get("duration_ms"), source="expand")
                known.add(it["id"])
                added += 1
            time.sleep(0.05)
        con.commit()
        if i % 10 == 0:
            print(f"  {i}/{len(seeds)} artists, new={added}", file=sys.stderr)
        time.sleep(0.05)
    return {"artists": len(seeds), "new_tracks": added}


def top_artists(con, n: int = 40) -> list[tuple[str, int]]:
    return [(r[0], r[1]) for r in con.execute(
        """SELECT k.artist, SUM(k.plays) p FROM keys k WHERE k.spotify_id IS NOT NULL
           GROUP BY LOWER(k.artist) ORDER BY p DESC LIMIT ?""", (n,))]
