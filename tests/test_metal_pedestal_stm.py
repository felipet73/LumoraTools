"""Independent force, moment and anchorage checks of the local 3D truss."""

from copy import deepcopy
from math import sqrt
import json
import unittest
import numpy as np

from test_metal_anchor_transfer import ACTIONS, OPTIONS, trial
from analytical_addon import metal_pedestal_stm as stm


class Equilibrium(unittest.TestCase):
    def test_axial_compression_and_uplift(self):
        q = stm.equilibrium([[0, 0, 4000, 0, 0, 0], [0, 0, -4000, 0, 0, 0]], 500, 600, 1000, 450)
        np.testing.assert_allclose(q["normal"], [[1000] * 4, [-1000] * 4])
        np.testing.assert_allclose(q["outgoing"], 0)
        np.testing.assert_allclose(q["diagonal"], 0)

    def test_shear_45_degrees_and_torsion(self):
        q = stm.equilibrium([[2000, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 2400000]], 300, 600, 1200, 450)
        np.testing.assert_allclose(q["diagonal"][0], [1000 * sqrt(2), 0, 1000 * sqrt(2), 0])
        np.testing.assert_allclose(q["horizontal"][1], 500)
        np.testing.assert_allclose(q["outgoing"][1], 1000)
        self.assertAlmostEqual(max(abs(q["normal"][0])), 2000 * 300 / (4 * 450))

    def test_all_nodes_and_six_components_at_the_base(self):
        # Rebuild the free body from the exported coordinates, loads and bars.
        F = np.array([v for _, v in ACTIONS] + [[3e5, -6e5, 1e6, -2e8, 1e8, 9e8]])
        F = np.vstack((F, -F))
        eq = stm.equilibrium(F, 910, 725, 1050, 606)
        for i, row in enumerate(F):
            graph = stm._diagram(eq, i, 600)
            xyz = np.asarray(graph["nodes"])
            residual = np.array(graph["loads"])
            ids = [4, 5, 6, 7, 12, 13, 14, 15]
            f = residual[ids]
            moment = np.cross(xyz[ids] - [0, 0, 310], f).sum(axis=0)
            np.testing.assert_allclose(np.r_[f.sum(axis=0), moment], row, atol=1.0e-5)
            for bar in graph["bars"]:
                a, b = bar["a"], bar["b"]
                v = xyz[b] - xyz[a]
                force = v * bar["force"] / np.linalg.norm(v)
                residual[a] += force
                residual[b] -= force
            np.testing.assert_allclose(residual, 0, atol=1.0e-6)

    def test_reject_invalid_loads(self):
        for f in ([], [[0] * 5], [[0, 0, 0, 0, float("nan"), 0]]):
            with self.assertRaises(ValueError):
                stm.equilibrium(f, 500, 600, 1000, 450)


class RegionDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.opts = dict(OPTIONS, optimizeClosures=True, positionCoupler=True, sharedMode="AUTO")
        cls.base = trial(**cls.opts)

    def test_sizing_and_mounting_depth(self):
        b = deepcopy(self.base)
        stm.reinforce(b, ACTIONS, self.opts, "MARGIN")
        s = b["transfer"]["pedestalSTM"]
        self.assertTrue(s["passing"], s["issues"])
        self.assertTrue(25 <= s["angle"] <= 65)
        self.assertGreater(s["kg"], 0)
        self.assertAlmostEqual(b["kg"] - self.base["kg"], s["kg"])
        self.assertGreaterEqual(s["required"], s["socket"] + s["band"] / 2 + s["ld"] + 180)
        self.assertGreaterEqual(b["foundation"]["hairpins"]["embed"], s["pin"])
        self.assertGreaterEqual(b["cage"]["ld"], self.base["cage"]["ld"])
        self.assertEqual(s["cases"], len(ACTIONS))
        self.assertEqual(s["issues"], [])
        self.assertLess(s["residual"], 1.0e-4)
        self.assertEqual(self.base["checks"], b["checks"])
        json.dumps(s, allow_nan=False)
        b["transfer"]["audit"].update(available=s["required"] - 1, target="Zapata")
        b["foundation"]["pad"] = dict(critical="X", peak=0.5, case="S")
        stm.finish(b, None)
        self.assertIn("Espesor insuficiente para los tirantes.", s["issues"])
        self.assertGreater(s["peak"], 1)

    def test_missing_or_insufficient_foundation_is_never_a_pass(self):
        b = deepcopy(self.base)
        s = stm.design(b, ACTIONS, self.opts, "DEPTH", 600)
        self.assertFalse(s["passing"])
        self.assertTrue(s["issues"])
        stm.reinforce(b, ACTIONS, dict(self.opts, footMaxH=600), "MASS")
        self.assertEqual(self.base["kg"], b["kg"])
        self.assertEqual(self.base["foundation"]["hairpins"], b["foundation"]["hairpins"])
        stm.finish(b, {"selected": None})
        self.assertTrue(any("Sin cimentación" in x for x in b["transfer"]["pedestalSTM"]["issues"]))
        with self.assertRaises(ValueError):
            stm.design(b, ACTIONS, self.opts, "BYPASS", 2000)

    def test_do_not_reuse_existing_hairpin_capacity(self):
        b = deepcopy(self.base)
        for pin in b["foundation"]["hairpins"]["pins"]:
            pin["tension"] = b["foundation"]["hairpins"]["capacity"]
        stm.reinforce(b, ACTIONS, self.opts, "MASS")
        s = b["transfer"]["pedestalSTM"]
        self.assertEqual(s["passing"], 0)
        self.assertTrue(any("reserva axial" in x for x in s["issues"]))
        self.assertEqual(self.base["kg"], b["kg"])
