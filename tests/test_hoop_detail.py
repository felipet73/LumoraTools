"""Local geometry and equilibrium checks independent of the demo frame."""

import unittest
import numpy as np
from test_metal_layout import BRACED
from analytical_addon import metal_cap_faces as faces, metal_hoop_detail as detail


class ClosureTests(unittest.TestCase):
    def test_hook_needs_both_extensions_and_a_tangent(self):
        db = 16
        r = detail.bend(db)
        xy = detail.cross(np.array([0.0, 0.0]), np.array([1000.0, 0.0]), db, -1, r)
        p = np.column_stack((xy, np.zeros(len(xy))))
        b = dict(db=db, radius=r, pad=0)
        detail.measure(b, p, r, True, "TIE")
        self.assertEqual(b["hooks"]["ratio"], 1)
        self.assertTrue(b["hooks"]["tangent"])
        p[0] = p[1] + [5, 2, 0]
        detail.measure(b, p, r, True, "TIE")
        self.assertGreater(b["hooks"]["ratio"], 1)
        self.assertFalse(b["hooks"]["tangent"])

    def test_cap_section_uses_smaller_reported_area_and_worst_direction(self):
        q = {"areaMM2": 1000}
        faces.effective(
            q, [], np.array([[0.0, 0.0, 100000.0], [90000.0, 0.0, 0.0]]), ["A", "B"], 28, 100, 20
        )
        self.assertEqual(q["computed"]["case"], "B")
        self.assertEqual(q["stress"]["case"], "A")
        self.assertEqual(q["stress"]["stressMPa"], 100)
        self.assertGreater(q["stress"]["ratio"], 1)
        for n in ([0, 0, 1], [1, 0, 0], [0, 0.6, 0.8]):
            shape = dict(radiusMM=140, heightMM=120, boreMM=30)
            pts, polys = faces.surface(shape, n)
            np.testing.assert_allclose(np.array(pts) @ n, 0, atol=1e-7)
            area = sum(np.linalg.norm(np.cross(pts[b] - pts[a], pts[c] - pts[a])) / 2 for a, b, c in polys)
            self.assertAlmostEqual(area / faces.section(140, 60, 30, n[2]), 1, delta=0.002)

    def test_force_balance_never_cancels_across_cases(self):
        a = faces.balance(
            [(0, 1)],
            np.array([[1.0], [1.0]]),
            np.array([[1.0, 0, 0]]),
            np.array([[[-1000, 0, 0], [1000, 0, 0]], [[-900, 0, 0], [800, 0, 0]]]),
            ["A", "B"],
        )
        self.assertEqual(a[0]["case"], "B")
        self.assertAlmostEqual(a[0]["residualKN"], 0.1)
        self.assertAlmostEqual(a[1]["residualKN"], 0.2)
