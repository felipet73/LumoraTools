"""Mechanical checks for the variable annular strip screen. Synthetic data."""

import unittest
import numpy as np
from test_metal_layout import m  # noqa: F401
from analytical_addon import (
    metal_jacket_cycles as cycles,
    metal_jacket_ribs as ribs,
    metal_jacket_contact as contact,
    metal_pile_tension as lift,
)


class RibTests(unittest.TestCase):
    def setUp(self):
        self.p = contact.sensitivity(28)
        self.t = np.array([12, 16, 20, 22, 24, 24])
        self.pitch = np.array([76, 82, 110, 128, 160])
        self.plan = dict(depthMM=np.cumsum([200, *self.pitch]).tolist(), thicknessMM=self.t.tolist())

    def test_series_compatibility_and_reversal(self):
        k = self.p["stiffnessMPaMM"]
        c = contact.flexibility(45, self.t)[:, None]
        u = np.full((6, 1), 0.01)
        old = (0.0, 0.0, 0.0)
        v, p, dp, _, _ = contact.interface(u, old, self.p, c)
        np.testing.assert_allclose(dp, 1 / (1 / k + c))
        np.testing.assert_allclose(v + c * p, u)
        self.assertLess(p[0, 0], p[-1, 0])
        for value in (0.20, 0.05, -0.16, 0.08, 0.22):
            v, p, dp, state, _ = contact.interface(u * 100 * value, old, self.p, c)
            np.testing.assert_allclose(v + c * p, value, atol=2e-12)

            def trial(inc):
                return contact.interface(u * 100 * (value + inc), old, self.p, c)[1]

            np.testing.assert_allclose(dp, (trial(1e-6) - trial(-1e-6)) * 5e5, rtol=1e-6)
            old = state

    def test_exact_elastic_load_shares_and_moment(self):
        R = 480
        model = contact.Sleeve(R, 6, 24, dict(cycles.DETAIL, schedule=self.plan))
        k = self.p["stiffnessMPaMM"]
        a, b = ribs.distribution(R, self.t, self.pitch, k)
        self.assertAlmostEqual(a.sum() * np.pi * (R**2 - (R - 45) ** 2), 1)
        self.assertAlmostEqual(b.sum() * np.pi * (R**4 - (R - 45) ** 4) / (4 * R), 1)
        target = np.array([[2e5, -2e4, 4e4]])
        (q, _), _, p, _, _ = model.solve(target, self.p)
        np.testing.assert_allclose(
            (p[0] * model.area) @ model.B,
            np.column_stack(
                (
                    a * 2e5 * np.pi * (R**2 - (R - 45) ** 2),
                    np.outer(b, [-2e4, 4e4]) * np.pi * (R**4 - (R - 45) ** 4) / (4 * R),
                )
            ),
        )
        self.assertFalse(np.allclose(ribs.distribution(R, self.t, [160] * 5, k)[0], a, atol=1e-12))
        self.assertAlmostEqual(q[0, 0], 2e5 * a[0] / ribs.stiffness(self.t, k)[0])

    def test_optimisation_and_physical_steel(self):
        T = np.array([[1.6e6, 1.1e6], [0.1e6, 4e5]])
        w = np.array([[610, 0], [-610, 0]])
        trial = lambda goal: ribs.choose(goal, 525, 6, 28, 345, 450, T, w)
        self.assertEqual(trial("UNIFORM"), (ribs.uniform(6), 1))
        plan, count = trial("DAMAGE")
        self.assertEqual(trial("DAMAGE"), (plan, count))
        self.assertGreater(count, 1)
        self.assertNotEqual(plan, ribs.uniform(6))
        data = dict(
            pieces=[dict(kind="Nervio", height=24, kg=48.0, xyz=[0, 0, 0]) for _ in range(6)], routing={}
        )
        ribs.place(data, plan, 1600, "DAMAGE", count, 28)
        study = data["routing"]["ribStudy"]
        self.assertGreaterEqual(study["gapMM"], ribs.CLEAR)
        self.assertEqual(study["kg"], 2 * sum(plan["thicknessMM"]))
        for v, z, t in zip(data["pieces"], plan["depthMM"], plan["thicknessMM"]):
            self.assertEqual(v["xyz"][2], -1600 - z)
            self.assertEqual(v["height"], t)
        with self.assertRaises(ValueError):
            ribs.place(data, dict(plan, depthMM=[200, 230, 360, 440, 520, 600]), 1600, "DAMAGE", count, 28)

    def test_no_transfer_of_qualification_between_details(self):
        test = dict(
            cycles.DETAIL,
            protocol="X",
            requiredProtocol="X",
            report="A",
            testedCycles=4,
            requiredCycles=3,
            slipLimitMM=1,
            slipMM=0.25,
            positiveMPa=10,
            reverseMPa=5,
            rangeMPa=13,
            residualMPa=10,
            fcMPa=28,
            pileDMM=1050,
            ribs=6,
            demandSource="synthetic",
            detailReference="trial",
        )
        demand = dict(positiveMPa=6, reverseMPa=2, rangeMPa=7)

        def check(test):
            return cycles.check(demand, 1050, 28, 6, test, self.plan)

        self.assertEqual(check(test)["status"], "MISMATCH")
        self.assertEqual(check(dict(test, schedule=ribs.uniform(6)))["status"], "MISMATCH")
        test.update(schedule=self.plan)
        cycles.validate(dict(gapMM=5, tests=dict(A=test)), ["A"])
        self.assertEqual(check(test)["status"], "COVERED")
        self.assertFalse(check(test)["approved"])
        for s in [
            dict(self.plan, depthMM=[200] * 6),
            dict(self.plan, thicknessMM=[True] * 6),
            dict(self.plan, k=35),
        ]:
            with self.assertRaises(ValueError):
                cycles.validate(dict(gapMM=5, tests=dict(A=dict(test, schedule=s))), ["A"])

    def test_strategy_contract_and_damage_guard(self):
        g = dict(
            supports={"A": {}},
            pileTie={"A": "EVEN"},
            capFrame={},
            jacketFit={"A": "FIT"},
            contactMesh={"A": "STANDARD"},
            ribPlan={"A": "BALANCE"},
        )
        lift.validate(g)
        for plan in ({"A": "PASS"}, {"B": "BALANCE"}, {"A": 12}, [], {"A": "DAMAGE", "extra": 0}):
            with self.assertRaises(ValueError):
                lift.validate(dict(g, ribPlan=plan))
        before = dict(peakMPa=6.1, cracked=3, loss=0.07)
        self.assertFalse(ribs.improves(before, dict(peakMPa=5.9, cracked=4, loss=0.01)))
        self.assertTrue(ribs.improves(before, dict(peakMPa=5.9, cracked=3, loss=0.01)))

    def test_extreme_fibre_can_govern_between_samples(self):
        n = 9
        plan = dict(depthMM=[200, 273, 352, 436, 520, 604, 688, 772, 856], thicknessMM=[12, 14] + [24] * 7)
        s = dict(schedule=plan, changed=True, fy=345, fu=450)
        detail = dict(cycles.DETAIL, schedule=plan, pileDMM=1050, ribs=n)
        model = contact.Sleeve(525, n, 48, detail)
        xy = np.array([[195.0, 0.0]])
        # Scale this synthetic combined load so that only the outside edge
        # crosses 5.6 MPa, while every interior Gauss point stays elastic.
        scale = ribs.pressure(
            525,
            plan["thicknessMM"],
            np.diff(plan["depthMM"]),
            self.p["stiffnessMPaMM"],
            np.array([1.0]),
            np.array([195.0]),
        ).max()
        F = np.array([[5.61 / scale], [0.0]])
        target = model.target(F, xy)
        report, _ = contact.analyse(
            model, target, ["A", "B"], self.p, [dict(low="B", high="A", cycles=3)], 10.71
        )
        self.assertEqual(report["cracked"], 0)
        report.update(sensitivity=True, status="SENSITIVITY")
        row = dict(ribs=n, cyclic=dict(detail=detail, fromCase="B", toCase="A"))
        site = dict(contact=dict(parameters=self.p), pieces=[], xy=xy)
        ribs.review(s, report, row, site, F, xy, ["A", "B"], "DENSE", 28, 10.71)
        self.assertTrue(report["study"]["edgeWarning"])
        self.assertAlmostEqual(report["study"]["edgeMPa"], 5.61)

    def test_flexible_ribs_with_free_play_and_eccentric_load(self):
        model = contact.Sleeve(525, 6, 36, dict(cycles.DETAIL, schedule=self.plan))
        target = np.array([[2.7e6, 1e6, -1.7e5], [4.4e5, 1.4e5, 2e4], [-9e5, 2e5, 0]])
        for gap in (0.01, 0.05, 0.1):
            (q, _), slip, stress, _, err = model.solve(target, dict(self.p, gapMM=gap))
            self.assertLess(err, 0.03)
            np.testing.assert_allclose(((stress * model.area) @ model.B).sum(1), target, atol=0.05)
            np.testing.assert_allclose(
                q.reshape(3, 6, 3) @ model.B.T, slip + model.compliance * stress, atol=1e-11
            )
            self.assertTrue(np.all(stress[np.abs(slip) < gap] == 0))
