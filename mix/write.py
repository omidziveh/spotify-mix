"""Create the playlist, add the tracks, then read it back. A 200 on the add is not proof."""
from __future__ import annotations

import sys
import time

from .db import now
from .reason import recipe_text

BATCH = 100


def create(client, name: str, recipe: dict) -> dict:
    resp = client.request("POST", "/me/playlists",
                          json_body={"name": name[:100],
                                     "description": recipe_text(recipe),
                                     "public": False})
    return resp


def add(client, playlist_id: str, uris: list[str]) -> int:
    added = 0
    for i in range(0, len(uris), BATCH):
        chunk = uris[i:i + BATCH]
        client.request("POST", f"/playlists/{playlist_id}/items", json_body={"uris": chunk})
        added += len(chunk)
        time.sleep(0.15)
    return added


def verify(client, playlist_id: str) -> dict:
    ids, offset = [], 0
    while True:
        page = client.request("GET", f"/playlists/{playlist_id}/items",
                              params={"limit": 100, "offset": offset})
        items = page.get("items") or []
        for it in items:
            track = it.get("item") or it.get("track") or {}
            if track.get("id"):
                ids.append(track["id"])
        if len(items) < 100:
            break
        offset += 100
    return {"count": len(ids), "ids": ids}


def publish(client, con, rows: list[dict], recipe: dict, name: str | None = None,
            commit: bool = True) -> dict:
    """rows are already ordered and carry spotify_id."""
    nm = name or f"mix/{recipe.get('name', 'untitled')} · {time.strftime('%m-%d %H:%M')}"
    uris = [f"spotify:track:{r['spotify_id']}" for r in rows]

    if not commit:
        return {"dry_run": True, "name": nm, "uris": uris, "description": recipe_text(recipe)}

    pl = create(client, nm, recipe)
    pid = pl.get("id")
    if not pid:
        raise SystemExit(f"playlist creation returned no id: {pl}")
    # a playlist created moments ago can report items.total=0 from /me/playlists; the
    # per-playlist read-back below is the authority
    add(client, pid, uris)
    got = verify(client, pid)

    missing = [u for u in uris if u.split(":")[-1] not in set(got["ids"])]
    if missing:
        print(f"  WARNING {len(missing)} track(s) missing after add", file=sys.stderr)

    ts = now()
    con.executemany("INSERT INTO served(spotify_id,playlist_id,served_at) VALUES(?,?,?)",
                    [(r["spotify_id"], pid, ts) for r in rows])
    con.commit()

    return {
        "id": pid,
        "url": (pl.get("external_urls") or {}).get("spotify"),
        "name": nm,
        "requested": len(uris),
        "verified": got["count"],
        "missing": len(missing),
        "description": recipe_text(recipe),
    }
