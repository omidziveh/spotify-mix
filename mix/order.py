"""Sequencing: a playlist is a shape, not a bag.

Arcs are assigned by RANK, not by sorting. The set of tracks is fixed, and each track is
placed where the arc's target curve wants that energy. Sorting a bell of values and splitting
it at 65% produces a visible step at the peak (the single loudest track jumps in from the end)
and can drop the tail below where the list started; matching ranks to a curve climbs and falls
smoothly through the same tracks.
"""
from __future__ import annotations

import random

ARCS = {
    "rise_then_dip": "climb to a peak around two-thirds, then come down",
    "rise": "start low, end high",
    "cool_down": "start high, end calm",
    "wave": "alternate heavy and light",
    "steady": "flat, no arc",
    "shuffle": "no order at all",
}

_DEFAULT = 0.5
PEAK_AT = 0.65


def _e(row: dict) -> float:
    v = row.get("energy")
    return _DEFAULT if v is None else float(v)


def _curve(arc: str, n: int) -> list[float]:
    """Target shape in POSITION order; higher means more energetic."""
    if n <= 1:
        return [0.0] * n
    xs = [i / (n - 1) for i in range(n)]
    if arc == "rise":
        return xs
    if arc == "cool_down":
        return [1.0 - x for x in xs]
    if arc == "rise_then_dip":
        p = PEAK_AT
        return [(x / p) if x <= p else 1.0 - (x - p) / (1.0 - p) for x in xs]
    if arc == "wave":
        return [1.0 if i % 2 == 0 else 0.0 for i in range(n)]
    return [0.0] * n


def _spread(tracks: list[dict], window: int = 7) -> list[dict]:
    """Break up runs of the same artist without destroying the energy order:
    swap a repeat with a nearby track of a different artist when it keeps things tidy."""
    out = list(tracks)
    for i in range(1, len(out)):
        if out[i]["artist"].lower() != out[i - 1]["artist"].lower():
            continue
        for j in range(i + 1, min(len(out), i + 1 + window)):
            if out[j]["artist"].lower() != out[i - 1]["artist"].lower():
                out[i], out[j] = out[j], out[i]
                break
    return out


def apply_arc(tracks: list[dict], arc: str | None, seed: int | None = None) -> list[dict]:
    t = list(tracks)
    if not t:
        return t
    if arc in (None, "shuffle", "none", "steady") or arc not in ARCS:
        random.Random(seed).shuffle(t)
        return _spread(t)

    curve = _curve(arc, len(t))
    positions = sorted(range(len(t)), key=lambda i: curve[i])
    out: list[dict | None] = [None] * len(t)
    for track, pos in zip(sorted(t, key=_e), positions):
        out[pos] = track
    return _spread([r for r in out if r is not None])
