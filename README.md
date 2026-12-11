# spotify-mix

Turn a sentence into a Spotify playlist whose every pick can be explained, from data you own.

Spotify's recommender is a scalar optimiser behind a one-tap UI: it will not accept
"40 tracks, energy rising then dip, nothing I've played in three weeks, eight of them new",
and it will not tell you *why* a track is on the list. This is the other product: a small,
readable spec language, a deterministic engine, and reasons rendered from the same numbers
that made the pick.

```
mix run "40 tracks, energy rising then dip, nothing played in 3 weeks, skip the Persian"
```

## The two rules it is built on

1. **Picks come from data, words from the model.** Nothing here invents a track name. A
   sentence is parsed into a recipe; the recipe is executed against a local database; the
   reason line is rendered from the fields the scorer actually used, so it cannot drift
   from the truth.
2. **A playlist is a shape, not a bag.** Ordering is part of the request (`rise`,
   `rise_then_dip`, `cool_down`, `wave`, `steady`, `shuffle`), not an afterthought.

## Pipeline

| # | Stage | Module | Deterministic |
|---|-------|--------|---------------|
| 1 | sentence → recipe | `parse.py` | yes (rule based) |
| 2 | candidate pool | `axes.py`, `expand.py` | yes |
| 3 | hard filters | `score.filter_pool` | yes |
| 4 | score + familiarity budget | `score.select` | yes |
| 5 | arc + artist spread | `order.py` | yes (seeded) |
| 6 | write, read back, render reasons | `write.py`, `reason.py` | yes |

Same recipe + same database = same playlist. The only randomness is `--seed` on `shuffle`.

## Axes

Frozen on purpose — a new axis is a spec change, not a code change.

| Axis | Range | Source |
|---|---|---|
| energy, tempo, valence, acousticness, instrumentalness, danceability, speechiness, loudness | Spotify feature scale | ReccoBeats (`/v1/audio-features`, free, no key) |
| era | release year | Spotify album metadata |
| novelty | never / cold (>90d) / warm / hot (<14d) | your own streaming history |
| skip_rate | 0–1 | your history (`msPlayed < 30s` counts as a skip) |
| language | en / fa / instr / other | script detection + `languages.yaml` |
| tags | genre/mood strings | MusicBrainz artist tags |
| served | days since this project last put it on a playlist | local ledger |

Spotify's own `audio-features`, `recommendations` and `related-artists` endpoints are closed
to new apps (Nov 2024 policy), so those layers are rebuilt here rather than borrowed.

## Recipes

A recipe is a YAML file in `recipes/`; a sentence is just a recipe you did not save.

```yaml
name: gym
size: 40
order: rise
include:
  energy: [0.68, 1.0]
  danceability: [0.5, 1.0]
exclude:
  played_within_days: 10
  language: [fa]
  skip_rate_above: 0.5
mix:                # the familiarity budget — a constraint, not a hope
  warm: 0.5
  hot: 0.3
  cold: 0.2
cooldown_days: 14   # the served ledger: don't re-serve anything this fresh
```

`mix` is filled by quota and reported honestly: if there are not enough cold tracks to meet
the budget, the run says `SHORT cold: wanted 12, had 4` instead of quietly substituting.

## Install

```bash
pip install -r requirements.txt
```

Needs a Spotify client already authorised via the Hermes Spotify plugin (the tool imports
`spotify.spotify_client` from `~/AppData/Local/hermes/plugins`), and a copy of your
**Extended Streaming History** export from <https://spotify.com/account/privacy>.

The Web API has no full-history endpoint — `/me/player/recently-played` stops at 50 events —
so the export is the only source of play counts and skips.

## Build the database

```bash
export MIX_EXPORT=~/Downloads/my_spotify_data.zip
python -m mix.cli ingest          # plays + export keys  (~23k rows, 4.2k distinct tracks)
python -m mix.cli resolve         # keys -> Spotify ids  (one /search each, cached forever)
python -m mix.cli features        # ReccoBeats audio features
python -m mix.cli tags            # MusicBrainz artist tags (1 req/s, optional)
python -m mix.cli expand          # other albums by artists you already listen to
python -m mix.cli stats
```

Resolution is the slow part (~3.6k searches, throttled); it is resumable, and every result
is cached in `data/mix.db`.

## Run

```bash
python -m mix.cli recipes
python -m mix.cli run --recipe gym                 # dry run, prints picks + reasons
python -m mix.cli run --recipe gym --commit        # creates the playlist
python -m mix.cli run "25 calm tracks for late night, mostly unheard, cooling down"
```

`--dry-run` (default) prints the list and the reason for every pick; nothing is created.
`--commit` creates a private playlist, adds in batches of 100, then reads it back and
reports the verified count.

## Known limits

- **Title resolution is fuzzy.** The export has no track ids, only artist + title. Matching
  is by normalised key plus a search pass; a handful of tracks resolve to a different
  edition (remaster vs original), which the reasons will not hide.
- **ReccoBeats coverage is not total** (~75% in practice). Tracks without features are
  excluded rather than guessed at.
- **Language is the weak axis.** Persian names written in Latin script need a line in
  `languages.yaml`; script detection only catches the rest.
- **Expansion is shallow**: same artist, other albums. There is no similar-artist graph yet
  (that is the v1.1 hook, via Last.fm).

## Legal

This is a personal tool operating on one account's own data. Spotify's Developer Terms
(effective 7 Jan 2027) forbid building an AI agent that controls Spotify, replicating a core
Spotify UX, and ingesting Spotify Content into a model — so this is not, and is not meant to
be, a public product. Analysis runs over the user's own history, MusicBrainz and ReccoBeats;
the Spotify API is used to read metadata and write playlists, nothing more.

MIT.
