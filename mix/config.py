"""Paths, the Spotify client bootstrap, and recipe loading."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("MIX_DATA", ROOT / "data"))
DB_PATH = DATA / "mix.db"
RECIPE_DIR = Path(os.environ.get("MIX_RECIPES", ROOT / "recipes"))

EXPORT_ZIP = Path(os.environ.get("MIX_EXPORT", Path.home() / "Downloads" / "my_spotify_data.zip"))
LIBRARY_JSON = Path(os.environ.get("MIX_LIBRARY",
                                   Path.home() / "spotify-playlist" / "playlist_tracks.json"))

PLUGINS = Path.home() / "AppData" / "Local" / "hermes" / "plugins"
HERMES = Path.home() / "AppData" / "Local" / "hermes" / "hermes-agent"

RECCOBEATS = "https://api.reccobeats.com/v1/audio-features"
MUSICBRAINZ = "https://musicbrainz.org/ws/2/artist"
UA = "spotify-mix/0.1 ( https://github.com/omidziveh/spotify-mix )"


def spotify():
    """The Hermes Spotify plugin client (token already authorised on this machine)."""
    for p in (str(PLUGINS), str(HERMES)):
        if p not in sys.path:
            sys.path.insert(0, p)
    from spotify.spotify_client import SpotifyClient

    return SpotifyClient()


def load_doc(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    try:
        import yaml

        return yaml.safe_load(text)
    except ImportError:
        return json.loads(text)


def load_recipe(name: str) -> dict:
    """A recipe by name, from recipes/<name>.yaml (or .json)."""
    for ext in (".yaml", ".yml", ".json"):
        p = RECIPE_DIR / f"{name}{ext}"
        if p.exists():
            doc = load_doc(p) or {}
            doc.setdefault("name", name)
            return doc
    raise FileNotFoundError(f"no recipe named {name!r} in {RECIPE_DIR}")


def all_recipes() -> list[dict]:
    out = []
    for p in sorted(RECIPE_DIR.glob("*.y*ml")):
        try:
            out.append(load_doc(p))
        except Exception:
            continue
    return out
