"""One row per known track with every axis resolved. Everything downstream reads this."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .config import ROOT, load_doc
from .keys import artist_key, has_persian

HOT_DAYS = 14
WARM_DAYS = 90
SKIP_MS = 30_000

_LANG = ROOT / "languages.yaml"


def _language_map() -> dict[str, str]:
    """Hand-editable artist -> language map; the only axis a machine cannot honestly infer."""
    if not _LANG.exists():
        return {}
    doc = load_doc(_LANG) or {}
    out: dict[str, str] = {}
    for lang, names in doc.items():
        for n in names or []:
            out[artist_key(n)] = lang
    return out


def _ago(ts: str | None) -> int | None:
    if not ts:
        return None
    try:
        dt = datetime.strptime(ts, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            dt = datetime.fromisoformat(ts).replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return max(0, (datetime.now(timezone.utc) - dt).days)


def load(con) -> list[dict]:
    lang_map = _language_map()
    served = {}
    for r in con.execute("SELECT spotify_id, MAX(served_at) s FROM served GROUP BY spotify_id"):
        served[r["spotify_id"]] = r["s"]
    last_served_days = {}
    for tid, ts in served.items():
        try:
            last_served_days[tid] = (datetime.now(timezone.utc) - datetime.fromisoformat(ts)).days
        except ValueError:
            pass

    play_stats = {}
    for r in con.execute(
        """SELECT k.spotify_id tid, COUNT(*) n,
                  SUM(CASE WHEN p.ms < ? THEN 1 ELSE 0 END) short, MAX(p.ts) last_ts
           FROM keys k JOIN plays p ON p.export_key = k.export_key
           WHERE k.spotify_id IS NOT NULL GROUP BY k.spotify_id""", (SKIP_MS,)):
        play_stats[r["tid"]] = r

    tags = {r["artist_key"]: (r["tags"] or "") for r in con.execute("SELECT * FROM artist_tags")}

    rows = []
    for t in con.execute(
            """SELECT t.*, f.energy, f.tempo, f.valence, f.acousticness, f.instrumentalness,
                      f.danceability, f.speechiness, f.loudness
               FROM tracks t LEFT JOIN features f ON f.spotify_id = t.spotify_id"""):
        tid = t["spotify_id"]
        st = play_stats.get(tid)
        n = st["n"] if st else 0
        short = st["short"] if st else 0
        days = _ago(st["last_ts"]) if st else None
        if n == 0:
            novelty = "never"
        elif days is not None and days <= HOT_DAYS:
            novelty = "hot"
        elif days is not None and days <= WARM_DAYS:
            novelty = "warm"
        else:
            novelty = "cold"

        instr = t["instrumentalness"]
        if instr is not None and instr >= 0.5:
            language = "instr"
        elif has_persian(t["artist"]) or lang_map.get(artist_key(t["artist"])) == "fa":
            language = "fa"
        else:
            language = lang_map.get(artist_key(t["artist"]), "unknown")

        rows.append({
            "spotify_id": tid,
            "name": t["name"],
            "artist": t["artist"],
            "artist_id": t["artist_id"],
            "album": t["album"],
            "release_year": t["release_year"],
            "duration_ms": t["duration_ms"],
            "source": t["source"],
            "energy": t["energy"],
            "tempo": t["tempo"],
            "valence": t["valence"],
            "acousticness": t["acousticness"],
            "instrumentalness": instr,
            "danceability": t["danceability"],
            "speechiness": t["speechiness"],
            "plays": n,
            "skip_rate": (short / n) if n else None,
            "novelty": novelty,
            "language": language,
            "tags": (tags.get(artist_key(t["artist"])) or "").split(),
            "days_ago": days,
            "served_days_ago": last_served_days.get(tid),
            "has_features": t["energy"] is not None,
        })
    return rows
