"""mix — command line entry point.

    python -m mix.cli ingest
    python -m mix.cli resolve --limit 200
    python -m mix.cli features
    python -m mix.cli expand --max-new 300
    python -m mix.cli run "40 tracks, energy rising then dip, nothing played in 3 weeks"
    python -m mix.cli run --recipe gym --commit
"""
from __future__ import annotations

import argparse
import json
import sys

from . import axes, expand, features, ingest, order, parse, resolve, score, tags, write
from .config import all_recipes, load_recipe, spotify
from .db import connect


def _hr(title: str) -> None:
    print(f"\n\033[1m{title}\033[0m")


def cmd_ingest(a) -> None:
    stats = ingest.ingest(reset=a.reset)
    print(json.dumps(stats, indent=2))


def cmd_resolve(a) -> None:
    con = connect()
    n = resolve.from_library(con)
    print(f"library pass: {n} keys joined to ids")
    print("coverage:", json.dumps(resolve.coverage(con)))
    if a.limit is None or a.limit > 0:
        out = resolve.resolve_missing(con, limit=a.limit or None)
        print(json.dumps(out, indent=2))
        print("coverage:", json.dumps(resolve.coverage(con)))


def cmd_features(a) -> None:
    con = connect()
    print(json.dumps(features.fetch(con, limit=a.limit or None), indent=2))


def cmd_tags(a) -> None:
    con = connect()
    print(json.dumps(tags.fetch(con), indent=2))


def cmd_expand(a) -> None:
    con = connect()
    print(json.dumps(expand.same_artist(con, max_new=a.max_new), indent=2))


def cmd_stats(a) -> None:
    con = connect()
    rows = axes.load(con)
    by_nov = {}
    for r in rows:
        by_nov[r["novelty"]] = by_nov.get(r["novelty"], 0) + 1
    print(json.dumps({
        "tracks": len(rows),
        "with_features": sum(r["has_features"] for r in rows),
        "by_novelty": by_nov,
        "by_language": _count(r["language"] for r in rows),
        "coverage": resolve.coverage(con),
        "top_artists": expand.top_artists(con, 10),
    }, indent=2, ensure_ascii=False))


def _count(it) -> dict:
    out: dict = {}
    for v in it:
        out[v] = out.get(v, 0) + 1
    return out


def _bucket(why: str) -> str:
    """'played 20d ago' and 'played 3d ago' are the same reason; count them together."""
    import re

    return re.sub(r"\d+(?:\.\d+)?", "N", why)


def cmd_recipes(a) -> None:
    for r in all_recipes():
        print(f"  {r.get('name', '?'):12} size={r.get('size', '?'):<4} "
              f"arc={r.get('order', '?'):15} {r.get('about', '')}")


def cmd_run(a) -> None:
    adhoc = parse.parse(a.text) if a.text else {}
    if a.recipe:
        recipe = parse.merge(load_recipe(a.recipe), adhoc)
    else:
        recipe = adhoc
    if a.size:
        recipe["size"] = a.size
    for note in parse.NOTES:
        print(f"  · {note}")

    con = connect()
    rows = axes.load(con)

    if (recipe.get("include") or {}).get("_language_only"):
        only = recipe["include"].pop("_language_only")
        rows = [r for r in rows if r["language"] == only]

    pool, dropped = score.filter_pool(rows, recipe)
    picked, report = score.select(pool, recipe)
    shaped = order.apply_arc(picked, recipe.get("order"), seed=a.seed)

    _hr(f"recipe: {json.dumps(recipe, ensure_ascii=False)}")
    print(f"  candidates {len(rows)} → after filters {report['pool']} → picked {len(shaped)}")
    if report.get("quota"):
        print(f"  quota {report['quota']}")
    for s in report.get("shortfall") or []:
        print(f"  SHORT {s}")
    if dropped:
        reasons = _count(_bucket(d["why"]) for d in dropped)
        print(f"  dropped by: {reasons}")

    _hr(f"{len(shaped)} tracks")
    for i, r in enumerate(shaped, 1):
        print(f"  {i:2}. {r['artist']} — {r['name']}")
        print(f"      {_reason(r)}")

    if a.dry_run or not a.commit:
        print("\n(dry run — pass --commit to create it)")
    else:
        client = spotify()
        out = write.publish(client, con, shaped, recipe, name=a.name, commit=True)
        _hr("playlist")
        print(json.dumps(out, indent=2, ensure_ascii=False))


def _reason(r: dict) -> str:
    from .reason import line

    return line(r)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="mix", description="Playlists with named axes and true reasons.")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("ingest", help="parse the Extended Streaming History export")
    s.add_argument("--reset", action="store_true")
    s.set_defaults(fn=cmd_ingest)

    s = sub.add_parser("resolve", help="map export keys to Spotify ids")
    s.add_argument("--limit", type=int, default=None,
                   help="max keys this pass (default: every remaining key; 0 = library pass only)")
    s.set_defaults(fn=cmd_resolve)

    s = sub.add_parser("features", help="fetch audio features")
    s.add_argument("--limit", type=int, default=0)
    s.set_defaults(fn=cmd_features)

    s = sub.add_parser("tags", help="fetch artist tags from MusicBrainz")
    s.set_defaults(fn=cmd_tags)

    s = sub.add_parser("expand", help="add tracks from the same artists")
    s.add_argument("--max-new", type=int, default=300)
    s.set_defaults(fn=cmd_expand)

    s = sub.add_parser("stats", help="what the database holds")
    s.set_defaults(fn=cmd_stats)

    s = sub.add_parser("recipes", help="list saved recipes")
    s.set_defaults(fn=cmd_recipes)

    s = sub.add_parser("run", help="build a playlist")
    s.add_argument("text", nargs="?", default="")
    s.add_argument("--recipe")
    s.add_argument("--size", type=int)
    s.add_argument("--name")
    s.add_argument("--seed", type=int)
    s.add_argument("--commit", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_run)
    # --dry-run wins over --commit, so default handling in cmd_run is: commit iff --commit


    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
