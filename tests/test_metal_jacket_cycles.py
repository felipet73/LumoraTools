"""Synthetic envelopes only. The test values are not product data."""

import unittest
from math import pi
import numpy as np
from test_metal_layout import m  # noqa: F401
from analytical_addon import (
    metal_jacket_cycles as cycles,
    metal_jacket_fit as fit,
    metal_pile_tension as lift,
)


class JacketTests(unittest.TestCase):
    def setUp(self):
        self.test = dict(
            report="S",
            protocol="R",
            requiredProtocol="R",
            demandSource="N",
            detailReference="D1",
            requiredCycles=20,
            testedCycles=25,
            ribs=7,
            positiveMPa=7,
            reverseMPa=3,
            rangeMPa=9,
            residualMPa=8,
            slipLimitMM=1,
            slipMM=0.4,
            pileDMM=1050,
            fcMPa=28,
            **cycles.DETAIL,
        )
        self.demand = dict(positiveMPa=6, reverseMPa=2, rangeMPa=7.5)

    def test_concentric_reversed_and_zero(self):
        p = cycles.envelope(np.array([[1e6], [-2e6], [0.0]]), np.zeros((1, 2)), 525, 7, ["A", "B", "C"])
        k = 1.25e6 / (pi * (525**2 - 480**2) * 7)
        self.assertAlmostEqual(p["rangeMPa"], 3 * k)
        self.assertAlmostEqual(p["reverseMPa"], 2 * k)
        self.assertEqual((p["fromCase"], p["toCase"]), ("B", "A"))

    def test_coincident_fibre_not_sum_of_unrelated_peaks(self):
        forces = np.array([[1e6, 0], [0, 1e6], [0, 0]])
        xy = np.array([[620, 0], [0, 620]])
        p = cycles.envelope(forces, xy, 525, 7, ["X", "Y", "Z"])
        self.assertLess(p["rangeMPa"], p["positiveMPa"] + p["reverseMPa"])
        self.assertAlmostEqual(p["toMPa"] - p["fromMPa"], p["rangeMPa"])
        phi = np.arange(3600) * pi / 1800
        field = (
            1.25
            / 7
            * (
                forces.sum(1)[:, None] / p["areaMM2"]
                + 4 * 525 * (forces @ xy) @ np.array([np.cos(phi), np.sin(phi)]) / (pi * (525**4 - 480**4))
            )
        )
        self.assertAlmostEqual(p["rangeMPa"], np.ptp(field, axis=0).max(), places=6)

    def test_documented_block_does_not_approve_assembly(self):
        def compare(test):
            return cycles.check(self.demand, 1050, 28, 7, test)

        self.assertEqual(compare(None)["status"], "NO_TEST")
        cycles.validate(dict(gapMM=5, tests={"A": self.test}), ["A"])
        self.assertEqual(compare(self.test)["status"], "COVERED")
        self.assertFalse(compare(self.test)["approved"])
        for patch in (dict(fcMPa=35), dict(ribs=6), dict(protocol="P"), dict(pitchMM=175)):
            self.assertEqual(compare(dict(self.test, **patch))["status"], "MISMATCH")
        for patch in (
            dict(testedCycles=15),
            dict(reverseMPa=1, rangeMPa=8),
            dict(rangeMPa=7),
            dict(residualMPa=4),
            dict(slipMM=2),
        ):
            self.assertEqual(compare(dict(self.test, **patch))["status"], "EXCEEDED")

    def test_no_unknown_or_forged_capacity(self):
        for patch in (
            dict(approved=True),
            dict(requiredCycles=True),
            dict(slipMM=-1),
            dict(rangeMPa=12),
            dict(fcMPa=float("nan")),
        ):
            with self.assertRaises(ValueError):
                cycles.validate(dict(gapMM=5, tests={"A": dict(self.test, **patch)}), ["A"])
        for bad in ({"gapMM": 0, "tests": {}}, {"gapMM": 5, "tests": {"B": self.test}}):
            with self.assertRaises(ValueError):
                cycles.validate(bad, ["A"])
        g = dict(supports={"A": {}}, capFrame={"A": "EVEN"}, pileTie={"A": "COMPACT"})
        lift.validate(dict(g, jacketFit={"A": "WIDE"}))
        with self.assertRaises(ValueError):
            lift.validate(dict(g, jacketFit={"A": "PASS"}))

    def test_pitch_and_infeasible_target(self):
        pts = np.array([[x, y] for x in (-150, -60, 60, 150) for y in (-500, 500)])
        grid = (pts, np.full(8, 20.0), np.full(8, 40.0))
        (w, d, gaps), trials = fit.choose(grid, "WIDE", 12, lambda w, d: 6 / len(w))
        self.assertEqual(len(d), 8)
        self.assertEqual(min(gaps), 5)
        self.assertLess(max(gaps), 12)
        self.assertGreater(trials[0]["dc"], 1)
        self.assertLess(trials[-1]["dc"], 1)
        for i in range(len(w)):
            for j in range(i):
                self.assertGreaterEqual(
                    np.linalg.norm(w[i] - w[j]), max(3 * max(d[i], d[j]), d[i] + d[j] + 30)
                )

    def test_segment_piercing_shell_and_crown(self):
        def check(y, z):
            bar = dict(id="M", db=20, points=[[-1200, y, z], [1200, y, z]])
            return fit.sleeve_space([bar], np.zeros(2), 1500, 1200, 525, 850)

        for y, z in [(0, -2000), (720, -1650)]:
            with self.assertRaisesRegex(ValueError, "conflicto"):
                check(y, z)
        self.assertEqual(check(585, -2000), 30)
        self.assertIsNone(check(0, -1380))
