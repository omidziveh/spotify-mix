"""Ingest the Spotify Extended Streaming History export into plays + export keys."""
from __future__ import annotations

import json
import sys
import zipfile
from collections import Counter

from .config import EXPORT_ZIP
from .db import connect, now
from .keys import export_key


def music_rows(zip_path=EXPORT_ZIP) -> list[dict]:
    """All music rows across the chunked StreamingHistory_music_*.json files."""
    out: list[dict] = []
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            if "StreamingHistory_music" in name and name.endswith(".json"):
                out.extend(json.loads(z.read(name)))
    return out


def ingest(zip_path=EXPORT_ZIP, reset: bool = False) -> dict:
    rows = music_rows(zip_path)
    if not rows:
        raise SystemExit(f"no StreamingHistory_music_*.json inside {zip_path}")

    con = connect()
    if reset:
        con.execute("DELETE FROM plays")
        con.execute("UPDATE keys SET plays=0, ms=0")
        con.commit()

    con.execute("DELETE FROM plays")
    agg: Counter = Counter()
    names: dict[str, tuple[str, str]] = {}
    for r in rows:
        artist = (r.get("artistName") or "").strip()
        title = (r.get("trackName") or "").strip()
        if not artist or not title or artist.lower() in ("unknown artist", "unknown track"):
            continue
        k = export_key(artist, title)
        names.setdefault(k, (artist, title))
        agg[k] += 1
        con.execute("INSERT INTO plays(export_key,ts,ms) VALUES(?,?,?)",
                    (k, r.get("endTime"), int(r.get("msPlayed") or 0)))

    for k, (artist, title) in names.items():
        con.execute(
            """INSERT INTO keys(export_key,artist,name,plays,ms)
               VALUES(?,?,?,?,?)
               ON CONFLICT(export_key) DO UPDATE SET
                 plays=excluded.plays, ms=excluded.ms,
                 artist=excluded.artist, name=excluded.name""",
            (k, artist, title, agg[k],
             con.execute("SELECT COALESCE(SUM(ms),0) FROM plays WHERE export_key=?", (k,)).fetchone()[0]),
        )
    con.commit()
    stats = {
        "rows": len(rows),
        "keys": len(names),
        "span": (min(r["endTime"] for r in rows), max(r["endTime"] for r in rows)),
        "at": now(),
    }
    print(json.dumps(stats, indent=2), file=sys.stderr)
    return stats


if __name__ == "__main__":
    ingest()
