"""Closed-form checks for eccentric loads, end conditions and shear tabs."""

from math import hypot, tanh
import json
import unittest

import numpy as np
from test_metal_space import sample, O, BEAM, steel, space, pdf
from analytical_addon import metal_warp as warp, metal_web as web

PIN = dict(O, simpleWeb=True)


class OpenTorsion(unittest.TestCase):
    def test_constant_torque_and_bimoment(self):
        p = steel.properties(BEAM)
        L, T = 6000, 123456
        x = np.array([0, L / 2, L])
        free = warp.stiffness(p, L, "FREE")
        sv, tw, B = warp.fields(free, L, x, T, T)
        np.testing.assert_allclose(sv, T)
        np.testing.assert_allclose([tw, B], 0)
        fixed = warp.stiffness(p, L, "BOTH")
        sv, tw, B = warp.fields(fixed, L, x, T, T)
        beta = fixed["beta"]
        np.testing.assert_allclose(sv[[0, -1]], 0, atol=1e-8)
        np.testing.assert_allclose(tw + sv, T)
        np.testing.assert_allclose(B, T * tanh(beta * L / 2) / beta * np.array([-1, 0, 1]))
        self.assertGreater(fixed["k"], warp.stiffness(p, L, "I")["k"])
        self.assertGreater(warp.stiffness(p, L, "J")["k"], free["k"])

    def test_uniform_torque_equilibrium_and_compatibility(self):
        p = steel.properties(BEAM)
        L = 6000
        x = np.linspace(0, L, 10001)
        for mode in warp.MODES:
            w = warp.stiffness(p, L, mode)
            for g in (0, 150, -150):
                ti = 1e5 - g * warp.load_arm(w, L)
                sv, tw, B = warp.fields(w, L, x, ti, ti + g * L)
                np.testing.assert_allclose(sv + tw, ti + g * x, atol=1e-7)
                self.assertAlmostEqual(float((sv if mode in ("BOTH", "I") else B)[0]), 0, places=5)
                self.assertAlmostEqual(float((sv if mode in ("BOTH", "J") else B)[-1]), 0, places=5)
                np.testing.assert_allclose(np.diff(B) / np.diff(x), (tw[1:] + tw[:-1]) / 2, atol=0.06)
                theta = np.sum((sv[1:] + sv[:-1]) / 2 * np.diff(x)) / (steel.G * p["J"])
                self.assertAlmostEqual(theta, 1e5 / w["k"], places=8)

    def test_limit_cases_and_invalid_data(self):
        p = steel.properties(BEAM)
        for L in (0.1, 1000000):
            w = warp.stiffness(p, L, "BOTH")
            values = warp.fields(w, L, np.linspace(0, L, 10), 5000, -3000)
            self.assertTrue(np.isfinite(values).all())
            self.assertGreater(w["k"], 0)
        for changes in (dict(twistLimit=0), dict(arm=float("nan")), dict(columnWarp="bad")):
            with self.assertRaises(ValueError):
                space.solve(sample(), dict(PIN, **changes))

    def test_combined_design_symmetry_service_and_limits(self):
        for sign in (-1, 1):
            result = space.calculate(sample(), dict(PIN, arm=20 * sign))
            b = result["members"][6]
            w = b["warping"]
            self.assertAlmostEqual(w["torque"], (1.2 * O["dead"] + 1.6 * O["live"]) * 20 * 6000 / 2)
            self.assertGreater(w["twist"], 1)
            self.assertGreater(w["sigmaW"], 0)
            self.assertGreater(w["tauW"], 0)
            self.assertGreater(w["checks"]["Giro de servicio"], 1)
            self.assertGreater(b["peak"], 1)
            self.assertGreaterEqual(result["pending"], 2)
            self.assertEqual(result["members"][2]["torsion"], 0)
            self.assertEqual(w["case"], "Servicio D+L")

    def test_pure_torque_critical_shear(self):
        p = steel.capacities(BEAM, 6000, O)
        T = 1.25 * 0.9 * 0.6 * steel.GRADES[O["grade"]][0] * p["J"] / BEAM[-1]
        e = dict(
            L=6000,
            bar=dict(section=BEAM),
            warp=warp.stiffness(p, 6000, "FREE"),
            twist=0,
            ultimate=0,
            actions=[("T", x, 0, 0, 0, 0, 0, T) for x in (0, 1)],
        )
        w = warp.verify(e, p, O)
        self.assertAlmostEqual(w["checks"]["H3.3 · cortante"], 1.25)
        self.assertEqual(w["normal"], 0)
        self.assertGreater(w["peak"], 1)


class WebConnections(unittest.TestCase):
    def test_release_equilibrium_and_service_recovery(self):
        _, entries = space.solve(sample(), dict(PIN, beamWarp="BOTH"))
        e = entries[2]
        p = steel.properties(e["bar"]["section"])
        L = e["L"]
        weight = p["kgm"] * 0.00980665
        self.assertEqual(e["warp"]["mode"], "FREE")
        self.assertEqual(entries[6]["warp"]["mode"], "BOTH")
        for a in e["actions"]:
            if a[1] in (0, 1):
                np.testing.assert_allclose([a[3], a[4], a[7]], 0, atol=1e-6)
        q = 1.2 * (O["dead"] + weight) + 1.6 * O["live"]
        actions = [a for a in e["actions"] if a[0] == "2"]
        self.assertAlmostEqual(max(a[5] for a in actions), q * L / 2)
        self.assertAlmostEqual(max(a[3] for a in actions), q * L**2 / 8)
        exact = 5 * (O["dead"] + O["live"] + weight) * L**4 / (384 * steel.E * p["Ix"])
        self.assertAlmostEqual(e["service"], exact)
        self.assertGreater(e["drift"] + entries[0]["drift"], 0)

    def test_per_level_lateral_review_and_released_torque_guard(self):
        result = space.calculate(sample(), PIN)
        self.assertEqual(len(result["reviews"]), 1)
        self.assertIn("Eje Y", result["reviews"][0])
        self.assertGreater(result["pending"], 0)
        with self.assertRaises(ValueError):
            web.condense(np.eye(12), np.ones((12, 1)), (True, True))

    def test_auto_selection_per_member_and_projection(self):
        bars = sample()
        bars[2]["simpleWeb"] = True
        bars[0]["warp"] = "I"
        r = space.calculate(bars, O)
        actual = json.loads(json.dumps(r, allow_nan=False))
        s = pdf.summary(actual)
        self.assertEqual(s["torsion"][0]["mode"], "I")
        j = s["joints"][0]
        self.assertIn("error", s["joints"][1])
        self.assertEqual(j["kind"], "WEB")
        self.assertEqual(j["peak"], max(j["checks"].values()))
        self.assertLessEqual(j["peak"], 1)
        self.assertGreaterEqual(j["pitch"], 3 * j["diameter"])
        self.assertEqual(j["faces"][0], 6 + s["panels"][0]["doubler"])
        self.assertTrue(pdf.document(actual).startswith(b"%PDF"))

    def test_eccentric_bolt_force_and_excess(self):
        g = web.pattern(9, 12, 200, 20, 2, 8, 5)
        v = 40000
        a = [("A", 0, 0, 0, 0, v, 0, 0)]
        r = web.evaluate(g, a, 9, 12, O["grade"])
        self.assertAlmostEqual(r["bolt"], hypot(v / 2, v * 51 / 60))
        self.assertAlmostEqual(r["checks"]["J3 · deslizamiento A"], r["bolt"] / (0.3 * 1.13 * 142000))
        self.assertGreater(web.evaluate(g, [("B", 1, -1e6, 0, 0, -v, 0, 0)], 9, 12, O["grade"])["peak"], 1)

    def test_no_false_candidate_for_mixed_ends_collision_or_overload(self):
        bars = sample()
        bars[1]["web"] = 1
        j = space.calculate(bars, PIN)["joints"][0]
        self.assertIn("mixtos", j["error"])
        self.assertEqual(j["releases"], [True, False])
        bars = sample()
        bars[2]["section"] = BEAM
        self.assertIn("interferencia", space.calculate(bars, PIN)["joints"][0]["error"])
        bars = sample()[:3]
        j = space.calculate(bars, dict(PIN, live=180))["joints"][0]
        self.assertIn("Sin placa", j["error"])
