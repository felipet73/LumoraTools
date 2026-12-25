"""Projected cuts, mm and kN. No geometry supplied by AI."""

from copy import deepcopy
import unittest

import numpy as np
from test_metal_layout import m  # noqa: F401
from analytical_addon import metal_surface_transfer as model


class SurfaceTests(unittest.TestCase):
    def test_reversible_wedge_at_pocket_side_and_under_tip(self):
        key = [350, -200, 250, 150, 450]
        np.testing.assert_allclose(
            model.intercept(key, 0, np.array([[100, 940], [-200, 400]]), 1300), [[0, 700], [-100, 800]]
        )
        np.testing.assert_allclose(model.intercept(key, 1, np.array([[650, 900]]), 1300), [[-500, 100]])
        self.assertEqual(model.development(16, 28, 420), 242)
        self.assertGreaterEqual(model.development(12, 65, 280), 150)

    def test_eccentric_force_no_negative_share_or_artificial_moment(self):
        arms = np.array([[-400, -325], [-200, 150], [290, -120], [160, 220], [160, 350]])
        weights = model.distribute(arms)
        improved = model.balance(arms, weights)
        self.assertTrue((improved >= 0).all())
        self.assertLessEqual(improved.max(), weights.max())
        self.assertAlmostEqual(improved.sum(), 1)
        np.testing.assert_allclose(improved @ arms, [0, 0], atol=1e-6)
        self.assertIsNone(model.distribute(arms + [700, 100]))

    def test_shared_bars_reserve_simultaneous_absolute_actions(self):
        lanes = [dict(uv=[x, y], db=16, valid=[True, True]) for x in (-150, 150) for y in (900, 1100)]
        forces = np.array([[100, 0], [0, 100], [90, -90], [0, 0]])
        axes = np.array([[0, 1000], [0, 1000]])
        _, rods, w, dc, lost = model.arrange(lanes, axes, forces, 420)
        self.assertFalse(lost)
        self.assertEqual(len(rods), 4)
        np.testing.assert_allclose(w, 0.25)
        capacity = 0.75 * 420 * np.pi * 16**2 / 4000
        np.testing.assert_allclose(dc.sum(1) * capacity, [100, 100, 180, 0])
        for v in lanes:
            v["valid"][1] = False
        self.assertEqual(model.arrange(lanes, axes, forces, 420)[-1], [2])

    def test_cannot_borrow_development_between_group_and_individual_cones(self):
        support = dict(layout=dict(breakout=dict(penetration=480)), assumptions=dict(fyMPa=420))
        heads = np.array([[0.0, 0.0, -480.0], [160.0, 0.0, -480.0]])
        loads = np.zeros((2, 2, 3))
        loads[0, :, 2] = [235, 100]
        loads[1, :, 2] = [0, 200]
        bars = []
        for i, c in enumerate([0, 160], 1):
            for j, dy in enumerate([-70, 70]):
                pts = [[c - 110, dy, -800], [c - 110, dy, 520], [c + 110, dy, 520], [c + 110, dy, -800]]
                bars.append(
                    dict(
                        anchor=i,
                        id=f"{i}-{j}",
                        points=pts,
                        owner="A",
                        kind="PIN",
                        db=12,
                        conflict=False,
                        developmentMM=350,
                    )
                )

        def check(rows):
            return model.anchors(support, rows, "A", [0, 1], heads, loads, ["a", "b"])

        result, dc = check(bars)
        self.assertGreater(dc[0], 1)
        self.assertTrue(any(leg["groupMM"] < leg["cutMM"] for leg in result[0]["legs"]))
        short = deepcopy(bars)
        short[0]["points"][-1][-1] = -760
        with self.assertRaises(ValueError):
            check(short)
        with self.assertRaises(ValueError):
            check(bars[1:])

    def test_no_credit_for_out_of_scope_heads(self):
        info, bars, marks, dc = model.transverse(
            None,
            dict(keys=[[0, 0, 100, 120, 250]]),
            np.zeros(2),
            0,
            dict(fcMPa=28, fyMPa=500),
            900,
            np.ones((1, 1)),
            "X_FIRST",
            "C",
            "A",
            ["trial"],
        )
        self.assertIsNone(info["dc"])
        self.assertEqual(info["unbalanced"], [1])
        self.assertFalse(bars or marks)

    def test_allowlist_and_non_balancing_pile_load(self):
        layout = dict(joint={}, supports={"A": {}, "B": {}})
        model.validate(dict(layout, surface={"A": "Y_FIRST", "B": "COMPACT"}))
        for bad in (
            None,
            True,
            {},
            {"A": "X_FIRST", "B": "PASS"},
            {"A": "Y_FIRST"},
            {"A": 12, "B": "COMPACT"},
        ):
            with self.assertRaises(ValueError):
                model.validate(dict(layout, surface=bad))
        with self.assertRaisesRegex(ValueError, "equilibrio"):
            model.design(
                {}, [], [{"xyz": [0, 0, 0]}], [], [0], np.ones((1, 1, 3)), ["a"], None, None, None, None
            )
