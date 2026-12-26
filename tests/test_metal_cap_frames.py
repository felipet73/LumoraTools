"""Independent equilibrium, load reversal and interference checks."""

import unittest
import numpy as np
from test_metal_layout import m  # noqa: F401
from analytical_addon import metal_cap_frames as frame, metal_reinforced_path as path


class FrameTests(unittest.TestCase):
    def setUp(self):
        self.s = dict(offset=[0, 0], plate=[1374, 1404], size=[2000, 2000], anchors=[[320, 330]], keys=[])
        self.g = dict(
            cap=[0, 0, 6000, 5500, 1500],
            depth=1200,
            thickness=215,
            diameter=63.5,
            embed=805,
            piles=[[0, 0]],
            supports={"a": self.s},
            embedded={"a": "DUAL"},
            capFrame={"a": "EVEN"},
        )
        self.r = dict(
            layout=self.g,
            grout=25,
            pileD=1050,
            ref={"a": {"xy": [0, 0]}},
            assumptions=dict(fcMPa=28, grade="A572-50"),
        )
        self.z = 1332.5
        self.loads = np.array(
            [[400, -920, 0, 0, 0, 250], [-400, 920, 0, 0, 0, -250], [0, 0, 0, 0, 0, 870], [0] * 6], float
        )

    def pieces(self):
        return frame.geometry(
            self.r, {"a": (np.array([0, 0, self.z]), self.loads)}, np.ones(4), 617, 360, 315
        )

    def test_signed_unilateral_reactions(self):
        R = np.array([-850, 0, 445])
        top = bottom = 0
        for end, U, L, T, B in frame.couple(R, self.z, 1500, 360, -1700):
            self.assertTrue((end * U <= 0).all() and (end * L <= 0).all())
            np.testing.assert_allclose(U * L, 0)
            np.testing.assert_allclose(U + L, T + B)
            np.testing.assert_allclose(-360 * U - 1140 * L, self.z * T - 1700 * B)
            top = top + T
            bottom = bottom + B
        np.testing.assert_allclose(top, R)
        np.testing.assert_allclose(bottom, 0, atol=1e-9)
        with self.assertRaises(ValueError):
            list(frame.couple(R, 1000, 600, 300, -800))

    def test_torsion_reversal_and_weight(self):
        for mode in frame.SHARES:
            self.g["capFrame"]["a"] = mode
            parts, forces, rails, dead = self.pieces()
            applied = path.at(
                np.array([v[0] for v in forces]),
                np.stack([v[1] for v in forces], axis=1),
                np.array([0, 0, self.z]),
            )
            np.testing.assert_allclose(applied, self.loads, atol=1e-9)
            self.assertEqual(len(rails), 4)
            self.assertAlmostEqual(dead["a"][0], -sum(np.prod(v["size"]) for v in parts) * 7.85e-6 * 0.00981)
            np.testing.assert_allclose(dead["a"][1:], 0, atol=1e-9)
            self.assertEqual(len(set(v["id"] for v in parts)), len(parts))

    def test_interference_against_pile_bar_and_another_frame(self):
        pieces = self.pieces()[0]
        self.assertEqual(frame.audit(self.r, [], pieces), ([], 27))
        self.g["piles"][0][0] = 1
        hits, gap = frame.audit(self.r, [], pieces)
        self.assertTrue(hits)
        self.assertEqual(gap, 26)
        obs = dict(id="obstacle", db=32, points=[[-5000, 617, -1700], [5000, 617, -1700]])
        hits, _ = frame.audit(self.r, [obs], pieces + [dict(pieces[0], id="overlap")])
        self.assertTrue(any("obstacle" in row for row in hits))
        self.assertTrue(any("overlap" in row for row in hits))

    def test_no_capacity_or_approval_from_assistant(self):
        frame.validate(self.g)
        for value in ({}, None, {"a": []}, {"a": "APPROVE"}, {"a": "EVEN", "fy": 900}):
            with self.assertRaises(ValueError):
                frame.validate(dict(self.g, capFrame=value))
        self.s["plate"] = [1000, 1200]
        with self.assertRaises(ValueError):
            self.pieces()

    def test_long_compression_link_buckles_before_equal_tension(self):
        ratio, weld = frame.axial(np.array([400, -400]), 9000, 130, 215, 345, 450, np.ones(2))
        self.assertGreater(ratio[1], ratio[0])
        self.assertAlmostEqual(weld[0], weld[1])
