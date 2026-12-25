"""Independent checks of the pedestal cut, units mm, kN, kN m."""

from copy import deepcopy
import unittest

import numpy as np

from test_metal_layout import m  # noqa: F401
from analytical_addon import metal_joint_transfer as jt


class JointTests(unittest.TestCase):
    def setUp(self):
        self.r = dict(
            layout=dict(
                supports={"A": dict(size=[1100, 900], anchors=[[0, 0]])},
                depth=1200,
                diameter=24,
                cap=[0, 0, 4000, 3000, 1400],
            ),
            assumptions=dict(coverMM=50, fcMPa=28, fyMPa=420),
        )
        self.origin = np.array([130, -110, 0])
        self.bars = [
            dict(id=str(i), db=20, points=[[130 + x, -110 + y, z] for z in [-950, 950]], conflict=False)
            for i, (x, y) in enumerate([(-350, 250), (-350, -250), (350, 250), (350, -250)])
        ]
        self.xy = np.array([b["points"][0][:2] for b in self.bars])
        self.w = np.array([[50, 30, -100, 15, -10, 22], [-50, -30, 100, -15, 10, -22]])

    def screen(self, bars, w):
        return jt.screen(self.r, "A", self.origin, bars, w, ["+", "-"])

    def test_joint_equilibrium_and_reversal(self):
        out = self.screen(self.bars, self.w)
        f = np.array(out["forces"])
        arms = (np.column_stack([self.xy, np.zeros(4)]) - self.origin) / 1000
        np.testing.assert_allclose(
            np.r_[f.sum(0), np.cross(arms, f).sum(0)], -self.w[out["state"]], atol=1e-8
        )
        self.assertGreater(out["byCase"][1], out["byCase"][0])
        self.assertLess(out["netMM2"], 1100 * 900)
        self.assertGreater(out["compressionDC"], 0)

    def test_pure_shear_without_clamping_credit(self):
        w = np.zeros_like(self.w)
        w[:, 0] = 90
        w[1, 2] = -600
        expected = 90 / 0.6 / (4 * 0.75 * 420 * np.pi * 10**2 / 1000)
        np.testing.assert_allclose(self.screen(self.bars, w)["byCase"], expected)
        self.assertGreater(self.screen(self.bars, w * 10)["dc"], 1)

    def test_mechanism_and_duplicate_ids(self):
        line = deepcopy(self.bars)
        for i, b in enumerate(line):
            for p in b["points"]:
                p[:2] = [100 * i, 0]
        for bars in (line, [], self.bars + [self.bars[0]]):
            with self.assertRaises(ValueError):
                self.screen(bars, self.w)

    def test_continuity_cover_and_short_embedment(self):
        def verify():
            return jt.geometry(self.r, "A", self.origin, self.bars, self.xy)

        self.assertTrue(all(v["developmentDC"] < 1 for v in verify()))
        self.bars[0]["points"][0][2] = -80
        self.assertGreater(verify()[0]["developmentDC"], 1)
        self.bars[0]["points"][0][0] += 2
        with self.assertRaises(ValueError):
            verify()
        self.bars[0]["points"][0][0] -= 2
        self.r["layout"]["supports"]["A"]["size"][0] = 720
        with self.assertRaises(ValueError):
            verify()

    def test_request_only_allows_a_strategy_per_support(self):
        g = self.r["layout"]
        for mode in jt.GOALS:
            jt.validate(dict(g, joint={"A": mode}))
        for bad in (
            None,
            {},
            {"B": "SHEAR"},
            {"A": dict(approved=True)},
            {"A": "PASS"},
            {"A": "SHEAR", "B": "TORSION"},
        ):
            with self.assertRaises(ValueError):
                jt.validate(dict(g, joint=bad))
