"""Return geometry, no assumed resistance and fail-closed topology choices."""

from copy import deepcopy
import unittest
import numpy as np

from test_metal_layout import m  # noqa: F401
from analytical_addon import metal_shaft_ties as ties
from analytical_addon import metal_collector_angles as angles
from analytical_addon import metal_shaft_cage as shaft
from analytical_addon import metal_reinforced_path as path
from analytical_addon import metal_layout_clash as clash


class ShaftTies(unittest.TestCase):
    def setUp(self):
        self.rods = [
            dict(id=str(j), points=[[x, 0, 0], [x, 0, -450]], kind="START", db=20)
            for j, x in enumerate([-130, 130])
        ]
        self.details = {v["id"]: dict(lateralGapMM=100) for v in self.rods}
        self.ring = shaft.hoop("Pilote 1", [0, 0], 1, -50, 14, 300, "SHAFT")

    def test_real_pair_with_inward_returns_and_no_capacity(self):
        original = deepcopy(self.rods)
        plan = ties.design(self.rods, self.details, [0, 0], 0, 100, 4, self.ring, "LIGHT")
        self.assertEqual(len(plan), 4)
        self.assertEqual(self.rods, original)
        self.assertFalse(clash.audit(self.rods + plan + [self.ring], [], []))
        for bar in plan:
            h = bar["hooks"]
            self.assertEqual(bar["wraps"], ["0", "1"])
            self.assertTrue(h["tangent"] and h["engaged"] and bar["openEnds"])
            self.assertAlmostEqual(h["angleDeg"], 135)
            self.assertAlmostEqual(h["insideMM"], 40)
            self.assertAlmostEqual(h["tailMM"], 75)
            self.assertNotIn("capacityKN", bar)
            self.assertGreater(bar["playMM"], 0)
            self.assertGreater(bar["kg"], 0)
        np.testing.assert_allclose(np.diff([b["points"][0][-1] for b in plan]), -100)
        # True collision after moving an endpoint into a rod is still reported.
        plan[0]["points"][0] = [-130, 0, -50]
        self.assertTrue(clash.audit(self.rods + plan, [], []))

    def test_short_blocked_or_overcrowded_tie_is_not_counted(self):
        for pitch, radius in [(30, 300), (100, 145)]:
            ring = dict(self.ring, radius=radius)
            self.assertFalse(ties.design(self.rods, self.details, [0, 0], 0, pitch, 2, ring, "LIGHT"))
        for p in self.rods[0]["points"]:
            p[0] = 20
        self.assertFalse(ties.design(self.rods, self.details, [0, 0], 0, 100, 2, self.ring, "LIGHT"))
        self.assertFalse(any("tiePlayMM" in d for d in self.details.values()))

    def test_ai_does_not_set_limit_angle_or_approve(self):
        g = dict(tuning={}, piles=[[0, 0]], pathway=["COMPACT"], shaft=["FEWER"])
        for name in angles.TARGETS:
            path.validate(dict(g, angleGoal=name))
        for bad in [None, True, 20, "APPROVE", {"min": 15}]:
            with self.assertRaises(ValueError):
                path.validate(dict(g, angleGoal=bad))

    def test_angular_gain_cannot_pay_for_a_capacity_or_equilibrium_loss(self):
        state = dict(
            nodeFailures=0, strutFailures=0, strutPending=2, angleFailures=6, peak=0.6, strutPeak=0.9
        )
        fit = dict(
            uniform=state,
            states=[dict(state) for _ in range(3)],
            over=0,
            uniformOver=0,
            steelDC=0.95,
            maxResidualKN=0,
        )
        base = dict(fitStudy=fit, fit=8, blocked=0, bearingPeak=0.99, angleFailures=6)
        candidate = deepcopy(base)
        candidate.update(angleFailures=4)
        self.assertTrue(angles.acceptable(base, candidate))
        self.assertFalse(angles.acceptable(base, dict(candidate, fit=7)))
        for key, value in [("steelDC", 1.01), ("maxResidualKN", 0.002), ("uniformOver", 1)]:
            self.assertFalse(angles.acceptable(base, dict(candidate, fitStudy=dict(fit, **{key: value}))))
        for key, value in [
            ("strutFailures", 1),
            ("nodeFailures", 1),
            ("strutPending", 3),
            ("angleFailures", 7),
            ("peak", 1.1),
        ]:
            copy = deepcopy(candidate)
            copy["fitStudy"]["states"][-1][key] = value
            self.assertFalse(angles.acceptable(base, copy))
