"""SQLite store: tracks, the export-key -> track mapping, plays, features, tags, the served ledger."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from .config import DB_PATH, DATA

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks(
  spotify_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  artist TEXT NOT NULL,
  artist_id TEXT,
  album TEXT,
  release_year INTEGER,
  duration_ms INTEGER,
  source TEXT,
  added_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tracks_artist ON tracks(artist);

CREATE TABLE IF NOT EXISTS keys(
  export_key TEXT PRIMARY KEY,
  spotify_id TEXT,
  artist TEXT,
  name TEXT,
  plays INTEGER DEFAULT 0,
  ms INTEGER DEFAULT 0,
  resolved_at TEXT,
  tries INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_keys_track ON keys(spotify_id);

CREATE TABLE IF NOT EXISTS plays(
  export_key TEXT,
  ts TEXT,
  ms INTEGER
);
CREATE INDEX IF NOT EXISTS idx_plays_key ON plays(export_key);

CREATE TABLE IF NOT EXISTS features(
  spotify_id TEXT PRIMARY KEY,
  energy REAL, tempo REAL, valence REAL, acousticness REAL, instrumentalness REAL,
  danceability REAL, speechiness REAL, loudness REAL, key INTEGER, mode INTEGER,
  fetched_at TEXT
);

CREATE TABLE IF NOT EXISTS artist_tags(
  artist_key TEXT PRIMARY KEY,
  artist TEXT,
  tags TEXT,
  fetched_at TEXT
);

CREATE TABLE IF NOT EXISTS served(
  spotify_id TEXT,
  playlist_id TEXT,
  served_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_served_track ON served(spotify_id);

CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


def upsert_track(con, *, spotify_id, name, artist, artist_id=None, album=None,
                 release_year=None, duration_ms=None, source="known") -> None:
    con.execute(
        """INSERT INTO tracks(spotify_id,name,artist,artist_id,album,release_year,duration_ms,source,added_at)
           VALUES(?,?,?,?,?,?,?,?,?)
           ON CONFLICT(spotify_id) DO UPDATE SET
             name=COALESCE(excluded.name,tracks.name),
             artist=COALESCE(excluded.artist,tracks.artist),
             artist_id=COALESCE(excluded.artist_id,tracks.artist_id),
             album=COALESCE(excluded.album,tracks.album),
             release_year=COALESCE(excluded.release_year,tracks.release_year),
             duration_ms=COALESCE(excluded.duration_ms,tracks.duration_ms)""",
        (spotify_id, name, artist, artist_id, album, release_year, duration_ms, source, now()),
    )


def set_meta(con, k, v) -> None:
    con.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


def get_meta(con, k, default=None):
    row = con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return row["v"] if row else default
