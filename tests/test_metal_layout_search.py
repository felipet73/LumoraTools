"""Regression for the braced hall. No project capacities may be inferred."""

from copy import deepcopy
import json
import unittest
from test_metal_layout import irregular, BRACED, O, sample
from test_metal_lateral import demo
from analytical_addon import metal_layout as solver, metal_layout_search as search


class LayoutSearch(unittest.TestCase):
    def test_replay_hall_with_all_four_supports(self):
        bars = demo()
        o = dict(BRACED, momentWeb=False, anchorMode="AUTO")
        g = irregular(bars, o)
        g["supports"]["1"].update(size=[1550, 1100], offset=[140, -85])
        before = deepcopy((o, g))
        raw = solver.calculate(bars, o, g, reinforce=True)
        self.assertEqual(raw["steel"]["summary"]["clashes"], 18)
        self.assertEqual(raw["steel"]["summary"]["failed"], 66)
        batch = search.optimize(
            bars, o, g, raw, steps=[dict(move="ALIGN", diameterPct=140, shiftPct=0)], hardware=True
        )
        self.assertEqual((o, g), before)
        self.assertTrue(batch["options"])
        self.assertTrue(any(v["source"] == "IA" for v in batch["options"]))
        proposal = json.loads(json.dumps(batch, allow_nan=False))["options"][0]
        saved = proposal["layout"]
        r = solver.calculate(bars, o, saved, reinforce=True)
        self.assertEqual(len(r["supports"]), 4)
        self.assertEqual(len(r["piles"]), 5)
        self.assertEqual(r["metrics"]["keys"], 5)
        self.assertEqual(saved["supports"]["1"]["offset"], g["supports"]["1"]["offset"])
        self.assertFalse(r["steel"]["conflicts"])
        self.assertLess(r["steel"]["summary"]["failed"], 66)
        self.assertGreater(r["steel"]["summary"]["failed"], 0)
        self.assertTrue(r["metrics"]["uplift"])
        self.assertIsNone(r["metrics"]["pilePeak"])
        self.assertEqual(r["steel"]["status"], "REVISAR")
        self.assertEqual(proposal["summary"], search.summarize(r))
        self.assertTrue(
            all(v["checks"]["Hormigón · interacción y borde"]["ratio"] > 1 for v in r["supports"].values())
        )

    def test_no_ai_provided_capacity_or_unbounded_change(self):
        step = dict(move="ALIGN", diameterPct=120, shiftPct=0)
        for bad in (
            {"approved": True},
            [step] * 5,
            [dict(step, fc=55)],
            [dict(step, move="REMOVE")],
            [dict(step, diameterPct=1)],
            [dict(step, shiftPct=70)],
        ):
            with self.assertRaises(ValueError):
                search.validate_steps(bad)

    def test_keep_ratings_and_no_hardware_without_opt_in(self):
        bars = sample()[:1]
        o = dict(O, pileC=530)
        g = irregular(bars, o)
        raw = solver.calculate(bars, o, g, reinforce=True)
        batch = search.optimize(bars, o, g, raw)
        self.assertTrue(batch["fixed"])
        for row in batch["options"]:
            self.assertFalse(row["hardware"])
            self.assertEqual(row["layout"]["supports"], g["supports"])
            self.assertEqual(row["layout"]["pileDiameter"], o["pileD"])
        with self.assertRaisesRegex(ValueError, "geotécnico"):
            solver.calculate(bars, o, dict(g, pileDiameter=o["pileD"] + 100), reinforce=True)
