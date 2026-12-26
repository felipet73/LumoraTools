"""Independent reference cases in N, mm and MPa for the footing study."""

import json
from math import hypot, pi, sqrt
import unittest
import numpy as np

from test_metal_space import sample_col, O, sample, space, pdf, base
from analytical_addon import metal_foundation as fd, metal_stm as stm


SOIL = dict(O, foundation=True, anchorMode="KEY", allowable=220, soilUlt=660, soilMu=0.5, liveMax=1.5)
G = [0, 0, 200000, 0, 0, 0]
U = [0, 0, 280000, 0, 0, 0]


class Fan(unittest.TestCase):
    def test_centered_square_equilibrium_and_forces(self):
        s = stm.fan(np.array([[400000.0, 0, 0]]), 2400, 900, 1200, 28)
        f = stm.detail(s, 0, 900, "U")
        np.testing.assert_allclose(f["reactions"], 100000)
        np.testing.assert_allclose(s["xy"][0], 600 * stm.QUADRANTS)
        np.testing.assert_allclose(s["C"], 100000 * hypot(900, sqrt(2) * 600) / 900)
        self.assertEqual(len(f["bars"]), 10)
        self.assertAlmostEqual(f["bars"][4]["force"], 25000 * 1200 / 900)
        self.assertAlmostEqual(f["bars"][5]["force"], sqrt(2) * 25000 * 1200 / 900)
        self.assertLess(f["residual"], 1.0e-8)

    def test_eccentric_quadrants_conserve_both_moments(self):
        a = np.array([[355000.0, 14e6, -80e6], [900000.0, -70e6, 60e6]])
        s = stm.fan(a, 2500, 810, 1200, 28)
        for i, (n, mx, my) in enumerate(a):
            f = stm.detail(s, i, 810, "U")
            r = np.array(f["reactions"])
            self.assertAlmostEqual(sum(r), n)
            self.assertAlmostEqual(r @ s["xy"][i, :, 1], mx, places=6)
            self.assertAlmostEqual(-r @ s["xy"][i, :, 0], my, places=6)
            self.assertLess(f["residual"], 1.0e-7)
            self.assertTrue(all(b["force"] < 0 if b["a"] == 0 else b["force"] > 0 for b in f["bars"]))

    def test_loss_of_compression_and_shallow_strut(self):
        for a in ((0, 0, 0), (-1, 0, 0), (400000, 90e6, 90e6), (np.nan, 0, 0)):
            with self.assertRaises(ValueError):
                stm.fan(np.array([a]), 2400, 900, 1200, 28)
        f = stm.fan(np.array([[400000.0, 0, 0]]), 2400, 300, 1200, 28)
        self.assertGreater(f["strength"]["Inclinación mínima"][0], 1)


class Foundation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = base.design(sample_col(), [("U", U)], SOIL)
        cls.b = dict(SOIL, footLimit=2800, footSide=2800, footThickness=1200, footMaxH=1200)

    def trial(self, S=G, F=U, clear=4400, fs=3, **kwargs):
        return fd.footing(
            self.base,
            {},
            dict(self.b, **kwargs),
            clear,
            (["S"], np.array([S]), np.array([fs])),
            (["U"], np.array([F]), np.array([1.4])),
        )

    def test_affine_pressure_and_arm(self):
        a, p, q = fd.contact(np.array([[1e4, 2e4, 5e5, 2e7, 2e7, 0]]), 2000, 1e5, 3000)
        np.testing.assert_allclose(a, [[6e5, -2e7, 4e7]])
        self.assertAlmostEqual(p[0], 6e5 / 9e6 - 6 * 6e7 / 3000**3)
        self.assertAlmostEqual(q[0], 6e5 / 9e6 + 6 * 6e7 / 3000**3)

    def test_dead_weight_once_and_independent_limits(self):
        r = self.trial()
        self.assertNotIn("error", r)
        weight = (1.2**2 * 0.6 + 2.8**2 * 1.2) * 24000
        q = (200000 + weight) / 2.8**2 / 1000
        self.assertAlmostEqual(r["qMax"], q)
        self.assertAlmostEqual(r["uMax"], q * 1.4)
        self.assertAlmostEqual(r["checks"]["Presión admisible"]["value"], q / 220)
        self.assertAlmostEqual(
            self.trial(fs=1.5)["checks"]["Capacidad portante FSIM"]["value"], 1.5 * q / 660
        )
        self.assertNotIn("Capacidad portante FSIM", self.trial(soilUlt=0)["checks"])
        self.assertIn("Presión admisible", self.trial(allowable=20)["error"])
        self.assertIn("FSIM", self.trial(soilUlt=45)["error"])
        self.assertGreaterEqual(r["grid"]["area"], 0.0018 * 2800 * 1200)
        self.assertLessEqual(r["grid"]["pitch"], 200)
        self.assertGreaterEqual(1200, self.base["cage"]["ld"] + 75 + 25 + 2 * r["grid"]["diameter"])

    def test_uplift_loss_of_contact_spacing_and_soil_missing(self):
        for row in (
            self.trial(F=[0, 0, -9e5, 0, 0, 0]),
            self.trial(S=[0, 0, 1e5, 3e8, 0, 0]),
            self.trial(clear=2700),
            self.trial(soilMu=0),
            self.trial(allowable=0),
            self.trial(footThickness=400, footMaxH=400),
        ):
            self.assertIn("error", row)
            self.assertNotIn("stm", row)
            json.dumps(row, allow_nan=False)
        self.assertIn("Deslizamiento", self.trial(S=[0, 0, 2e5, 0, 0, 2.0e8])["error"])

    def test_hairpins_each_rod_and_no_credit_against_breakout(self):
        forces = np.array([[0, 0, -80000, 0, 0, 0], [0, 0, 2e4, 0, 35000000, 0]])
        b = base.design(sample_col(), list(zip(["A", "B"], forces.tolist())), SOIL)
        before = json.dumps(b, sort_keys=True)
        h = stm.hairpins(b, forces, ["A", "B"], 28)
        self.assertEqual(len(h["pins"]), b["count"])
        self.assertAlmostEqual(h["capacity"], 0.75 * 420 * 2 * pi * h["diameter"] ** 2 / 4)
        self.assertGreaterEqual(h["end"] - h["crack"], h["ld"])
        self.assertAlmostEqual(max(p["tension"] for p in h["pins"]), b["tension"])
        for p, center in zip(h["pins"], b["centers"]):
            a, c = np.array(p["legs"])
            self.assertAlmostEqual(np.linalg.norm(a - c), 2 * h["radius"])
            self.assertLessEqual(np.linalg.norm(a - center), b["hef"] / 2)
        self.assertEqual(before, json.dumps(b, sort_keys=True))
        small = dict(b, cage=dict(b["cage"], span=100))
        self.assertIn("error", stm.hairpins(small, forces, ["A", "B"], 28))

    def test_service_cases_do_not_mix_earthquake_and_wind(self):
        F = np.eye(9)
        rows = list(fd.service_patterns(F, np.ones((9, 2)), 1.5))
        self.assertEqual(len(rows), len({r[0] for r in rows}))
        self.assertEqual({r[3] for r in rows}, {3, 2.5, 1.5})
        self.assertTrue(any(row[5] == 1 and row[6] == -0.3 for _, row, _, _ in rows))
        for _, row, _, _ in rows:
            self.assertFalse(np.any(row[5:7]) and np.any(row[7:9]))
            self.assertEqual(row[0], 1.0)
        with self.assertRaises(ValueError):
            fd.resize(sample_col(), [("U", U)], SOIL, [("S", G, 3)], [], 4000)

    def test_invalid_ranges(self):
        for opts in (
            dict(soilMu=-1),
            dict(liveMax=0.8),
            dict(footSide=5500),
            dict(pedestalLimit=450),
            dict(depthLimit=300),
            dict(anchorMode="FOUR"),
            dict(allowable=float("inf")),
        ):
            with self.assertRaises(ValueError):
                fd.validate(dict(SOIL, **opts))

    def test_resize_from_narrow_pedestal_and_preserve_failure(self):
        opts = dict(SOIL, pedestal=500, pedestalLimit=1200, depthLimit=600)
        b = fd.resize(sample_col(), [("U", U)], opts, [("S", G, 3)], [1.4], 3400)
        f = b["foundation"]
        self.assertFalse(f["error"])
        self.assertIn("error", f["history"][0])
        self.assertGreater(b["cage"]["side"], 500)
        self.assertLessEqual(f["pad"]["side"], 3400)
        self.assertEqual(f["volume"], min(r["volume"] for r in f["history"] if "error" not in r))
        self.assertEqual(opts["pedestal"], 500)
        r = fd.resize(
            sample_col(),
            [("U", U)],
            dict(SOIL, pedestalLimit=1200, depthLimit=600),
            [("S", G, 3)],
            [1.4],
            3400,
            True,
        )
        self.assertIn("PEAC", r["foundation"]["error"])

    def test_study_does_not_change_member_envelopes(self):
        reference = space.calculate(sample(), dict(SOIL, foundation=False))
        result = space.calculate(sample(), dict(SOIL, pedestalLimit=1200, depthLimit=600))
        self.assertEqual(reference["members"], result["members"])
        self.assertEqual(reference["model"]["cases"], result["model"]["cases"])
        self.assertTrue(all(b["foundation"]["service"] > 10 for b in result["bases"]))
        json.dumps(pdf.summary(result), allow_nan=False)
        self.assertTrue(pdf.document(result).startswith(b"%PDF"))
