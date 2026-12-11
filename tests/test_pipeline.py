"""Unit tests for the parts that must never drift: keys, parsing, filtering, ordering, reasons.

    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mix import order, parse, reason, score  # noqa: E402
from mix.keys import export_key, fold, title_key  # noqa: E402


def row(**kw):
    base = dict(spotify_id="x", name="n", artist="a", artist_id=None, album=None,
                release_year=2015, duration_ms=200000, source="t", energy=0.5, tempo=120.0,
                valence=0.5, acousticness=0.2, instrumentalness=0.1, danceability=0.5,
                speechiness=0.05, plays=3, skip_rate=0.0, novelty="warm", language="en",
                tags=[], days_ago=30, served_days_ago=None, has_features=True)
    base.update(kw)
    return base


class KeyTests(unittest.TestCase):
    def test_remaster_noise_dropped(self):
        self.assertEqual(title_key("Let It Be - Remastered 2009"), title_key("Let It Be"))

    def test_feat_noise_dropped(self):
        self.assertEqual(title_key("Hall of Fame (feat. will.i.am)"), title_key("Hall of Fame"))

    def test_meaningful_version_kept(self):
        self.assertNotEqual(title_key("All Too Well (10 Minute Version)"),
                            title_key("All Too Well (Taylor's Version)"))

    def test_artist_splitting(self):
        self.assertEqual(fold("AC/DC"), fold("ACDC").replace(" ", ""))
        self.assertEqual(export_key("Kendji Girac feat. Someone", "Dernier metro"),
                         export_key("Kendji Girac", "Dernier métro"))


class ParseTests(unittest.TestCase):
    def test_acceptance_sentence(self):
        r = parse.parse("40 tracks, energy rising then dip, nothing played in 3 weeks, "
                        "at least 8 I've never heard, skip the Persian")
        self.assertEqual(r["size"], 40)
        self.assertEqual(r["order"], "rise_then_dip")
        self.assertEqual(r["exclude"]["played_within_days"], 21)
        self.assertEqual(r["exclude"]["language"], ["fa"])
        self.assertAlmostEqual(r["mix"]["never"], 0.2, places=2)

    def test_calm_and_shape(self):
        r = parse.parse("25 calm tracks for late night, cooling down")
        self.assertEqual(r["size"], 25)
        self.assertEqual(r["order"], "cool_down")
        self.assertEqual(r["include"]["energy"], [0.0, 0.45])
        self.assertEqual(r["name"], "night")

    def test_merge_sentence_over_preset(self):
        preset = {"name": "gym", "size": 40, "include": {"energy": [0.7, 1.0]},
                  "exclude": {"language": ["fa"]}, "order": "rise"}
        merged = parse.merge(preset, parse.parse("20 tracks, no skips"))
        self.assertEqual(merged["size"], 20)
        self.assertEqual(merged["exclude"]["language"], ["fa"])
        self.assertEqual(merged["exclude"]["skip_rate_above"], 0.35)
        self.assertEqual(merged["order"], "rise")


class FilterTests(unittest.TestCase):
    def test_energy_range(self):
        pool, drop = score.filter_pool([row(energy=0.9), row(energy=0.1)],
                                       {"include": {"energy": [0.7, 1.0]}})
        self.assertEqual(len(pool), 1)
        self.assertEqual(len(drop), 1)
        self.assertIn("energy", drop[0]["why"])

    def test_cooldown_excludes_recently_served(self):
        pool, drop = score.filter_pool([row(served_days_ago=3)], {"cooldown_days": 14})
        self.assertEqual(pool, [])
        self.assertIn("served", drop[0]["why"])

    def test_language_exclusion(self):
        pool, _ = score.filter_pool([row(language="fa"), row(language="en")],
                                    {"exclude": {"language": ["fa"]}})
        self.assertEqual([r["language"] for r in pool], ["en"])

    def test_missing_features_is_dropped_not_guessed(self):
        pool, drop = score.filter_pool([row(has_features=False)], {})
        self.assertEqual(pool, [])
        self.assertIn("features", drop[0]["why"])


class SelectTests(unittest.TestCase):
    def test_quota_is_filled_and_shortfall_reported(self):
        rows = [row(spotify_id=f"n{i}", novelty="never", artist=f"a{i}") for i in range(2)]
        rows += [row(spotify_id=f"w{i}", novelty="warm", artist=f"b{i}") for i in range(20)]
        picked, report = score.select(rows, {"size": 10, "mix": {"never": 0.6, "warm": 0.4}})
        self.assertEqual(len(picked), 10)
        self.assertTrue(report["shortfall"])
        self.assertIn("never", report["shortfall"][0])


class OrderTests(unittest.TestCase):
    def test_rise_then_dip_peaks_before_the_end(self):
        rows = [row(spotify_id=f"t{i}", energy=i / 9, artist=f"a{i}") for i in range(10)]
        out = order.apply_arc(rows, "rise_then_dip")
        energies = [r["energy"] for r in out]
        peak = energies.index(max(energies))
        self.assertTrue(5 <= peak <= 8, energies)
        self.assertLess(energies[0], energies[-1])

    def test_arc_is_monotone_around_the_peak(self):
        # rank assignment must produce a real single peak, not a step at the split point
        rows = [row(spotify_id=f"t{i}", energy=e, artist=f"a{i}") for i, e in enumerate(
            [.28, .29, .29, .30, .30, .32, .34, .35, .36, .37, .37, .40, .41, .43, .45,
             .45, .47, .48, .51, .53, .53, .54, .56, .59, .61, .61, .94, .93, .89, .87])]
        out = order.apply_arc(rows, "rise_then_dip")
        e = [r["energy"] for r in out]
        peak = e.index(max(e))
        self.assertTrue(0.55 * len(e) <= peak <= 0.75 * len(e), peak)
        self.assertEqual(e[:peak + 1], sorted(e[:peak + 1]))
        self.assertEqual(e[peak:], sorted(e[peak:], reverse=True))

    def test_artist_spread(self):
        rows = [row(spotify_id=f"t{i}", artist="same", energy=i / 5) for i in range(5)]
        rows.append(row(spotify_id="other", artist="other", energy=0.3))
        out = order.apply_arc(rows, "rise")
        repeats = sum(1 for a, b in zip(out, out[1:]) if a["artist"] == b["artist"])
        self.assertLess(repeats, 4)


class ReasonTests(unittest.TestCase):
    def test_reason_only_uses_real_fields(self):
        line = reason.line(row(energy=0.83, tempo=128.0, novelty="cold", days_ago=120,
                               plays=4, tags=["electro-house"]))
        self.assertIn("energy 0.83", line)
        self.assertIn("128 bpm", line)
        self.assertIn("120d ago", line)
        self.assertIn("electro-house", line)

    def test_recipe_text_is_a_spec(self):
        text = reason.recipe_text({"name": "gym", "size": 40, "order": "rise",
                                   "include": {"energy": [0.7, 1.0]},
                                   "exclude": {"language": ["fa"]}})
        self.assertIn("mix/gym", text)
        self.assertIn("energy=", text)
        self.assertLessEqual(len(text), 300)


if __name__ == "__main__":
    unittest.main()
