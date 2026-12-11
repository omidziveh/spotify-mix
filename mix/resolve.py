"""Resolve export (artist, title) keys to Spotify track ids.

Two passes, cheapest first:
  1. the local library dump (~1.2k tracks with ids and artists) — free, exact join
  2. /search per remaining key — one call each, throttled, cached forever
Unresolvable keys are retried at most twice, then left alone.
"""
from __future__ import annotations

import json
import sys
import time

from .config import LIBRARY_JSON
from .db import connect, now, upsert_track
from .keys import export_key, fold

MAX_TRIES = 2


def from_library(con) -> int:
    if not LIBRARY_JSON.exists():
        return 0
    lib = json.loads(LIBRARY_JSON.read_text(encoding="utf-8"))
    added = 0
    for row in lib:
        tid = row.get("id")
        if not tid:
            continue
        artists = row.get("artists") or []
        artist = artists[0] if artists else ""
        upsert_track(con, spotify_id=tid, name=row.get("name") or "", artist=artist,
                     artist_id=(row.get("artist_ids") or [None])[0], album=row.get("album"),
                     duration_ms=row.get("duration_ms"), source="library")
        k = export_key(artist, row.get("name") or "")
        cur = con.execute(
            "UPDATE keys SET spotify_id=?, resolved_at=? WHERE export_key=? AND spotify_id IS NULL",
            (tid, now(), k))
        added += cur.rowcount
    con.commit()
    return added


def resolve_missing(con, limit: int | None = None, sleep: float = 0.12, client=None) -> dict:
    rows = con.execute(
        "SELECT export_key, artist, name, tries FROM keys WHERE spotify_id IS NULL AND tries<? "
        "ORDER BY plays DESC", (MAX_TRIES,)).fetchall()
    if limit:
        rows = rows[:limit]
    if not rows:
        return {"asked": 0, "found": 0}
    if client is None:
        from .config import spotify
        client = spotify()

    found = 0
    for i, r in enumerate(rows, 1):
        artist, title = r["artist"], r["name"]
        q = f'track:"{title}" artist:"{artist}"'
        try:
            res = client.request("GET", "/search", params={"q": q, "type": "track", "limit": 3})
            items = (res.get("tracks") or {}).get("items") or []
        except Exception as exc:  # rate limit / transient — do NOT burn a try, just wait it out
            status = getattr(exc, "status_code", None)
            wait = 8.0 if status == 429 else 2.0
            if status not in (429, 401, 403):
                con.execute("UPDATE keys SET tries=tries+1 WHERE export_key=?", (r["export_key"],))
                con.commit()
            print(f"  [{i}/{len(rows)}] {status or type(exc).__name__}: {str(exc)[:70]} "
                  f"— sleeping {wait:.0f}s", file=sys.stderr)
            time.sleep(wait)
            continue

        want = fold(artist)
        pick = None
        for it in items:
            names = [fold(a.get("name", "")) for a in (it.get("artists") or [])]
            if want in names or (names and names[0] == want):
                pick = it
                break
        if pick is None and items:
            pick = items[0]  # loose fallback, marked later by the caller's checks

        if pick:
            artists = pick.get("artists") or [{}]
            upsert_track(con, spotify_id=pick["id"], name=pick.get("name") or title,
                         artist=artists[0].get("name") or artist,
                         artist_id=artists[0].get("id"),
                         album=(pick.get("album") or {}).get("name"),
                         release_year=_year((pick.get("album") or {}).get("release_date")),
                         duration_ms=pick.get("duration_ms"), source="search")
            con.execute("UPDATE keys SET spotify_id=?, resolved_at=?, tries=tries+1 WHERE export_key=?",
                        (pick["id"], now(), r["export_key"]))
            found += 1
        else:
            con.execute("UPDATE keys SET tries=tries+1 WHERE export_key=?", (r["export_key"],))
        con.commit()
        if i % 25 == 0:
            print(f"  {i}/{len(rows)} resolved={found}", file=sys.stderr)
        time.sleep(sleep)

    return {"asked": len(rows), "found": found}


def _year(date: str | None) -> int | None:
    if not date:
        return None
    try:
        return int(str(date)[:4])
    except ValueError:
        return None


def coverage(con) -> dict:
    total = con.execute("SELECT COUNT(*) c, SUM(plays) p FROM keys").fetchone()
    got = con.execute("SELECT COUNT(*) c, SUM(plays) p FROM keys WHERE spotify_id IS NOT NULL").fetchone()
    return {
        "keys": total["c"], "plays": total["p"] or 0,
        "resolved": got["c"], "resolved_plays": got["p"] or 0,
        "pct_keys": round(100 * (got["c"] or 0) / max(total["c"] or 1, 1), 1),
        "pct_plays": round(100 * (got["p"] or 0) / max(total["p"] or 1, 1), 1),
    }
