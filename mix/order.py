"""Sequencing: a playlist is a shape, not a bag. Arcs order by energy; artist spread keeps
the same voice from stacking up back-to-back."""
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


def _e(row: dict) -> float:
    v = row.get("energy")
    return _DEFAULT if v is None else float(v)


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
    if arc in (None, "shuffle", "none"):
        random.Random(seed).shuffle(t)
        return _spread(t)
    if arc == "rise":
        t.sort(key=_e)
    elif arc == "cool_down":
        t.sort(key=_e, reverse=True)
    elif arc == "steady":
        t.sort(key=_e)
        mid = sorted(t, key=lambda r: abs(_e(r) - _DEFAULT))
        t = mid
    elif arc == "wave":
        s = sorted(t, key=_e)
        out = []
        while s:
            out.append(s.pop(0))
            if s:
                out.append(s.pop())
        t = out
    elif arc == "rise_then_dip":
        s = sorted(t, key=_e)
        k = max(1, round(len(s) * 0.65))
        t = s[:k] + list(reversed(s[k:]))
    else:
        t.sort(key=_e)
    return _spread(t)
