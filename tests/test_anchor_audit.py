"""Local component and group envelopes, kept separate from certification."""

from copy import deepcopy
from itertools import product
from math import sqrt
import unittest

import numpy as np
from test_metal_anchor_transfer import COL, LIMITS, OPTIONS, trial
from analytical_addon import metal_anchor_audit as audit, metal_foundation as fd


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        signed = [(-q, q) for q in LIMITS]
        signed[2] = (-LIMITS[2], 3057988)
        cls.F = np.array(list(product(*signed)), dtype=float)
        cls.b = trial([(str(i), v) for i, v in enumerate(cls.F)], optimizeSTM=True, hookReserve=20)

    def test_reserve_keeps_concrete_and_weld_failures(self):
        b = self.b
        a = b["transfer"]["audit"]
        self.assertGreaterEqual(a["margin"], 20)
        self.assertGreater(b["hef"], 820)
        self.assertEqual(len(a["missing"]), 3)
        self.assertGreater(a["rangeMPa"], 0)
        self.assertAlmostEqual(a["netArea"], 2400**2 - b["key"]["pocket"] ** 2)
        self.assertGreater(next(v["ratio"] for v in a["rows"] if v["name"].startswith("T + V")), b["peak"])
        self.assertGreater(next(v["ratio"] for v in a["rows"] if "columna" in v["name"]), 1)
        self.assertLessEqual(a["option"]["ratio"], 1)
        self.assertIn("validar", b["foundation"]["error"])

    def test_zero_and_isolated_rod_projection(self):
        b = self.b
        T = np.zeros((2, b["count"]))
        T[1, 0] = 5000
        ratios, areas = audit.cone(b, T, 28)
        self.assertEqual(ratios[0], 0)
        s = b["hef"] * 1.5
        area = (s + b["edge"]) ** 2 - b["key"]["pocket"] ** 2
        self.assertEqual(areas[1], area)
        self.assertAlmostEqual(
            ratios[1],
            5000
            / (
                0.70
                * 0.75
                * 10
                * sqrt(28)
                * b["hef"] ** 1.5
                * (0.7 + 0.3 * b["edge"] / s)
                * area
                / (9 * b["hef"] ** 2)
            ),
        )

    def test_cyclic_extremes_are_from_the_same_rod(self):
        b = self.b
        T = np.zeros((2, b["count"]))
        T[:, 0] = [400000, 390000]
        T[:, 1] = [210000, 10000]
        a = audit.review(
            COL,
            b,
            b["foundation"]["hairpins"],
            self.F[:2],
            T,
            ["A", "B"],
            dict(OPTIONS, cyclicRange=125, stretchLength=500, linkResistance=5),
        )
        self.assertEqual(a["missing"], [])
        self.assertEqual(a["rod"], 2)
        self.assertEqual(a["rangeCase"], "B / A")
        self.assertEqual(a["rangeKN"], 200)
        self.assertAlmostEqual(a["rangeMPa"], 200000 / b["area"])
        self.assertAlmostEqual(next(v["ratio"] for v in a["rows"] if v["name"].startswith("Rango")), 1.6)
        self.assertGreater(next(v["ratio"] for v in a["rows"] if "cierres" in v["name"]), 1)
        self.assertTrue(a["evidence"])

    def test_pure_torsion_joint_and_stress_signs(self):
        F = np.zeros((2, 6))
        F[:, 5] = [1e8, -1e8]
        b = self.b
        steel, concrete, v = audit.interface(F, b, 28, False)
        np.testing.assert_allclose(v, 2e8 / b["cage"]["span"])
        self.assertAlmostEqual(steel[0], v[0] / (0.75 * 0.6 * 420 * b["cage"]["area"]))
        self.assertGreater(concrete[1], 0)
        np.testing.assert_allclose(audit.interface(F, b, 28, True)[0], steel * 0.6)
        for values in audit.weld(F, COL, b):
            self.assertAlmostEqual(*values)
            self.assertGreater(values[0], 0)
        F[:, 5] = 0
        F[:, 2] = [10000, -10000]
        u = audit.weld(F, COL, b)[0]
        d, w, tw, tf = COL["section"]
        np.testing.assert_allclose(u, 10000 / ((2 * w * tf + tw * (d - 2 * tf)) * 0.9 * 220))

    def test_development_requires_valid_foundation_and_matching_group(self):
        for name, depth in (("other", None), (self.b["name"], 1000)):
            b = deepcopy(self.b)
            audit.finish(
                b,
                dict(selected=0, error="", alternatives=[dict(error="", groups=[dict(names=[name])], h=1)]),
            )
            a = b["transfer"]["audit"]
            self.assertEqual(a["available"], depth)
            if depth:
                self.assertGreater(a["rows"][-1]["ratio"], 1)
            else:
                self.assertIn("espesor", a["missing"][-1])
        for key in ("hookReserve", "stretchLength", "cyclicRange", "linkResistance", "roughJoint"):
            with self.assertRaises(ValueError):
                fd.validate(dict(OPTIONS, **{key: -1}))
