"""Preliminary wall detailing uses simultaneous combinations and physical openings."""

from copy import deepcopy
import math
import unittest
from unittest.mock import patch

import test_wall_design as examples
from analytical_addon import fem_design as fd, fem_cage, wall_fem, steel_detail, reinforcement, steel_checks


class NetSteel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        examples.Walls.setUpClass()
        cls.m = deepcopy(examples.Walls.solved)
        cls.name = examples.Walls.names[0]
        cls.holes = {cls.name: [[0.6, 1.4, 0, 2.1]]}
        cls.m["fem"] = wall_fem.study(cls.m, cls.holes)
        cls.trial, cls.cages, cls.it = fd.propose(cls.m, 450, cls.m["fem"]["settings"])
        cls.c = cls.cages[cls.name]

    def test_openings_and_critical_sections(self):
        s = self.c["spec"]
        self.assertEqual(len(s["beams"]), 1)
        panel = next(p for p in self.trial["fem"]["panels"] if p["host"] == self.name)
        cases = self.trial["fem"]["strengthCases"]
        groups = fd.sections(panel, cases)
        for section in s["sections"]:
            v = section["critical"]
            self.assertIn(
                (v["case"], v["z"], v["N"], v["M"], v["V"]), groups[section["left"], section["right"]]
            )
            self.assertLessEqual(v["ratio"], 1)
        for b, item in zip(s["beams"], panel["couplings"]):
            critical = b["critical"]
            self.assertEqual(
                item["ends"][critical["z"]]["actions"][cases.index(critical["case"])],
                [critical[k] for k in ("N", "M", "V")],
            )
            self.assertAlmostEqual(b["shear"], max(e["V"] for e in item["ends"]))
            self.assertGreaterEqual(b["provided"], b["required"])
        self.assertEqual(self.m["fem"]["additional"], self.holes)
        self.assertGreaterEqual(s["rho"], 0.0025)
        self.assertLessEqual(s["Vu"], s["phiVn"])

    def test_curve_inventory_and_cover(self):
        bars = self.c["paths"]
        self.assertEqual(len(bars), steel_detail.count(self.c))
        self.assertEqual(len(bars), sum(r[2] for r in reinforcement.schedule(self.c)))
        for role in (
            "Jamba vertical",
            "Borde vertical",
            "Estribo de jamba",
            "Acople superior",
            "Acople inferior",
            "Estribo de acople",
        ):
            self.assertTrue(any(r == role for r, _, _ in bars), role)
        for role, d, points in bars:
            for a, b in zip(points, points[1:]):
                self.assertGreater(math.dist(a, b), 0)
                for x, y, z in (a, b, [(x + y) / 2 for x, y in zip(a, b)]):
                    for l, r, low, high in self.c["spec"]["holes"]:
                        self.assertGreaterEqual(
                            math.hypot(max(l - x, 0, x - r), max(low - z, 0, z - high)) + 0.001, 40 + d / 2
                        )
        proposed = steel_checks.audit(self.trial, self.cages)["summary"]["femSteel"]
        self.assertEqual(len(proposed), len(self.cages))

    def test_concurrent_actions_not_independent_peaks(self):
        loads = [("A", 3, 77, -20, 5), ("B", 6, 12, 70, -9)]
        with patch.object(fd, "strength", side_effect=[21, 120]) as capacity:
            critical = fd.envelope(28, 300, 600, ((80, 200), (520, 200)), loads)
            self.assertEqual(critical["case"], "A")
            self.assertEqual([call.args[-1] for call in capacity.call_args_list], [77, 12])
        self.assertIsNone(fd.envelope(28, 300, 600, ((80, 200), (520, 200)), [("C", 0, 0, 1e6, 1)]))

    def test_invalid_openings_and_loads(self):
        with self.assertRaisesRegex(ValueError, "Jambas"):
            fem_cage.intervals(2000, [(400, 1200, 0, 1900), (420, 1220, 3000, 4900)])
        with self.assertRaisesRegex(ValueError, "Cortante"):
            fd.distribution({(0, 600): [("A", 0, 10, 3, 1e6)]}, 300, 28)
        self.assertTrue(fem_cage.intersects([0, 0, 0], [2, 0, 3], [0.5, 1.5, 1, 2], 0))
        other = deepcopy(self.trial)
        other["fem"]["settings"]["step"] = 0.2
        self.assertNotEqual(fd.source(other), self.c["options"]["source"])

    def test_diagonals_fit_actual_development(self):
        choice = fd.diagonals(500, 1200, 800, 150, 28, 1200, 84)
        self.assertGreaterEqual(choice["diagonalCapacity"], 150)
        self.assertAlmostEqual(choice["run"] * math.hypot(1, choice["rise"] / 800), choice["ld"])
        with self.assertRaisesRegex(ValueError, "diagonal"):
            fd.diagonals(300, 500, 700, 1000, 28, 150, 84)
