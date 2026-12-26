"""Equilibrium and geometry of distributed keys. Nodal input in kN."""

import unittest
import numpy as np
from test_metal_layout import m  # noqa: F401
from analytical_addon import metal_embedded_keys as model


class InsertTests(unittest.TestCase):
    def setUp(self):
        self.key = [-150, 80, 210, 330, 630]
        self.center = np.array([650.0, 180.0, 885.0])
        self.loads = np.array([[933.0, -1005.0, 0.0], [-933.0, 1005.0, 0.0], [0.0, 0.0, 0.0]])
        self.cases = ["a", "b", "c"]

    def trial(self, n=3):
        return model.insert(self.key, self.center, self.loads, "A572-50", 28.0, 25.0, n, self.cases)

    def test_reversal_eccentricity_and_soft_band_preserve_six_resultants(self):
        for n in (2, 3, 4):
            out = self.trial(n)
            xyz = np.array([v["xyz"] for v in out["pieces"] if v["kind"] == "KEY"])
            self.assertEqual(len(xyz), n)
            self.assertEqual(len(out["weights"]), n + 1)
            for w in out["weights"]:
                self.assertGreaterEqual(min(w), 0)
                f = self.loads[:, None] * np.asarray(w)[None, :, None]
                np.testing.assert_allclose(f.sum(1), self.loads, atol=1e-9)
                np.testing.assert_allclose(
                    np.cross(xyz, f).sum(1), np.cross(self.center, self.loads), atol=1e-8
                )
            self.assertEqual(out["byCase"][0], out["byCase"][1])
            self.assertEqual(out["byCase"][2], 0.0)
            self.assertLess(out["residual"], 1e-7)

    def test_no_holes_or_overlap_and_exact_mass(self):
        out = self.trial()
        lo = 570.0
        volume = 0
        for v in sorted(out["pieces"], key=lambda t: t["xyz"][2]):
            x, y, z = v["xyz"]
            w, b, h = v["size"]
            self.assertAlmostEqual(lo, z - h / 2)
            self.assertLessEqual(abs(x - self.center[0]) + w / 2, 105)
            self.assertLessEqual(abs(y - self.center[1]) + b / 2, 165)
            lo += h
            volume += w * b * h
        self.assertAlmostEqual(lo, 1225.0)
        self.assertAlmostEqual(volume * 7.85e-6, out["kg"])
        self.assertLess(out["kg"], out["originalKg"])

    def test_sensitivity_can_govern_and_no_friction_credit(self):
        out = self.trial(4)
        self.assertGreater(out["bearingDC"], out["nominalBearingDC"])
        self.assertEqual(out["trials"], 9)
        self.assertGreaterEqual(out["dc"], out["bearingDC"])
        self.assertAlmostEqual(
            out["nominalBearingDC"], 1000 * (933 / 330 + 1005 / 210) / (0.65 * 0.85 * 28 * out["bandMM"] * 4)
        )
        # A root CJP must still carry the full moment irrespective of band count.
        self.assertAlmostEqual(out["weldDC"], self.trial(2)["weldDC"])

    def test_no_credit_for_invalid_geometry_or_loads(self):
        with self.assertRaises(ValueError):
            model.fractions(np.array([1.0, 1.0]), [1, 1])
        with self.assertRaises(ValueError):
            model.fractions(np.array([-2.0, 1.0]), [1, 0])
        self.key[4] = 120
        with self.assertRaises(ValueError):
            self.trial(2)
        self.key[4] = 630
        self.loads[0, 2] = 3
        with self.assertRaises(ValueError):
            self.trial()
        self.loads[0, 2] = np.nan
        with self.assertRaises(ValueError):
            self.trial()

    def test_plan_per_support_rejects_untrusted_or_oversized_choices(self):
        g = dict(surface={}, supports={"A": {"keys": [self.key]}, "B": {"keys": [[0, 0, 70, 100, 198]]}})
        model.validate(dict(g, embedded={"A": "QUAD", "B": "DUAL"}))
        for bad in [
            None,
            [],
            {"A": "TRIPLE"},
            {"A": "DUAL", "B": "QUAD"},
            {"A": "PASS", "B": "DUAL"},
            {"A": "DUAL", "B": []},
            {"A": "TRIPLE", "B": "DUAL", "approved": True},
        ]:
            with self.assertRaises(ValueError):
                model.validate(dict(g, embedded=bad))
        self.assertEqual(model.available([[0, 0, 50, 90, 330]]), 0)

    def test_trace_matches_case_and_unbalanced_route_is_never_approved(self):
        g = dict(depth=1200, surface={}, supports={"A": {"keys": [self.key]}}, embedded={"A": "TRIPLE"})
        r = dict(
            layout=g,
            grout=25.0,
            ref={"A": {"xy": [800.0, 100.0]}},
            assumptions={"grade": "A572-50", "fcMPa": 28},
        )
        nodes = [dict(xyz=self.center, owner="A")]
        cross = dict(name="A", unbalanced=False, byCase=[2.0, 1.0, 0.25])

        def run():
            return model.design(
                r, nodes, [([], [0], [], [])], self.loads[:, None], self.cases, dict(rows=[cross])
            )

        study = run()
        checks = [dict(owner="A", state=2, resolved=False)]
        model.trace(study, checks)
        self.assertEqual(checks[0]["insertDC"], 0)
        self.assertEqual(checks[0]["embeddedPathDC"], 0.25)
        self.assertFalse(checks[0]["resolved"] or study["summary"]["approved"])
        self.assertEqual(study["summary"]["pending"], 1)
        cross["unbalanced"] = True
        self.assertIsNone(run()["rows"][0]["route"])
        nodes[0]["xyz"] = self.center + 1
        with self.assertRaises(ValueError):
            run()
