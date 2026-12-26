"""Mechanics of column base alternatives. N, mm and MPa."""

import json
import unittest
from math import pi, sqrt

import numpy as np
from test_metal_space import base, sample_col, O
from analytical_addon import metal_pedestal as ps


def support(mode="AUTO", actions=None, **opts):
    if actions is None:
        actions = [("G", [0, 0, 2e5, 0, 0, 0]), ("E", [1e4, -2e4, 5e4, 15e6, 8e6, 2e6])]
    return base.design(sample_col(), actions, dict(O, anchorMode=mode, **opts))


class Pedestal(unittest.TestCase):
    def test_union_with_overlap_gap_and_clipping(self):
        lo = np.array([[0.0, 0], [1, 1], [8, 0], [1, 1]])
        self.assertEqual(base.union_area(lo, lo + 2), 11)
        centers = ps.layout(5, 5, 300, 300)
        T = np.full((2, 16), 5000.0)
        T[1, :-1] = 0
        ratio, _, _ = base.concrete(25, 1200, 600, centers, 20, 200, T)
        one = 0.70 * 0.75 * 10 * 5 * 200**1.5
        self.assertAlmostEqual(ratio[0], 80000 / (4 * one))
        self.assertAlmostEqual(ratio[1], 5000 / one)

    def test_unilateral_contact_every_group(self):
        for nx, ny in ps.GRIDS:
            centers = ps.layout(nx, ny, 240, 150)
            n = len(centers)
            self.assertEqual(n, 2 * (nx + ny - 2))
            self.assertEqual(n, len(set(map(tuple, centers))))
            loads = np.array([[2e5, 0, 0], [-2e5, 0, 0], [0, 2e7, -1e7], [0, -2e7, 1e7]])
            q, T = base.contact(600, 400, centers, loads, 5000, 100)
            self.assertGreater(q[0], 2e5 / 240000)
            self.assertEqual(q[1], 0)
            np.testing.assert_allclose(T[1], 2e5 / n)
            np.testing.assert_allclose(T[2], T[3, ::-1], atol=1e-6)

    def test_full_equilibrium_with_or_without_lug(self):
        forces = np.array([[80000.0, -35000.0, -50000.0, 4e7, -6e7, 2e7]])
        for nx, ny in ps.GRIDS:
            centers = ps.layout(nx, ny, 325, 195)
            for keyed in (False, True):
                v = ps.shear_forces(forces, centers, keyed)[0]
                np.testing.assert_allclose(v.sum(0), [0, 0] if keyed else forces[0, :2], atol=1e-6)
                self.assertAlmostEqual(sum(centers[:, 0] * v[:, 1] - centers[:, 1] * v[:, 0]), 2e7)
        np.testing.assert_allclose(ps.shift(forces, 150), [[-5e4, 4e7 + 35000 * 150, -6e7 + 80000 * 150]])

    def test_lug_bearing_and_grout_lever(self):
        F = np.array([[10000.0, 0.0, 0.0, 0.0, 0.0, 0.0]])
        a, checks = ps.select_key(F, O, 180)
        self.assertEqual(a["side"], 60)
        self.assertEqual(a["height"], 50)
        self.assertAlmostEqual(a["bearing"], 0.65 * 0.85 * 28 * 60 * 50)
        self.assertAlmostEqual(checks["Llave · apoyo local"][0], 1e4 / a["bearing"])
        b, more = ps.select_key(F, dict(O, grout=50), 180)
        self.assertEqual(b["arm"] - a["arm"], 25)
        self.assertGreater(more["Llave · CJP E70"][0], checks["Llave · CJP E70"][0])
        self.assertIsNone(ps.select_key(F, O, 59))

    def test_cage_and_development(self):
        cage, checks = ps.cage_design(np.array([[10000.0, 20000.0, 0.0, 0.0, 0.0, 0.0]]), O)
        self.assertGreaterEqual(cage["rho"], 0.01)
        self.assertLessEqual(cage["rho"], 0.06)
        self.assertAlmostEqual(cage["area"], cage["count"] * pi * cage["diameter"] ** 2 / 4)
        self.assertAlmostEqual((cage["ties"] - 1) * cage["pitch"] + cage["link"] + 2 * cage["cover"], 600)
        self.assertGreaterEqual(cage["ld"], max(300, 420 * cage["diameter"] / (1.1 * sqrt(28) * 2.5)))
        d = (1200 + cage["span"]) / 2
        self.assertAlmostEqual(
            checks["Pedestal · estribos V + T"][0],
            30000 * cage["pitch"] / (0.75 * 420 * 2 * d * pi * cage["link"] ** 2 / 4),
        )

    def test_search_minimum_mass_and_bounded_paths(self):
        b = support(maxAnchors=16)
        json.dumps(b, allow_nan=False)
        rows = b["search"]["alternatives"]
        self.assertEqual({r["count"] for r in rows}, {4, 6, 8, 12, 16})
        self.assertEqual({bool(r["key"]) for r in rows}, {False, True})
        self.assertEqual(b["kg"], min(r["kg"] for r in rows if r["peak"] <= 1))
        self.assertEqual(b["case"], b["governs"][b["critical"]])
        self.assertEqual(b["peak"], max(b["checks"].values()))
        self.assertEqual(b["count"], len(b["centers"]))
        self.assertGreater(b["search"]["tested"], len(rows))

    def test_single_mode_and_zero_torsion(self):
        for mode in ("RODS", "KEY"):
            b = support(mode, [("V", [12000, 0, 1e5, 1e6, -1e6, 0])], maxAnchors=4)
            self.assertEqual(bool(b["key"]), mode == "KEY")
            self.assertEqual(b["count"], 4)
            self.assertAlmostEqual(b["shear"], 0 if mode == "KEY" else 3000)
            self.assertAlmostEqual(b["contactActions"][2], -1e6 + 12000 * b["arm"])
            if mode == "KEY":
                self.assertGreater(b["checks"]["Hormigón · T + V"], 0)
                self.assertEqual(b["checks"]["Rotura de borde"], 0)

    def test_failed_search_cannot_be_converted_to_a_pass(self):
        b = support(actions=[("NEC 7.5", [1.8e6, 1.2e6, -2.7e6, 1.6e8, 2.4e8, 1.9e8])], pedestal=1400)
        self.assertEqual(b["search"]["passing"], 0)
        self.assertGreater(b["peak"], 1)
        self.assertEqual(b["peak"], min(x["peak"] for x in b["search"]["alternatives"]))
        self.assertGreater(b["checks"]["Cono de tracción"], 1)
        self.assertEqual(b["case"], "NEC 7.5")

    def test_small_pedestal_and_bad_inputs(self):
        self.assertIn("error", support(pedestal=400))
        self.assertIn("columna", support(pedestal=600, depth=1900)["error"])
        for opts in (dict(cover=39), dict(grout=80), dict(cageFy=float("nan")), dict(maxAnchors=17)):
            with self.assertRaises(ValueError):
                support(**opts)
        with self.assertRaises(ValueError):
            support("OTHER")
