"""Independent equilibrium, material takeoff and rejection checks for the 3D fans."""

import json
import unittest
from math import pi
from itertools import product
import numpy as np

from test_metal_anchor_transfer import ACTIONS, COL, LIMITS, OPTIONS, trial
from analytical_addon import metal_anchor_transfer as tr, metal_anchor_stm as stm
from analytical_addon import metal_foundation as fd


class AnchorFans(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The end cases of biaxial contact and cone breakout differ.
        # Reproduce all 64 sign combinations rather than just max uplift.
        signed = [(-q, q) for q in LIMITS]
        signed[2] = (-LIMITS[2], 3057988)
        cases = [(str(i), list(v)) for i, v in enumerate(product(*signed))]
        cls.base = trial(cases, optimizeSTM=True)
        cls.a = cls.base["transfer"]
        cls.st = cls.a["stm"]

    def test_both_signs_and_torque_balance_half_faces(self):
        F = np.array([f for _, f in ACTIONS] + [[0, 0, 0, 0, 0, 1e8], [0, 0, 0, 0, 0, -1e8], [0] * 6])
        xy, n, p = stm.face_loads(F, 800)
        self.assertTrue((p >= 0).all())
        vectors = p[:, :, :, None] * n[None, :, None, :]
        np.testing.assert_allclose(vectors.sum((1, 2)), F[:, :2], atol=1e-7)
        moment = xy[:, :, 0] * vectors[:, :, :, 1] - xy[:, :, 1] * vectors[:, :, :, 0]
        np.testing.assert_allclose(moment.sum((1, 2)), F[:, 5], atol=1e-5)
        np.testing.assert_allclose(p.sum((1, 2)), tr.lug(F, OPTIONS, 800)[1])

    def test_nodes_including_external_forces_for_every_anchor(self):
        b = self.base
        hp = b["foundation"]["hairpins"]
        ring = self.st["collar"]
        for k, center in enumerate(b["centers"]):
            fan = stm.fan(hp, np.array(center), k, ring, b["hef"], 123456, "xy")
            pts = np.array(fan["nodes"])
            self.assertEqual(pts.shape, (9, 3))
            residual = np.zeros((9, 3))
            residual[0, 2] = 123456
            residual[5:, 2] = -123456 / 4
            for bar in fan["bars"]:
                i, j = bar["a"], bar["b"]
                self.assertEqual(bar["force"] < 0, i == 0)
                diff = pts[j] - pts[i]
                vector = bar["force"] * diff / np.linalg.norm(diff)
                residual[i] += vector
                residual[j] -= vector
            np.testing.assert_allclose(residual, 0, atol=1e-7)
        self.assertLess(self.st["residual"], 1e-6)
        self.assertGreaterEqual(self.st["angle"], 25)
        for f in (-1, float("nan")):
            with self.assertRaises(ValueError):
                stm.fan(hp, np.array(center), k, ring, b["hef"], f, "bad")

    def test_box_plate_and_collars_are_charged_once(self):
        b = self.base
        box = self.st["box"]
        side = b["key"]["side"]
        w = box["wall"]
        # Total rectangular prism less the eight open cells above the lid.
        void = (side - 5 * w) * (side - 3 * w) * (box["length"] - w)
        self.assertAlmostEqual(box["kg"], (side**2 * box["length"] - void) * 7.85e-6)
        rods = (
            pi
            / 4
            * b["count"]
            * (
                b["diameter"] ** 2 * (b["hef"] + b["thickness"] + b["grout"] + 1.5 * b["diameter"])
                + self.a["head"] ** 2 * b["diameter"]
            )
        )
        kg = (
            (rods + b["width"] * b["height"] * b["thickness"]) * 7.85e-6
            + box["kg"]
            + self.a["links"]["kg"]
            + self.st["collar"]["kg"]
            + b["cage"]["kg"]
            + b["foundation"]["hairpins"]["kg"]
        )
        self.assertAlmostEqual(b["kg"], kg)
        self.assertLess(box["kg"], side**2 * box["length"] * 7.85e-6)

    def test_savings_do_not_erase_breakout_or_local_review(self):
        ref = self.st["reference"]
        for field in ("thickness", "plateKg", "kg"):
            self.assertLess(self.st[field], ref[field])
        for field in ("ratio", "unreinforced"):
            self.assertLessEqual(self.a[field], ref[field])
        self.assertLessEqual(self.a["peak"], 1)
        self.assertGreater(self.base["checks"]["Hormigón · T + V"], 1)
        self.assertIn("validar", self.base["foundation"]["error"])
        self.assertEqual(set(self.st["checks"]), set(self.st["governs"]))
        self.assertAlmostEqual(self.st["fan"]["tension"], self.base["tension"])
        self.assertGreater(self.a["passing"], 0)
        self.assertLessEqual(max(self.st["checks"].values()), 1)
        json.dumps(self.base, allow_nan=False)

    def test_invalid_switch_small_box_and_fallback(self):
        with self.assertRaises(ValueError):
            fd.validate(dict(OPTIONS, optimizeSTM=1))
        F = np.array([v for _, v in ACTIONS])
        key = tr.lug(F, OPTIONS, 400)[0][0]
        self.assertIsNone(stm.box_section(F, key, COL, 28, tr.STEEL, 320))
        # In the shorter three-case envelope the solid group's raw
        # breakout peak is lower. Do not replace it solely to save mass.
        fallback = trial(optimizeSTM=True)
        self.assertNotIn("stm", fallback["transfer"])
        self.assertIn("maciza", fallback["transfer"]["stmNote"])
        self.assertEqual(fallback["kg"], self.st["reference"]["kg"])
        self.assertNotIn("transfer", trial(optimizeSTM=True, failed=True))

    def test_collar_must_clear_key_and_vertical_reinforcement(self):
        hp = self.base["foundation"]["hairpins"]
        collar = stm.collars(
            self.base["cage"],
            hp,
            np.array(self.base["centers"]),
            dict(self.a["links"], spans=[1900]),
            self.base["hef"],
            16,
        )
        self.assertIsNone(collar)
        ring = self.st["collar"]
        self.assertGreater(len(set(ring["rises"])), 1)
        self.assertAlmostEqual(ring["capacity"], 0.75 * 420 * pi * ring["diameter"] ** 2 / 4)
