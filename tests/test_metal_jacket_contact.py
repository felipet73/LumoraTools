"""Closed forms and synthetic calibration. No test is project evidence."""

import unittest
import numpy as np
from test_metal_layout import m as fixture  # noqa: F401
from analytical_addon import metal_jacket_cycles as base, metal_jacket_contact as contact


class ContactTests(unittest.TestCase):
    def setUp(self):
        self.sleeve = contact.Sleeve(525, 7, 24, base.DETAIL)
        self.p = contact.sensitivity(28)
        self.test = dict(
            report="synthetic",
            demandSource="lab",
            protocol="A",
            requiredProtocol="A",
            detailReference="mock",
            pileDMM=1050,
            ribs=7,
            fcMPa=28,
            **base.DETAIL,
            testedCycles=4,
            requiredCycles=3,
            positiveMPa=10,
            reverseMPa=5,
            rangeMPa=12,
            residualMPa=10,
            slipLimitMM=0.5,
            slipMM=0.1,
        )
        self.data = dict(
            self.p,
            report="synthetic",
            demandSource="lab",
            calibration="test",
            setLimitMM=0.5,
            lossLimit=0.8,
            history=[dict(low="B", high="A", cycles=3)],
        )

    def test_elastic_annulus_and_axial_transfer(self):
        s = self.sleeve
        np.testing.assert_allclose(np.sum(s.area), np.pi * (525**2 - 480**2))
        second = np.pi * (525**4 - 480**4) / 4
        np.testing.assert_allclose((s.B[:, 1:] ** 2).T @ s.area * 525**2, second)
        target = np.array([[1e5, 0, 0], [-1e5, 0, 0], [0, 6e4, -4e4]])
        (_, state), slip, pressure, loss, err = s.solve(target, self.p)
        np.testing.assert_allclose(pressure, self.p["stiffnessMPaMM"] * slip)
        np.testing.assert_allclose((pressure * s.area).sum(axis=1) @ s.B, target, atol=1e-6)
        np.testing.assert_allclose(pressure[0], -pressure[1])
        self.assertTrue(np.all(np.diff(pressure[0, :, 0]) < 0))
        self.assertEqual(loss.max(), 0)
        self.assertEqual(state[0].max(), 0)
        self.assertLess(err, 1e-5)

    def test_gap_has_no_artificial_reaction(self):
        p = dict(self.p, gapMM=0.1)
        pressure = contact.law(np.array([0.099, 0, -0.099]), (0.0, 0.0, 0.0), p)[0]
        np.testing.assert_array_equal(pressure, 0)
        loads = np.array([[0.01, 0.0, 0.0], [1e6, 0.0, 0.0], [-1e6, 0.0, 0.0]])
        _, slip, stress, _, _ = self.sleeve.solve(loads, p)
        self.assertGreater(slip[0].max(), 0.1)
        np.testing.assert_allclose((stress * self.sleeve.area).sum(1) @ self.sleeve.B, loads, atol=1e-6)

    def test_irreversibility_unloading_and_independent_faces(self):
        old = (0.0, 0.0, 0.0)

        def step(u, previous):
            return contact.law(np.array([u]), previous, self.p)

        peak, tangent, state, loss = step(0.17, old)
        self.assertGreater(state[0].max(), 0)
        derivative = (step(0.170001, old)[0] - step(0.169999, old)[0]) / 2e-6
        np.testing.assert_allclose(tangent, derivative, rtol=1e-6)
        unloaded, _, updated, d = step(0, state)
        self.assertEqual(float(unloaded[0]), 0)
        self.assertGreater(d.max(), loss.max())
        self.assertEqual(d[0, 1], 0)
        self.assertLess(step(0.17, updated)[0][0], peak[0])
        self.assertAlmostEqual(float(step(-0.17, updated)[0][0]), -float(peak[0]))
        np.testing.assert_array_equal(step(0.17, old)[0], peak)

    def test_force_controlled_damage_and_history_isolation(self):
        loads = np.array([[3.2e6, 0.0, 0.0], [-0.1e6, 0.0, 0.0]])

        def solve(n):
            return contact.analyse(
                self.sleeve, loads, ["A", "B"], self.p, [dict(low="B", high="A", cycles=n)], 10.71
            )

        one, _ = solve(1)
        many, trace = solve(4)
        self.assertGreater(many["loss"], one["loss"])
        self.assertGreater(many["slipMM"], one["slipMM"])
        self.assertEqual(len(trace), 4 + 8 * 4)
        self.assertEqual(solve(1)[0], one)
        self.assertEqual(many["states"], 2)

    def test_mesh_resolution_and_rotated_equilibrium(self):
        target = np.array([[2.5e6, 1e5, -1e5], [2.5e6, 1e5, 1e5]])
        peaks = []
        for sectors in contact.MESH.values():
            m = contact.Sleeve(525, 7, sectors, base.DETAIL)
            _, _, pressure, _, _ = m.solve(target, self.p)
            np.testing.assert_allclose((pressure * m.area).sum(1) @ m.B, target, atol=0.05)
            np.testing.assert_allclose(pressure[0].max(), pressure[1].max())
            peaks.append(pressure.max())
        self.assertLess(np.ptp(peaks), 0.01)

    def test_project_and_limits(self):
        def run(record, test=None):
            t = test or self.test
            cfg = dict(gapMM=5, tests={"S": t}, contact={"S": record} if record else {})
            base.validate(cfg, ["S"])
            demand = dict(positiveMPa=6, reverseMPa=1, rangeMPa=7, fromCase="B", toCase="A")
            row = dict(name="S", cyclic=base.check(demand, 1050, 28, 7, t))
            return contact.screen(
                row,
                {},
                np.array([[3.2e6], [-0.1e6]]),
                np.array([[0.0, 0.0]]),
                ["A", "B"],
                "STANDARD",
                cfg,
                10.71,
            )

        self.assertEqual(run(None)["status"], "SENSITIVITY")
        result = run(self.data)
        self.assertEqual(result["status"], "COVERED")
        self.assertFalse(result["approved"])
        for change in [dict(lossLimit=0.001), dict(setLimitMM=0.001)]:
            self.assertEqual(run(dict(self.data, **change))["status"], "EXCEEDED")
        self.assertEqual(run(self.data, dict(self.test, ribs=9))["status"], "MISMATCH")
        for blocks in (
            [dict(low="X", high="A", cycles=3)],
            [dict(low="B", high="A", cycles=1), dict(low="A", high="B", cycles=2)],
        ):
            self.assertEqual(run(dict(self.data, history=blocks))["status"], "INCOMPLETE")
        too_many = dict(self.data, history=[dict(low="B", high="A", cycles=251)])
        self.assertEqual(run(too_many, dict(self.test, requiredCycles=251))["status"], "INCOMPLETE")
        for bad in [
            dict(approved=True),
            dict(unloadingRate=-0.1),
            dict(report="different"),
            dict(gapMM=True),
            dict(history=[dict(low="B", high="A", cycles=2)]),
            dict(crackMPa=float("inf")),
        ]:
            with self.assertRaises(ValueError):
                run(dict(self.data, **bad))

    def test_unstable_constitutive_response_never_passes(self):
        with self.assertRaises(ValueError):
            contact.analyse(self.sleeve, np.array([[np.nan, 0, 0]]), ["A"], self.p, [], 10)
        with self.assertRaises(ValueError):
            contact.analyse(self.sleeve, np.zeros((2, 3)), ["A", "A"], self.p, [], 10)
