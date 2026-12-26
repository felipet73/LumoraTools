"""Checks for the alternative tie-down design. No assumed geotechnical approval."""

import unittest
import numpy as np
from test_metal_layout import m  # noqa: F401
from analytical_addon import metal_pile_tension as tie, metal_base as plate


class TieTests(unittest.TestCase):
    def test_strict_strategy_and_no_capacity_from_ai(self):
        g = dict(supports={"s": {}}, capFrame={"s": "EVEN"}, pileTie={"s": "RESERVE"})
        tie.validate(g)
        for bad in (None, {}, {"s": {}}, {"s": "ACCEPT"}, {"s": "EVEN", "fy": 900}):
            with self.assertRaises(ValueError):
                tie.validate(dict(g, pileTie=bad))
        del g["capFrame"]
        with self.assertRaises(ValueError):
            tie.validate(g)

    def test_axis_mismatch_never_uses_nearest_pile(self):
        r = dict(
            layout=dict(supports={"s": {}}, cap=[0, 0, 6000, 6000, 1500]),
            pileD=1050,
            ref={"s": {"xy": [1, 0]}},
        )
        with self.assertRaisesRegex(ValueError, "coaxial"):
            tie.prepare(r, [], np.array([[0.0, 0.0, -1500]]), [0], {})

    def test_cage_and_sleeve_reservations(self):
        points = np.array([[0, 0], [40, 0], [80, 0]], float)
        crossing = dict(db=20, pad=1, points=[[0, -100, -1200], [0, 100, -1200]])
        np.testing.assert_allclose(tie.channels([crossing], np.zeros(2), points, 1500), [-11, 29, 69])
        post = dict(db=25, points=[[0, 0, -1000], [0, 0, 1000]])
        self.assertLess(tie.channels([post], np.zeros(2), points, 1500)[2], 10)
        with self.assertRaisesRegex(ValueError, "insuficiente"):
            tie.route(
                [], np.zeros(2), dict(plate=[400, 400], anchors=plate.SIGNS * 170), 1500, 525, [100, 100]
            )

    def test_different_axial_stiffnesses_and_reversal(self):
        bolts = plate.SIGNS * 350
        k = np.array([25, 35, 35, 25], float)
        F = np.array([[-1e6, 0, 0], [1e6, 0, 0], [0, -25e6, 10e6]])
        _, T, xy, N = plate.contact(1250, 1250, bolts, F, k, return_cells=True)
        np.testing.assert_allclose(T[0] / k, T[0, 0] / k[0])
        np.testing.assert_allclose(T[1], 0)
        recovered = np.column_stack(
            (N.sum(1) - T.sum(1), N @ xy[:, 1] - T @ bolts[:, 1], T @ bolts[:, 0] - N @ xy[:, 0])
        )
        np.testing.assert_allclose(recovered, F, atol=1e-5)

    def test_box_net_volume_diaphragms_and_reversal(self):
        parts = []

        def part(kind, x, z, L, W, H, n, y=0):
            center = np.array([x, y, z])
            half = np.array([L, W, H]) / 2
            parts.append((center - half, center + half))

        T = np.array([600, -600])
        B = np.array([400, -400])
        dc, weld = tie.box_post(part, 0, "s", 720, 660, 26, 1332, -1950, 215, 1500, 360, T, B, 345, 450)
        self.assertEqual(len(parts), 8)
        for i, (lo, hi) in enumerate(parts):
            for a, b in parts[:i]:
                self.assertLessEqual(np.min(np.minimum(hi, b) - np.maximum(lo, a)), 0)
        inner = 668 * 608
        self.assertAlmostEqual(
            sum(np.prod(hi - lo) for lo, hi in parts), (720 * 660 - inner) * 3497 + 4 * 70 * inner
        )
        for q in (dc, weld):
            self.assertAlmostEqual(q[0], q[1])

    def test_crown_and_post_conflict(self):
        r = dict(layout=dict(cap=[0, 0, 6000, 5000, 1500]))
        with self.assertRaisesRegex(ValueError, "Corona"):
            tie.clearance(
                r,
                [dict(xyz=[850, 0, -1600], size=[200, 200, 400])],
                {"s": dict(center=np.zeros(2), outer=880)},
            )
