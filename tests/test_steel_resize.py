"""Independent section checks, story limits and a complete reanalysis."""

import math
import sys
import unittest
from copy import deepcopy
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from test_frame import SITE, bay, geo, fe, part
from analytical_addon import frame_stability as stability, steel_resize as resize, steel_biaxial as bi
from analytical_addon import reinforcement as steel, steel_checks as checks, steel_capacity as capacity


class Interaction(unittest.TestCase):
    def setUp(self):
        self.c = steel.layout(bay()[0], dict(vertical_d=20, tie=14, faces=3, side=1, hooked=1))

    def test_corner_compression_triangle_and_strip(self):
        # Diagonal block x + y <= 120, centroid at (40,40).
        k = math.sqrt(0.5)
        area, qx, qy = bi.block(400, 500, k, k, 120 * k)
        np.testing.assert_allclose([area, qx, qy], [7200, 7200 * 160, 7200 * 210])
        np.testing.assert_allclose(bi.block(400, 500, 1, 0, 100), [50000, 7500000, 0])
        np.testing.assert_allclose(bi.block(400, 500, 0, 1, 100), [40000, 0, 8000000])

    def test_uniaxial_intercepts_rectangular_section(self):
        c = steel.layout(part("Column", geo.COLUMN, 0, 0, 2, 0.35, 0.55, 4), dict(hooked=1, vertical_d=20))
        bars = tuple(c["bars"])
        my, mx, ok = bi.contours(350, 550, bars, 28, (500.0,))
        self.assertTrue(ok[0])
        for axis, w, h, computed in ((0, 550, 350, my[0, 0]), (1, 350, 550, mx[0, -1])):
            uniaxial = capacity.strength(w, h, capacity.layers(c, axis), 28, 500, reduced=True)
            self.assertAlmostEqual(computed, uniaxial, delta=0.005 * uniaxial)

    def test_concurrent_demand_not_independent_maxima(self):
        cases = {"1": (200, 120, 0), "2": (200, 0, 120)}
        single, _ = bi.evaluate(self.c, 28, 2.5, cases)
        self.assertLess(single["ratio"], 1.0)
        cases["3"] = (200, 120, -120)
        critical, _ = bi.evaluate(self.c, 28, 2.5, cases)
        self.assertEqual(critical["case"], "3")
        self.assertGreater(critical["ratio"], 1.0)
        opposite, _ = bi.evaluate(self.c, 28, 2.5, {"4": (200, -120, 120)})
        self.assertAlmostEqual(critical["ratio"], opposite["ratio"])
        self.assertAlmostEqual(critical["designX"], 120 * critical["deltaX"])

    def test_euler_and_axial_limits(self):
        pc = math.pi**2 * 0.2 * 4700 * math.sqrt(28) * (400**4 / 12) / 2500**2 / 1000
        self.assertAlmostEqual(bi.local_factor(400, 400, 2.5, 28, 0.375 * pc), 2.0)
        self.assertEqual(bi.local_factor(400, 400, 2.5, 28, -50), 1.0)
        self.assertIsNone(bi.local_factor(400, 400, 2.5, 28, 0.76 * pc))
        for p in (1e6, -1e6):
            self.assertEqual(bi.evaluate(self.c, 28, 2.5, {"7": (p, 5, 8)}), (None, "7"))


class Stories(unittest.TestCase):
    def test_magnification_boundaries(self):
        self.assertEqual(stability.magnifiers(0.099, 0.05), 1.0)
        self.assertAlmostEqual(stability.magnifiers(0.1, 0.05), 1 / 0.9)
        self.assertAlmostEqual(stability.magnifiers(0.3, 0.25), 1 / 0.7)
        self.assertAlmostEqual(stability.magnifiers(0.01, 1 / 3), 1.5)
        self.assertIsNone(stability.magnifiers(0.301, 0.01))
        self.assertIsNone(stability.magnifiers(0.01, 0.34))
        self.assertIsNone(stability.magnifiers(float("nan"), 0))

    def test_cumulative_loads_and_interstorey_difference(self):
        m = fe.solve(geo.generate(bay()), SITE)
        f = m["result"]["floors"][0]
        row = stability.stories(m)[0]
        self.assertAlmostEqual(row["P"], f["dead"] + 2 * 24)
        self.assertAlmostEqual(row["Pu"], 1.2 * f["dead"] + 2 * 24)
        self.assertAlmostEqual(row["V"], m["result"]["seismic"]["directions"]["x"]["base"])
        self.assertAlmostEqual(row["Qi"], row["P"] * abs(f["x"]["displacement"]) / (3 * row["V"]))
        top = deepcopy(f)
        top["z"] = 6.0
        top["ids"] = []
        for i in f["ids"]:
            n = deepcopy(m["nodes"][i])
            n["displacements"][0][5] *= 3
            top["ids"].append(len(m["nodes"]))
            m["nodes"].append(n)
        m["result"]["floors"].append(top)
        first, second = stability.stories(m)[:2]
        self.assertAlmostEqual(first["P"], row["P"] + f["dead"])
        self.assertAlmostEqual(first["V"], 2 * row["V"])
        self.assertAlmostEqual(second["delta"], 2 * row["delta"])

    def test_lateral_only_immutable_and_blocked(self):
        p = bay()
        p[0]["wx"] = 10.0
        m = fe.solve(geo.generate(p), SITE)
        original = deepcopy(m)
        rows = stability.stories(m)
        self.assertTrue(any(r["action"] == "WX" and r["Qi"] is None for r in rows))
        rows[0]["factor"] = 1.2
        amplified = stability.design_model(m, rows)
        self.assertEqual(m, original)
        for a, b in zip(m["bars"], amplified["bars"]):
            np.testing.assert_allclose(b["actions"], np.array(a["actions"]) * [1, 1, 1, 1, 1, 1.2, 1, 1, 1])
        for node in m["nodes"]:
            if not node["support"]:
                node["displacements"][0][5] = 1.0
        report = checks.audit(m, {p["name"]: steel.layout(p, {}) for p in m["parts"]})
        self.assertTrue(report["summary"]["unstable"])
        self.assertIsNone(report["summary"]["maxFactor"])
        self.assertGreater(report["summary"]["outside"], 0)
        self.assertEqual(report["joints"] + report["biaxial"], [])

    def test_gravity_columns_but_no_sway(self):
        m = fe.solve(geo.generate(bay()))
        report = checks.audit(m, {p["name"]: steel.layout(p, {}) for p in m["parts"]})
        self.assertEqual(report["stability"], [])
        self.assertEqual(report["summary"]["biaxialEnds"], 8)
        self.assertGreater(report["summary"]["capacityPending"], 0)


class Redesign(unittest.TestCase):
    def test_complete_resolve_and_beam_faces(self):
        data = dict(
            parts=bay(),
            site=dict(SITE, systemy="RC"),
            tolerance=0.01,
            assume=True,
            ignored=[],
            basis=[1, 0],
            beam=0.5,
            column=0.8,
            rigid=True,
        )
        cols = {p["name"] for p in data["parts"] if p["kind"] == geo.COLUMN}
        small = resize.geometry(resize.solve(data, "frame"), cols, -100)
        m = resize.solve(small, "frame")
        recipe = dict(
            hooked=1,
            faces=2,
            side=0,
            vertical_d=16,
            top=3,
            top_d=16,
            tie=10,
            start_pitch=65,
            end_pitch=65,
            pitch=65,
            start_n=1,
            end_n=1,
        )
        cages = {p["name"]: steel.layout(p, recipe) for p in m["parts"]}
        original = deepcopy((m, cages))
        proposal, new, info = resize.size(m, cages, selection=cols, max_growth=50)
        self.assertEqual((m, cages), original)
        self.assertEqual(new["C00"]["width"], 350)
        self.assertEqual(new["B0"]["length"], 5650)
        self.assertGreater(proposal["result"]["totals"][0], m["result"]["totals"][0])
        self.assertLess(info["after"]["outside"], info["before"]["outside"])
        self.assertLessEqual(info["after"]["pending"], info["before"]["pending"])
        self.assertFalse(
            resize.failures(checks.audit(proposal, new)) - resize.failures(checks.audit(m, cages))
        )
        for args in [dict(selection=set()), dict(step=0), dict(step=10, max_growth=500)]:
            with self.assertRaises(ValueError):
                resize.size(m, cages, **args)
        del cages["C00"]
        with self.assertRaises(ValueError):
            resize.size(m, cages)

    def test_loss_of_checks_is_not_improvement(self):
        m = fe.solve(geo.generate(bay()), SITE)
        cages = {p["name"]: steel.layout(p, {}) for p in m["parts"]}
        before = checks.audit(m, cages)
        reduced = deepcopy(before)
        reduced["summary"]["outside"] -= 1
        reduced["rows"].remove(next(r for r in reduced["rows"] if "biaxial" in r["item"]))
        self.assertFalse(resize.improves(before, reduced))

    def test_balanced_wind_couple_requires_a_more_detailed_method(self):
        p = bay()
        p[0]["wx"], p[2]["wx"] = 5.0, -5.0
        m = fe.solve(geo.generate(p), SITE)
        row = next(r for r in stability.stories(m) if r["action"] == "WX")
        self.assertEqual(row["V"], 0)
        self.assertIsNone(row["factor"])
