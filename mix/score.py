"""Filter, score and fill a familiarity budget. Deterministic: same recipe + same DB = same list."""
from __future__ import annotations

NOVELTY = ("never", "cold", "warm", "hot")


def _rng(spec):
    if spec is None:
        return None
    if isinstance(spec, (int, float)):
        return (float(spec), float(spec))
    return (float(spec[0]), float(spec[1]))


def _in(value, spec) -> bool:
    r = _rng(spec)
    if r is None:
        return True
    if value is None:
        return False
    return r[0] <= value <= r[1]


def filter_pool(rows: list[dict], recipe: dict) -> tuple[list[dict], list[dict]]:
    """Hard exclusions. Returns (kept, rejections) — rejections are the glass box of the filter."""
    inc = recipe.get("include") or {}
    exc = recipe.get("exclude") or {}
    keep: list[dict] = []
    drop: list[dict] = []

    def reject(row, why):
        drop.append({"track": row, "why": why})

    for row in rows:
        if not row["has_features"]:
            reject(row, "no audio features")
            continue
        if not row["spotify_id"]:
            reject(row, "unresolved")
            continue

        if "energy" in inc and not _in(row["energy"], inc["energy"]):
            reject(row, "energy out of range")
            continue
        if "tempo" in inc and not _in(row["tempo"], inc["tempo"]):
            reject(row, "tempo out of range")
            continue
        if "valence" in inc and not _in(row["valence"], inc["valence"]):
            reject(row, "valence out of range")
            continue
        if "danceability" in inc and not _in(row["danceability"], inc["danceability"]):
            reject(row, "danceability out of range")
            continue
        if "acousticness" in inc and not _in(row["acousticness"], inc["acousticness"]):
            reject(row, "acousticness out of range")
            continue
        if "instrumentalness" in inc and not _in(row["instrumentalness"], inc["instrumentalness"]):
            reject(row, "instrumentalness out of range")
            continue
        if "era" in inc and not _in(row["release_year"], inc["era"]):
            reject(row, "era out of range")
            continue
        if "duration" in inc and not _in((row["duration_ms"] or 0) / 1000, inc["duration"]):
            reject(row, "duration out of range")

        langs = exc.get("language")
        if langs and row["language"] in ([langs] if isinstance(langs, str) else langs):
            reject(row, f"language {row['language']}")
            continue

        if exc.get("novelty") and row["novelty"] in (
                [exc["novelty"]] if isinstance(exc["novelty"], str) else exc["novelty"]):
            reject(row, f"novelty {row['novelty']}")
            continue

        if exc.get("skip_rate_above") is not None:
            if row["skip_rate"] is not None and row["skip_rate"] > float(exc["skip_rate_above"]):
                reject(row, f"skip rate {row['skip_rate']:.2f}")
                continue

        if exc.get("played_within_days") and row["days_ago"] is not None:
            if row["days_ago"] < int(exc["played_within_days"]):
                reject(row, f"played {row['days_ago']}d ago")
                continue

        cooldown = recipe.get("cooldown_days", exc.get("served_within_days"))
        if cooldown and row["served_days_ago"] is not None:
            if row["served_days_ago"] < int(cooldown):
                reject(row, f"served {row['served_days_ago']}d ago")
                continue

        tags_any = inc.get("tags_any")
        if tags_any:
            wanted = {t.lower() for t in ([tags_any] if isinstance(tags_any, str) else tags_any)}
            have = {t.lower() for t in row["tags"]}
            if not (wanted & have):
                reject(row, "no matching tag")
                continue

        keep.append(row)
    return keep, drop


def _score(row: dict, inc: dict, mix: dict) -> float:
    """Distance from the centre of every numeric range, lower is better; closeness to the
    requested familiarity class, and a small bonus for tags in the request."""
    total, n = 0.0, 0
    for axis in ("energy", "valence", "danceability", "acousticness"):
        r = _rng(inc.get(axis))
        if r is None or row.get(axis) is None:
            continue
        lo, hi = r
        width = max(hi - lo, 1e-6)
        mid = (lo + hi) / 2
        total += abs(row[axis] - mid) / width
        n += 1
    base = 1.0 - (total / n) if n else 0.5
    base += 0.35 * float(mix.get(row["novelty"], 0.0))
    tags_any = inc.get("tags_any")
    if tags_any:
        wanted = {t.lower() for t in ([tags_any] if isinstance(tags_any, str) else tags_any)}
        base += 0.2 * bool(wanted & {t.lower() for t in row["tags"]})
    # tracks never served and not currently in rotation edge ahead; keeps repeats honest
    if row["served_days_ago"] is None:
        base += 0.05
    return base


def select(pool: list[dict], recipe: dict) -> tuple[list[dict], dict]:
    inc = recipe.get("include") or {}
    mix = {k: float(v) for k, v in (recipe.get("mix") or {}).items() if k in NOVELTY}
    size = int(recipe.get("size") or 30)

    scored = sorted(((_score(r, inc, mix), r) for r in pool), key=lambda x: -x[0])

    chosen: list[dict] = []
    report: dict = {"shortfall": []}
    if mix:
        # A mix entry is a FLOOR, not a share of the whole list: "at least 8 never played"
        # must not turn into "all 40 never played" just because only one class was named.
        total_w = sum(mix.values())
        if total_w <= 1.0 + 1e-9:
            quota = {k: min(size, round(size * v)) for k, v in mix.items()}
        else:
            quota = {k: round(size * v / total_w) for k, v in mix.items()}
        buckets = {k: [] for k in NOVELTY}
        for s, r in scored:
            buckets[r["novelty"]].append((s, r))
        for cls, want in quota.items():
            take = buckets[cls][:want]
            chosen.extend(r for _, r in take)
            if len(take) < want:
                report["shortfall"].append(f"{cls}: wanted {want}, had {len(take)}")
        chosen_ids = {r["spotify_id"] for r in chosen}
        # the fill optimises fit only: the familiarity request was already satisfied by the
        # quota, so the novelty bonus must not turn "at least 8" into "all of them"
        fill = sorted(((_score(r, inc, {}), r) for r in pool), key=lambda x: -x[0])
        for s, r in fill:
            if len(chosen) >= size:
                break
            if r["spotify_id"] not in chosen_ids:
                chosen.append(r)
                chosen_ids.add(r["spotify_id"])
        report["quota"] = quota
    else:
        chosen = [r for _, r in scored[:size]]

    report["pool"] = len(pool)
    report["scores"] = {r["spotify_id"]: s for s, r in scored}
    return chosen[:size], report
