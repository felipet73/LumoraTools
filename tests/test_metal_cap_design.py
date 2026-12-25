"""Pile group search and trial detailing independent of Blender or cloud."""

import json
import unittest
import numpy as np
from test_metal_pile_stm import fixture
from analytical_addon import metal_cap_design as design, metal_cap_ties as bars, metal_pile_stm as stm


class CapDesign(unittest.TestCase):
    def setUp(self):
        self.data, self.bases, self.choice, self.group, self.o = fixture()
        self.data.update(sides=np.array([1.5] * 4), ld=1.45)
        self.o.update(footThickness=1500, footMaxH=2000, footSide=2200, sharedEdge=2700)

    def test_geometry_keeps_project_limits_and_three_diameters(self):
        samples = list(design.candidates(self.data, self.o))
        self.assertTrue(samples)
        self.assertGreater(len({s[2] for s in samples[:10]}), 1)
        self.assertTrue(any(e[0] != e[1] for _, e, _, _ in samples))
        for h, e, grid, pitch in samples:
            self.assertTrue(1.63 <= h <= 2)
            self.assertLessEqual(max(e), 2.7)
            self.assertGreaterEqual(min(pitch), 2.25 - 1e-9)
            self.assertTrue(
                np.all(
                    (np.asarray(grid) - 1) * pitch + 1.25 <= np.array([6, 4.5]) + 2 * np.array(e) + 1.0e-9
                )
            )
        self.assertFalse(list(design.candidates(self.data, dict(self.o, footMaxH=1620))))
        row = dict(size=[10.8, 9.3], h=2.0, layout=[5, 4], pitch=[2.25, 2.25])
        local = list(design.refine(self.data, self.o, row))
        self.assertTrue(any(2.25 < p[0] < 2.38 for h, e, g, p in local))
        self.assertLessEqual(max(h for h, e, g, p in local), 2)

    def test_economy_cannot_override_excess(self):
        row = dict(peak=1.0, volume=200, steel=120, failures=0, ratio=0.98)
        cheap = dict(row, volume=110, steel=50, peak=1.001, failures=1)
        for goal in design.GOALS:
            self.assertLess(design.rank(row, goal), design.rank(cheap, goal))
        with self.assertRaises(ValueError):
            design.rank(row, "IGNORE")
        lighter = dict(row, steel=80, volume=300)
        self.assertLess(design.rank(row, "VOLUME"), design.rank(lighter, "VOLUME"))
        self.assertLess(design.rank(lighter, "STEEL"), design.rank(row, "STEEL"))

    def test_reversals_net_area_and_bar_schedule(self):
        args = self.data, self.bases, self.choice, self.group, self.o
        bare = stm.audit(*args)
        path = stm.audit(*args, detailing=True)
        self.assertGreater(
            max(h["bearing"] for h in path["heads"]), max(h["bearing"] for h in bare["heads"])
        )
        self.assertEqual({d["case"] for d in path["diagram"]["demands"]}, {"plus", "minus"})
        plan = bars.reinforce(path, dict(self.choice, groups=[self.group]), self.o)
        self.assertEqual(plan["ties"] + plan["unsupported"], path["unresolved"])
        self.assertGreater(plan["bars"], 0)
        self.assertEqual(sum(t["count"] for t in plan["schedule"]), plan["bars"] + plan["unplaced"])
        json.dumps(plan, allow_nan=False)
        keep = []
        diam = []
        for row in plan["schedule"]:
            self.assertGreaterEqual(row["provided"], row["area"])
            for i, line in enumerate(row["lines"]):
                curve = bars.centerline(line, row["radius"])
                self.assertAlmostEqual(curve[0, 2], -row["ld"])
                self.assertAlmostEqual(np.linalg.norm(curve[-1] - curve[-2]), row["upper"])
                self.assertGreater(np.min(np.linalg.norm(np.diff(curve, axis=0), axis=1)), 0)
                if i not in row.get("move", []):
                    keep.append(curve)
                    diam.append(row["db"])
        self.assertFalse(bars.clash(keep, diam))
        self.assertEqual(len(keep), plan["bars"] - plan["relocate"])
        blocked = bars.reinforce(path, dict(self.choice, groups=[self.group]), dict(self.o, pileLength=0.2))
        self.assertEqual(blocked["bars"], 0)
        self.assertTrue(blocked["unplaced"] and blocked["issues"])

    def test_clash_is_three_dimensional_and_includes_parallel_lines(self):
        a = np.array([[-2000.0, 0, 0], [2000.0, 0, 0]])
        b = np.array([[0.0, -1700, 0], [0, 1700, 0]])
        self.assertEqual(bars.clash([a, b + [0, 0, 44]], [20, 20]), {0, 1})
        self.assertFalse(bars.clash([a, b + [0, 0, 45]], [20, 20]))
        self.assertEqual(bars.clash([a, a + [0, 53, 0]], [16, 32]), {0, 1})
        self.assertFalse(bars.clash([a, a + [0, 56, 0]], [16, 32]))
