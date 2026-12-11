"""Reason lines, rendered from the exact fields the scorer used.

Nothing here is generated freely: every clause is a value that came out of the database,
so a reason cannot drift from the pick it explains.
"""
from __future__ import annotations


def _num(v, fmt="{:.2f}", dash="—"):
    return dash if v is None else fmt.format(v)


def line(row: dict, *, max_tags: int = 2) -> str:
    bits = []
    if row.get("energy") is not None:
        bits.append(f"energy {_num(row['energy'])}")
    if row.get("tempo") is not None:
        bits.append(f"{row['tempo']:.0f} bpm")
    nov = row.get("novelty")
    if nov == "never":
        # honest wording: the export is a rolling ~12 months, so "no play in the window",
        # not "you have never heard this"
        bits.append("unplayed in export window")
    elif nov and row.get("days_ago") is not None:
        bits.append(f"{nov}, last played {row['days_ago']}d ago")
    elif nov:
        bits.append(nov)
    if row.get("plays"):
        bits.append(f"{row['plays']} plays")
    if row.get("release_year"):
        bits.append(str(row["release_year"]))
    if row.get("language") and row["language"] not in ("unknown", "instr"):
        bits.append(row["language"])
    tags = [t for t in (row.get("tags") or []) if t][:max_tags]
    if tags:
        bits.append("tags: " + ", ".join(tags))
    if row.get("served_days_ago") is not None:
        bits.append(f"served {row['served_days_ago']}d ago")
    return " · ".join(bits)


def recipe_text(recipe: dict) -> str:
    """The spec, rendered back into the playlist description — the recipe travels with the result."""
    parts = [f"mix/{recipe.get('name', 'untitled')}"]
    if recipe.get("size"):
        parts.append(f"{recipe['size']} tracks")
    if recipe.get("order"):
        parts.append(f"arc {recipe['order']}")
    for k, v in (recipe.get("include") or {}).items():
        parts.append(f"{k}={v}")
    for k, v in (recipe.get("exclude") or {}).items():
        parts.append(f"no {k}={v}")
    if recipe.get("mix"):
        parts.append("mix " + " ".join(f"{k}:{v}" for k, v in recipe["mix"].items()))
    return " · ".join(parts)[:300]
