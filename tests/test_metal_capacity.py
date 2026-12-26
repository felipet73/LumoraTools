"""Independent equilibrium and screening checks for the X-braced capacity path."""

import json
from math import pi
import unittest
from unittest.mock import patch

import numpy as np

from test_metal_lateral import demo, OPTIONS, space, brace, pdf
from analytical_addon import metal_peac as cp, metal_gusset as gusset


class Capacity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = space.calculate(demo(), OPTIONS)

    def test_expected_column_curve_and_connection_envelope(self):
        for L in (1000.0, 5000.0, 12000.0):
            d = brace.section(168.3, 8, L, 1.0)
            d.update(tension=0.0, compression=0.0)
            cp.demands(d)
            fy = 1.4 * 290
            fe = pi**2 * 200000 / (L / d["r"]) ** 2
            expected = d["area"] * min(
                fy, 1.14 * (fy * 0.658 ** (fy / fe) if fy / fe <= 2.25 else 0.877 * fe)
            )
            self.assertAlmostEqual(d["buckling"], expected)
            self.assertAlmostEqual(d["post"], 0.3 * expected)
            self.assertAlmostEqual(d["transferC"], max(1.1 * 1.4 * d["phiC"] / 0.9, 1.1 * expected))
            self.assertAlmostEqual(d["transferT"], fy * d["area"])
        d.update(tension=1e8, compression=2e8)
        cp.demands(d)
        self.assertEqual((d["transferT"], d["transferC"]), (1e8, 2e8))

    def test_mechanism_equilibrium_and_sign_reversal(self):
        nodes = [(0, 0, 0), (4, 0, 0), (0, 0, 3), (4, 0, 3)]
        rows = [
            dict(axis="X", i=i, j=3 - i, length=5, expectedT=100.0, buckling=50.0, post=15.0)
            for i in (0, 1)
        ]
        for sign in (-1, 1):
            for post, C in ((False, 50), (True, 15)):
                f = cp.mechanism(rows, nodes, [0, 1], 0, sign, post).reshape(-1, 6)
                self.assertAlmostEqual(f[:, 0].sum(), sign * (100 + C) * 0.8)
                self.assertAlmostEqual(f[:, 2].sum(), 0)
                self.assertAlmostEqual(f[0 if sign > 0 else 1, 2], 60)
                self.assertAlmostEqual(f[1 if sign > 0 else 0, 2], -C * 0.6)
                self.assertAlmostEqual(f[2:, 0].sum(), 0)
                self.assertAlmostEqual(-f[:, 2] @ np.array(nodes)[:, 0], 3 * sign * (100 + C) * 0.8)
                np.testing.assert_allclose(f[:, [1, 3, 4, 5]], 0)

    def test_two_floors_common_story_shear_cancels(self):
        nodes = [(x, 0, z) for z in (0, 3, 6) for x in (0, 4)]
        rows = [
            dict(axis="X", i=i, j=i + 3 - 2 * (i % 2), length=5, expectedT=100.0, buckling=50.0)
            for i in range(4)
        ]
        f = cp.mechanism(rows, nodes, [0, 1], 0, 1, False).reshape(-1, 6)
        self.assertAlmostEqual(f[:, 0].sum(), 120.0)
        self.assertAlmostEqual(-f[:, 2] @ np.array(nodes)[:, 0], 720.0)

    def test_capacity_loads_are_separate_from_drift_and_truss_sizing(self):
        model = self.r["model"]
        controls = self.r["capacity"]
        self.assertEqual(controls["cases"], 112)
        self.assertFalse(controls["failed"])
        rows = {c["case"]: c for c in model["cases"]}
        self.assertEqual(len(rows), len(model["cases"]))
        self.assertIn("CP5 X+C 0.3Y-P", rows)
        self.assertIn("CP7 X-P Y+C", rows)
        self.assertEqual(len(controls["columns"]), 4)
        for c in controls["columns"]:
            self.assertIn(c["case"], rows)
            self.assertTrue(c["case"].startswith("CP"))
            self.assertGreater(c["tension"], 0)
            self.assertGreater(c["compression"], 0)
        for c in rows.values():
            np.testing.assert_allclose(np.sum(c["reactions"], axis=0)[:3], -np.array(c["load"]), atol=1e-6)
        self.assertAlmostEqual(rows["CP7 X+C"]["load"][2], rows["7 EX+ ex+"]["load"][2])
        self.assertAlmostEqual(rows["CP5 Y-P"]["load"][2], rows["5 EY+ ey+"]["load"][2])
        self.assertTrue(all(not d["tCase"].startswith("CP") for d in model["braces"]))
        self.assertTrue(all(not d["cCase"].startswith("CP") for d in model["braces"]))

    def test_gusset_cross_and_cap_references(self):
        bays = self.r["capacity"]["bays"]
        self.assertEqual(len(bays), 4)
        for g in bays:
            self.assertEqual(g["failed"], 0)
            self.assertEqual(len(g["ends"]), 4)
            self.assertTrue(all(e["free"] >= g["width"] and e["leg"] >= 3 for e in g["ends"]))
            self.assertGreater(g["cross"]["vm"], 0)
            self.assertAlmostEqual(
                g["cross"]["checks"]["Cruce · von Mises"], g["cross"]["vm"] / (0.9 * 345)
            )
            for e in g["ends"]:
                self.assertAlmostEqual(
                    e["checks"]["J4 · fluencia"], g["T"] / (0.9 * 345 * 2 * e["t"] * g["width"])
                )
                self.assertGreater(e["checks"]["J2 · filete vertical"], 0)
                self.assertGreaterEqual(e["depth"], 4 * e["leg"])
        restricted = gusset.design(self.r["model"], self.r["members"], dict(OPTIONS, gussetMax=12))
        self.assertTrue(all(g["failed"] and g["cap"]["peak"] > 1 for g in restricted))
        with self.assertRaises(ValueError):
            gusset.design(self.r["model"], self.r["members"], dict(OPTIONS, gussetK=0))

    def test_support_resolution_both_column_orientations(self):
        for web in (0, 1):
            R = space.solver.AXES[2] if not web else np.array([[0, 0, 1], [-1, 0, 0], [0, -1, 0]])
            col = dict(name="C", web=web, i=0, length=3000, section=(400, 200, 10, 16), cap=dict(Zx=1e6))
            e = dict(
                T=np.kron(np.eye(4), R),
                actions=[("CP5", 0, 10, 4, 5, 6, 7, 8), ("CP7", 0, -9, 0, 0, 0, 0, 0)],
            )
            row = dict(i=0, j=1, length=5, transferT=100.0, transferC=50.0, expectedM=10.0)
            cases, info = cp.support(col, e, [row], [(0, 0, 0), (4, 0, 3)], OPTIONS)
            self.assertEqual(len(cases), 64)
            self.assertAlmostEqual(info["down"], 40)
            self.assertAlmostEqual(info["up"], 69)
            self.assertAlmostEqual(info["vx"], 87 if web else 86)
            self.assertAlmostEqual(info["vy"], 6 if web else 7)
            self.assertAlmostEqual(info["mx"], 10 if web else 11)
            self.assertAlmostEqual(info["my"], 15 if web else 14)
            self.assertAlmostEqual(info["mz"], 16.0)
            self.assertEqual(len({tuple(row) for _, row in cases}), 64)

    def test_base_failure_and_pdf_round_trip(self):
        self.assertTrue(all(b["peak"] > 1 and b["case"].startswith("NEC 7.5") for b in self.r["bases"]))
        s = pdf.summary(self.r)
        self.assertEqual(len(s["capacity"]["supports"]), 4)
        self.assertEqual(
            pdf.document(self.r), pdf.document(json.loads(json.dumps(self.r, allow_nan=False)))
        )

    def test_unbraced_and_unstable_cases_cannot_appear_as_passes(self):
        plain = space.calculate(demo(), dict(OPTIONS, braceAxes="NONE"))
        self.assertIsNone(plain["capacity"])
        self.assertFalse(any(c["case"].startswith("CP") for c in plain["model"]["cases"]))
        actual = space.equilibrium

        def unstable(*args):
            if args[-3].startswith("CP7"):
                raise ValueError("Inestabilidad " + args[-3])
            return actual(*args)

        with patch.object(space, "equilibrium", unstable):
            partial = space.calculate(demo(), dict(OPTIONS, braceAxes="Y"))
        self.assertEqual(partial["capacity"]["cases"], 4)
        self.assertEqual(len(partial["capacity"]["failed"]), 4)
        self.assertTrue(any("incompleto" in line for line in partial["reviews"]))
        self.assertTrue(pdf.document(partial).startswith(b"%PDF"))
