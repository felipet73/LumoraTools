"""Load paths and physical bars for continuous walls. No Blender dependency."""

import unittest
from copy import deepcopy
from math import dist
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
import test_steel_resize as frames
from analytical_addon import (
    steel_topology,
    steel_detail,
    steel_checks,
    wall_checks,
    wall_footing,
    wall_design,
    reinforcement,
)


class Walls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = frames.IterativeSearch()
        f.setUp()
        row = next(v for v in steel_topology.catalog(f.model, {"C00"}) if v["brief"]["kind"] == "wall")
        cls.m, cls.c, cls.before, cls.names = steel_topology.evaluate(f.model, f.cages, row)
        cls.solved, cls.rebuilt, cls.report, cls.plan = wall_design.design(cls.m, cls.c, 150)
        cls.host = next(p for p in cls.solved["parts"] if p["name"] == cls.names[0])
        cls.wall = cls.rebuilt[cls.names[0]]

    def test_sizing_recomputes_building_without_counting_column_ends_twice(self):
        self.assertNotIn(self.names[0], self.c)
        self.assertNotEqual(self.m["result"]["totals"], self.solved["result"]["totals"])
        before = self.before["summary"]
        stats = self.report["summary"]
        self.assertEqual(stats["biaxialEnds"], before["biaxialEnds"])
        self.assertEqual(
            (stats["reinforcedWalls"], stats["wallFoundations"], stats["wallOutside"]), (2, 2, 0)
        )
        self.assertGreater(stats["wallPending"], 0)
        self.assertGreater(stats["outside"], 0)  # failures elsewhere must remain visible
        self.assertGreater(self.wall["depth"], 200)
        for v in self.report["walls"]:
            self.assertLessEqual(v["pressure"]["service"], 150)
            self.assertGreaterEqual(v["pressure"]["minimum"], 0)
            self.assertGreaterEqual(v["embed"], wall_checks.anchorage(self.wall, self.host["fc"]))
            self.assertEqual(len(self.rebuilt[v["footing"]]["grids"]), 4)
            self.assertTrue(0 < v["critical"]["ratio"] <= 1)
            self.assertTrue(0 < v["shear"] <= 1)

    def test_existing_footing_is_reused_and_reinforced_if_empty(self):
        key = self.plan["additions"][0]
        cages = dict(self.rebuilt)
        cages.pop(key)
        model, new, _, plan = wall_design.design(self.solved, cages, 150)
        self.assertFalse(plan["additions"])
        self.assertEqual(self.solved["input"], model["input"])
        self.assertEqual(self.rebuilt[key], new[key])

    def test_no_soil_no_invented_pad_and_selection_is_respected(self):
        n = self.names[0]
        m, c, audit, plan = wall_design.design(self.m, self.c, 0, [n])
        self.assertEqual(plan["changed"], [n])
        self.assertFalse(plan["additions"])
        self.assertEqual(c[n]["options"]["embed"], 0)
        self.assertNotIn(self.names[1], c)
        self.assertTrue(
            any(r["state"] == "REVISAR" and "Zapata" in r["item"] and r["host"] == n for r in audit["rows"])
        )
        self.assertEqual(len(m["nodes"]), len(self.m["nodes"]))

    def test_infeasible_soil_and_unsupported_base_are_rejected(self):
        data = deepcopy(self.m["input"])
        for q in (-1, float("nan"), 1):
            with self.assertRaises(ValueError):
                wall_design.design(self.m, self.c, q)
        self.assertEqual(self.m["input"], data)
        m = deepcopy(self.solved)
        m["nodes"][self.host["base"]]["support"] = "PIN"
        with self.assertRaisesRegex(ValueError, "empotrada"):
            wall_design.design(m, self.rebuilt, 150)

    def test_rotated_curtains_and_schedule_match_paths(self):
        p = deepcopy(self.host)
        for bound in ("lo", "hi"):
            p[bound][:2] = p[bound][1::-1]
        c = reinforcement.layout(p, self.wall["options"])
        self.assertEqual(c["u"], 1)
        lines = list(reinforcement.paths(c, [1, 0]))
        self.assertEqual(steel_detail.count(c), len(lines))
        self.assertEqual(len(lines), sum(row[2] for row in reinforcement.schedule(c)))
        self.assertAlmostEqual(
            sum(dist(a, b) for _, _, pts in lines for a, b in zip(pts, pts[1:])),
            sum(row[4] for row in reinforcement.schedule(c)),
        )
        self.assertEqual(len({pts[0][0] for name, d, pts in lines if name == "Alma vertical"}), 2)
        self.assertLessEqual(min(c["levels"]), -300)
        self.assertEqual(sum(n == "Borde vertical" for n, _, _ in lines), 8)
        with self.assertRaises(ValueError):
            reinforcement.layout(p, dict(c["options"], pitch=0))

    def test_floor_actions_and_boundary_excess_are_exposed(self):
        q = wall_checks.demands(self.solved, self.host)
        self.assertEqual(len(q["loads"]), 2 * sum(k[0].isdigit() for k in self.solved["result"]["cases"]))
        q["drift"] = 0.04
        q["V"] *= 10
        r, data = wall_checks.verify(self.host, self.wall, q)
        self.assertTrue(data["required"])
        self.assertTrue(any(v["state"] == "FUERA" and "Cortante en" in v["item"] for v in r.rows))
        cage = reinforcement.layout(self.host, dict(self.wall["options"], tie=10, pitch=100))
        report = steel_checks.audit(self.solved, {**self.rebuilt, self.names[0]: cage})
        self.assertTrue(any(v["state"] == "FUERA" and "Confinamiento" in v["item"] for v in report["rows"]))

    def test_no_capacity_on_unsolved_input_and_uplift_is_flagged(self):
        report = steel_checks.audit(self.solved["input"], self.rebuilt)
        self.assertIsNone(report["summary"]["maxWallPM"])
        self.assertGreater(report["summary"]["wallPending"], 0)
        p = wall_footing.pressure(
            {"D": (100, 0, 0, 0, 0, 1), "7 EX+": (90, 0, 0, 500, 0, 0.9)}, 3, 2, 0.5, 24
        )
        self.assertLess(p["minimum"], 0)
        self.assertEqual(p["minimumCase"], "7 EX+")

    def test_roof_transfer_uses_concurrent_shear(self):
        from math import hypot

        q = wall_checks.demands(self.solved, self.host)
        self.assertEqual(len(q["transfers"]), 1)
        self.assertAlmostEqual(q["transfers"][0]["force"], max(hypot(v[2], v[3]) for v in q["cuts"]))

    def test_pressure_and_overstrength_reference(self):
        case = (300, 10, 0, 20, 0, 1)
        values = wall_footing.pressure({"D": case, "1": case}, 3, 2, 1, 24)
        self.assertAlmostEqual(values["service"], 84)
        self.assertAlmostEqual(values["minimum"], 64)
        phi, omega, b, t = wall_checks.envelope(dict(M=100, V=70, R=6, period=1), 200)
        self.assertEqual(phi, 2)
        self.assertAlmostEqual(omega, 1 + 1.5 * 0.267)
        self.assertAlmostEqual(b, 140 * omega)
        self.assertAlmostEqual(t, b * 0.6)
