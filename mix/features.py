"""Audio features, filled in from ReccoBeats (Spotify's own feature endpoints are closed to this tier)."""
from __future__ import annotations

import sys
import time

import httpx

from .config import RECCOBEATS, UA
from .db import connect, now

FIELDS = ("energy", "tempo", "valence", "acousticness", "instrumentalness",
          "danceability", "speechiness", "loudness", "key", "mode")


def _store(con, item: dict) -> bool:
    tid = (item.get("href") or "").rstrip("/").split("/")[-1]
    if not tid:
        return False
    vals = [item.get(f) for f in FIELDS]
    con.execute(
        f"INSERT INTO features(spotify_id,{','.join(FIELDS)},fetched_at) "
        f"VALUES(?{',?' * len(FIELDS)},?) ON CONFLICT(spotify_id) DO UPDATE SET "
        + ",".join(f"{f}=excluded.{f}" for f in FIELDS),
        (tid, *vals, now()))
    return True


def fetch(con, limit: int | None = None, batch: int = 20, sleep: float = 0.15) -> dict:
    rows = con.execute(
        "SELECT t.spotify_id, COALESCE(SUM(k.plays),0) p FROM tracks t "
        "LEFT JOIN features f ON f.spotify_id=t.spotify_id "
        "LEFT JOIN keys k ON k.spotify_id=t.spotify_id "
        "WHERE f.spotify_id IS NULL GROUP BY t.spotify_id ORDER BY p DESC").fetchall()
    ids = [r["spotify_id"] for r in rows]
    if limit:
        ids = ids[:limit]
    if not ids:
        return {"asked": 0, "got": 0}

    got = 0
    with httpx.Client(timeout=40.0, headers={"User-Agent": UA}) as client:
        for i in range(0, len(ids), batch):
            chunk = ids[i:i + batch]
            try:
                r = client.get(RECCOBEATS, params={"ids": ",".join(chunk)})
                items = (r.json() or {}).get("content") or []
            except Exception as exc:
                print(f"  batch error {type(exc).__name__}: {str(exc)[:80]}", file=sys.stderr)
                items = []
            seen = {_store(con, it) for it in items}
            got += len(items)
            # reccobeats drops ids it does not know from a batch; ask again one by one
            for tid in chunk:
                if not any(it.get("href", "").endswith(tid) for it in items):
                    try:
                        r = client.get(RECCOBEATS, params={"ids": tid})
                        for it in (r.json() or {}).get("content") or []:
                            if _store(con, it):
                                got += 1
                    except Exception:
                        pass
                    time.sleep(0.05)
            con.commit()
            print(f"  {min(i + batch, len(ids))}/{len(ids)} features={got}", file=sys.stderr)
            time.sleep(sleep)
    return {"asked": len(ids), "got": got}
