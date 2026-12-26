"""Static admissibility, discrete steel and independently audited bar geometry."""

import json
from unittest import TestCase
from unittest.mock import patch
import numpy as np

from test_metal_pile_stm import fixture
from test_metal_cap_route import fixture as crossing
from analytical_addon import (
    metal_breakout as breakout,
    metal_cap_design as design,
    metal_cap_nodes as nodes,
    metal_cap_route as route,
    metal_cap_ties as ties,
    metal_cap_weave as weave,
    metal_pile_stm as stm,
)


class NodalSearch(TestCase):
    def test_all_cases_balance_at_every_node_and_keep_reversals(self):
        data, bases, choice, group, o = fixture()
        coords, P, _, _ = stm.ends(data, bases, group, choice["h"])
        n = len(coords) - group["count"]
        edges = stm.topology(coords, n)
        option = (n, nodes.settings(group, o))
        forces, axis, err = stm.resolve(coords, edges, P, nodal=option)
        for (u, v), direction, axial in zip(edges, axis, forces.T):
            P[:, u] += axial[:, None] * direction
            P[:, v] -= axial[:, None] * direction
        self.assertLess(abs(P).max(), 1.0e-5)
        self.assertLess(err.max(), 1.0e-5)
        P[0, 0, 0] += 100
        with self.assertRaises(ValueError):
            stm.resolve(coords, edges, P, nodal=option)
        q = stm.audit(data, bases, choice, group, o, detailing=True, nodal=True)
        self.assertEqual({t["case"] for t in q["diagram"]["demands"]}, {"plus", "minus"})
        self.assertEqual(q["cases"], 2)

    def test_capacity_is_not_created_by_bar_targets(self):
        _, _, _, group, o = fixture()
        area, _, _, count = nodes.settings(group, o)
        self.assertGreater(count, 0)
        self.assertLess(area, np.pi * o["pileD"] ** 2 / 4)
        with self.assertRaises(ValueError):
            nodes.settings(group, dict(o, pileD=420))
        targets = nodes.allocate(np.array([0.7, 1.2, 2000.0, 1.0]), [np.array([0, 1]), np.array([2, 3])], 4)
        self.assertEqual(list(targets), [1, 2, 4, 0])
        spec = ties.schedule(
            [dict(area=np.pi * 256 * count + 0.001)], group["shaft"], o, diameter=nodes.BAR
        )
        self.assertEqual(spec["counts"], [count + 1])

    def test_coordinated_route_checks_real_bends_and_preserves_area_and_legs(self):
        q, ch, o = crossing()
        ch["pileSTM"] = q
        plan = ties.reinforce(q, ch, o, "NODAL")
        self.assertEqual(plan["bars"], 2)
        self.assertEqual(plan["unplaced"], 0)
        self.assertEqual(plan["routing"]["after"]["pairs"], 0)
        self.assertGreater(plan["routing"]["before"]["pairs"], 0)
        self.assertEqual(plan, ties.reinforce(q, ch, o, "NODAL"))
        curves = []
        for row in plan["schedule"]:
            self.assertEqual(len(row["lines"]), row["count"])
            self.assertGreaterEqual(row["provided"], row["area"])
            for line in row["lines"]:
                pts = ties.centerline(line, row["radius"])
                self.assertAlmostEqual(pts[0, 2], -row["ld"])
                self.assertAlmostEqual(np.linalg.norm(pts[-1] - pts[-2]), row["upper"])
                self.assertLessEqual(abs(pts[:, :2]).max(), 4000 - 75 - row["db"] / 2)
                curves.append(pts)
        self.assertFalse(route.collision_set(curves, [nodes.BAR] * len(curves), route.obstacles(ch, o)))
        json.dumps(plan, allow_nan=False)

    def test_no_opening_does_not_remove_failed_bars(self):
        q, ch, o = crossing()
        ch["pileSTM"] = q
        with patch.object(weave, "pack", return_value=np.empty((0, 2))):
            plan = ties.reinforce(q, ch, o, "NODAL")
        self.assertEqual(plan["bars"], 2)
        self.assertGreater(plan["conflicts"], 0)
        self.assertEqual(plan["routing"]["before"], plan["routing"]["after"])
        self.assertIn("P1", plan["routing"]["reason"])

    def test_no_structural_improvement_by_dropping_a_tie(self):
        q, ch, o = crossing()
        ref = dict(peak=1.2, failures=2, node=1.15, bearing=1.2, ratio=1.2)
        q.update(optimization=dict(selected=ref), issues=[])
        ch["pileSTM"] = q
        with (
            patch.object(stm, "audit", return_value={}),
            patch.object(
                design, "metrics", return_value=dict(ref, peak=1, node=0.8, bearing=0.9, ratio=0.9)
            ),
            patch.object(
                ties,
                "reinforce",
                side_effect=[
                    dict(routing=dict(after=dict(pairs=1)), bars=2, kg=12, issues=[], conflicts=2),
                    dict(routing=dict(after=dict(pairs=0)), unplaced=1, unsupported=0),
                ],
            ),
        ):
            saved = design.redesign_nodes({}, [], ch, o)["pileSTM"]
        self.assertFalse(saved["optimization"]["nodes"]["accepted"])
        self.assertEqual(saved["rebar"]["bars"], 2)
        self.assertEqual(saved["optimization"]["selected"], ref)

    def test_key_return_bound_is_a_necessary_condition(self):
        s = dict(hook=477, ld=1504, rings=[dict(developed=False)])
        links = dict(bend=87.5, diameter=25, sleeve=dict(od=45))
        base = dict(
            key=dict(pocket=850),
            foundation=dict(hairpins=dict(inside=664)),
            transfer=dict(breakout=s, links=links),
        )
        space = breakout.return_space(base)
        self.assertEqual(space, dict(required=1740, available=1233))
        for dx in (0, -1):
            proj, front, back = breakout.edge_path(425, (space["required"] + dx) / 2, 87.5)
            self.assertEqual(proj == 1 and front >= 477 and back >= 1504, dx == 0)

    def test_chord_audit_reserves_the_sagitta_only_on_bends(self):
        start = np.array([0.0, 0.0, 0.0])
        spec = dict(db=32, ld=1848, top=2403, radius=144)
        line = ties.bend(
            start,
            np.array([900.0, 0.0, 1350.0]),
            spec,
            np.array([5000.0, 5000.0, 2000.0]),
            16000,
            300,
            (0.0,),
        )
        curve = ties.centerline(line, 144)
        pads = ties.sagitta(curve, 144)
        np.testing.assert_array_equal(pads[[0, 13, 26]], [0, 0, 0])
        self.assertGreater(min(pads[1:13]), 0)
        # A tangent across the middle of a lower bend chord, just clear
        # of the chord but within the actual curved bar's envelope.
        mid = (curve[7] + curve[8]) / 2
        x, _, z = curve[8] - curve[7]
        out = np.array([-z, 0, x]) / np.hypot(x, z)
        mid += out * (26 + pads[7] / 2)
        fixed = [(mid + np.array([[0.0, -50.0, 0.0], [0.0, 50.0, 0.0]]), 20, "Malla")]
        self.assertFalse(route.collision_set([curve], [32], fixed))
        self.assertEqual(weave.audit([curve], fixed), {(0, 1)})

    def test_repack_only_commits_complete_chains_on_one_pile(self):
        # Tie 0 must take tie 1's slot. A cycle or a conflict on a different
        # pile must leave both original paths intact.
        for same, cycle in ((True, True), (True, False), (False, False)):
            schedule = [dict(b=0, a=2), dict(b=0 if same else 1, a=3)]
            free = {0: np.array([[0.0, 0.0], [100.0, 0.0]])}
            keys = np.zeros((2, 4, 3))
            poses = np.zeros((2, 28, 3))

            def options(center, target, *args):
                sample = np.full((1, 28, 3), target[0])
                return sample, sample[:, :4], np.array([1.0])

            def collisions(samples, poses, db):
                if samples[0, 0, 0] == 2:
                    return np.array([[False, True]])
                return np.array([[cycle, False]])

            with (
                patch.object(weave, "candidates", options),
                patch.object(weave, "hits", collisions),
                patch.object(weave, "valid", return_value=[0]),
            ):
                count = weave.repack(
                    keys,
                    poses,
                    [0],
                    schedule,
                    free,
                    np.array([[i, 0, 0] for i in range(4)]),
                    None,
                    None,
                    None,
                    None,
                )
            self.assertGreater(count, 0)
            np.testing.assert_array_equal(keys[:, 0, 0], [2, 3] if same and not cycle else [0, 0])
