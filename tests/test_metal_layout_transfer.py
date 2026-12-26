"""Load path diagnostics, physical pairs and weight comparisons."""

from copy import deepcopy
import json
from math import pi, sqrt
import unittest

from test_metal_layout import irregular, BRACED
from test_metal_lateral import demo
from analytical_addon import metal_layout as solver, metal_layout_search as search
from analytical_addon.metal_layout_steel import steel_mass, DENSITY


class SupportTransfer(unittest.TestCase):
    def test_follow_up_on_previous_eight_rod_design(self):
        bars = demo()
        o = dict(BRACED, momentWeb=False, anchorMode="AUTO")
        g = irregular(bars, o)
        g["supports"]["1"].update(size=[1550, 1100], offset=[140, -85])
        ref = solver.reference(bars)
        g.update(pileDiameter=1050, piles=search.move_piles(g["piles"], ref, o["pileD"], "ALIGN", 0))
        search.base_candidate(g, ref, o, False)
        before = deepcopy(g)
        initial = solver.calculate(bars, o, g, reinforce=True)
        self.assertEqual(initial["steel"]["summary"]["failed"], 50)
        step = dict(
            move="KEEP",
            diameterPct=100,
            shiftPct=0,
            transfer=dict(pattern="PERIMETER", count=12, goal="STEEL"),
        )
        results = search.optimize(bars, o, g, initial, hardware=True, steps=[step])
        json.dumps(results, allow_nan=False)
        self.assertEqual(before, g)
        lean = next(a for a in results["options"] if a["source"] == "IA")
        self.assertEqual(lean["transfer"], step["transfer"])
        self.assertEqual(lean["layout"]["piles"], g["piles"])
        r = solver.calculate(bars, o, lean["layout"], reinforce=True)
        stats = lean["summary"]
        self.assertEqual(stats, search.summarize(r))
        self.assertEqual(stats["clashes"], 0)
        self.assertEqual(stats["failed"], 8)
        self.assertLess(stats["steelKg"], results["before"]["steelKg"])
        self.assertLess(stats["kg"], results["before"]["kg"])
        self.assertLess(stats["rodKN"], results["before"]["rodKN"])
        self.assertLess(stats["boltPeak"], 1)
        self.assertGreater(stats["edgeFloor"], 1)
        self.assertEqual(r["steel"]["status"], "REVISAR")
        self.assertEqual(stats["concretePending"], 4)
        self.assertTrue(stats["uplift"])
        self.assertIsNone(r["metrics"]["pilePeak"])
        self.assertLess(r["metrics"]["residualKN"], 1e-5)
        for host, v in r["supports"].items():
            t = v["transfer"]
            interaction = v["checks"]["Hormigón · interacción y borde"]
            self.assertEqual(interaction["case"], t["case"])
            self.assertAlmostEqual(interaction["ratio"], t["tensionRatio"] + t["edgeRatio"])
            bound = (
                t["shearL1KN"]
                * 1000
                / (0.70 * 0.75 * 0.9 * 3.7 * sqrt(o["fc"]) * (o["pedestalLimit"] / 2) ** 1.5)
            )
            self.assertAlmostEqual(t["edgeFloor"]["ratio"], bound)
            self.assertLessEqual(bound, interaction["ratio"])
            self.assertLess(
                interaction["ratio"],
                initial["supports"][host]["checks"]["Hormigón · interacción y borde"]["ratio"],
            )
            self.assertGreater(v["checks"]["Hormigón · cono y extracción"]["ratio"], 1)
            pins = [b for b in r["steel"]["bars"] if b["owner"] == host and b["kind"] == "PIN"]
            self.assertEqual(len(pins), 24)
            for i in range(1, 13):
                pair = [b for b in pins if b["anchor"] == i]
                self.assertEqual(len(pair), 2)
                self.assertEqual(pair[0]["db"], pair[1]["db"])
                for b in pair:
                    self.assertGreaterEqual(
                        lean["layout"]["depth"]
                        - lean["layout"]["embed"]
                        - lean["layout"]["diameter"]
                        - b["points"][0][2],
                        b["developmentMM"] - 1e-6,
                    )

    def test_mass_of_blank_plate_key_shank_and_forged_head(self):
        g = dict(
            diameter=25,
            thickness=40,
            embed=400,
            supports={"C": dict(plate=[600, 700], anchors=[[0, 0]] * 4, keys=[[0, 0, 125, 150, 200]])},
        )
        weight = steel_mass(g, 25, 500)
        self.assertAlmostEqual(weight["plates"], 600 * 700 * 40 * DENSITY)
        self.assertAlmostEqual(weight["keys"], 125 * 150 * 225 * DENSITY)
        self.assertAlmostEqual(weight["anchors"], pi * (25**2 * 490 + 40**2 * 25) * DENSITY)
        self.assertAlmostEqual(weight["total"], 500 + sum(weight[k] for k in ("plates", "keys", "anchors")))

    def test_ai_cannot_override_project_or_decide_capacity(self):
        plan = dict(move="KEEP", diameterPct=100, shiftPct=0)
        t = dict(pattern="PERIMETER", count=10, goal="BALANCED")
        with self.assertRaises(ValueError):
            search.validate_steps([dict(plan, transfer=t)])
        for bad in (
            None,
            dict(t, count=True),
            dict(t, count=32),
            dict(t, grade=1),
            dict(t, goal="APPROVE"),
            dict(t, pattern="OMIT"),
        ):
            with self.assertRaises(ValueError):
                search.validate_steps([dict(plan, transfer=bad)], True)
        for pattern in search.PATTERNS:
            for n in (8, 10, 12):
                points = search.anchor_points(pattern, n, 480, 540)
                self.assertEqual(len(set(map(tuple, points))), n)
                self.assertAlmostEqual(sum(x for x, y in points), 0)
                self.assertAlmostEqual(sum(y for x, y in points), 0)
        for o in (dict(maxAnchors=8, anchorMode="AUTO"), dict(maxAnchors=12, anchorMode="FOUR")):
            with self.assertRaises(ValueError):
                search.transfer_candidate({}, {}, o, "ROWS_Y", 10, "EDGE")
