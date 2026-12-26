"""Reference free bodies and fault injection for the supplemental path study."""

from copy import deepcopy
import json
import unittest

import numpy as np
from test_metal_anchor_transfer import ACTIONS, OPTIONS, trial
from analytical_addon import metal_breakout as breakout, metal_pile_stm as cap


class Crossings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = dict(OPTIONS, optimizeClosures=True, positionCoupler=True, linkResistance=160)
        cls.b = trial(**cls.o)
        cls.hp = cls.b["foundation"]["hairpins"]
        cls.T = np.zeros((3, cls.b["count"]))
        cls.T[0, 0] = 1e5
        cls.T[1] = 1e5

    def test_distinct_legs_and_active_heads(self):
        a = breakout.crossings(self.b, self.hp, self.T, 0)
        self.assertEqual(a["legs"], 4 * self.b["count"])
        self.assertEqual(a["missed"], 0)
        self.assertAlmostEqual(a["low"], self.hp["crack"])
        # The third case has no tension and never requires a tensile tie.
        for key in ("end", "hook"):
            hp = dict(self.hp, **{key: 0 if key == "end" else 5000})
            self.assertEqual(breakout.crossings(self.b, hp, self.T, 0)["missed"], 2)
        self.assertIsNone(breakout.crossings(self.b, self.hp, self.T * 0, 0)["upper"])

    def test_a_repeated_leg_has_no_second_capacity(self):
        hp = deepcopy(self.hp)
        hp["pins"][1]["legs"][0] = hp["pins"][0]["legs"][0]
        with self.assertRaises(ValueError):
            breakout.crossings(self.b, hp, self.T, 0)

    def test_a_bend_cannot_be_counted_as_a_straight_leg(self):
        self.assertLess(breakout.edge_path(425, 478, 87.5)[0], 1)
        self.assertEqual(breakout.edge_path(425, 950, 87.5)[0], 1)
        labels, F = zip(*ACTIONS)
        d = breakout.review(self.b, self.hp, np.array(F), self.T, labels, self.o)
        self.assertTrue(d["issues"])
        self.assertTrue(all(not r["developed"] for r in d["rings"]))
        self.assertFalse(any("disponibles" in r["name"] for r in d["rows"]))
        self.assertEqual(d["cases"], len(F))


def fixture():
    xy = np.array([[-3, -2.25], [-3, 2.25], [3, -2.25], [3, 2.25]])
    first = np.array(
        [
            [300.0, -400.0, 3400.0, 60.0, 30.0, 100.0],
            [0.0, 5.0, -200.0, 2.0, 3.0, 4.0],
            [200.0, 70.0, -100.0, 5.0, 6.0, 7.0],
            [-30.0, -60.0, 1200.0, 8.0, 9.0, 10.0],
        ]
    )
    data = dict(
        positions=xy,
        F=np.array([first * 1000, first, -first]),
        ns=1,
        labels=["service", "plus", "minus"],
        top=1.525,
        ped=np.array([100.0, 105.0, 80.0, 60.0]),
        gamma=np.array([1.0, 1.2, 0.9]),
    )
    bases = [
        dict(
            name=str(i),
            thickness=300,
            grout=25,
            cage=dict(depth=1200),
            transfer=dict(pedestalSTM=dict(z=640, r=770, a=618, socket=650, issues=[])),
        )
        for i in range(4)
    ]
    piles = [dict(x=x, y=y) for x in np.linspace(-4.675, 4.675, 5) for y in (-3.925, 0, 3.925)]
    group = dict(
        size=[10.6, 9.1],
        center=[0, 0],
        count=len(piles),
        piles=piles,
        shaft=dict(db=25, count=24, radius=275.5, ld=1255),
        mesh=[dict(area=3e4), dict(area=4e4)],
    )
    return data, bases, dict(h=2.0), group, dict(fc=28, cageFy=420, pileD=750, pileLength=16)


class PilePath(unittest.TestCase):
    def test_compatible_axial_solution_and_reversal(self):
        xyz = np.array([[0.0, 0.0, 0.0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
        edges = [(i, j) for i in range(4) for j in range(i + 1, 4)]
        forces = np.zeros_like(xyz)
        forces[0, 2] = 27
        forces[3, 2] = -27
        t, _, _ = cap.resolve(xyz, edges, [forces, -forces])
        np.testing.assert_allclose(t[0], [0, 0, -27, 0, 0, 0], atol=1.0e-8)
        np.testing.assert_allclose(t[0], -t[1])
        with self.assertRaises(ValueError):
            cap.resolve(xyz, edges[:-1], [forces])
        forces[2, 1] = 8
        with self.assertRaises(ValueError):
            cap.resolve(xyz, edges, [forces])

    def test_three_forces_and_three_moments_at_every_interface(self):
        data, bases, choice, group, o = fixture()
        pos, P, N, V = cap.ends(data, bases, group, choice["h"])
        self.assertEqual(len(P), 2)
        self.assertLess(N.min(), 0)
        for i, xy in enumerate(data["positions"]):
            f = P[:, i * 8 : (i + 1) * 8]
            q = pos[i * 8 : (i + 1) * 8] - [*xy, 3.525]
            R = -data["F"][1:, i].copy()
            R[:, 2] -= data["ped"][i] * data["gamma"][1:]
            np.testing.assert_allclose(f.sum(1), R[:, :3], atol=1.0e-7)
            np.testing.assert_allclose(np.cross(q, f).sum(1), R[:, 3:], atol=1.0e-7)
        np.testing.assert_allclose(P.sum(1), 0, atol=1.0e-7)
        np.testing.assert_allclose(np.cross(pos, P).sum(1), 0, atol=1.0e-7)

    def test_diagram_is_one_equilibrated_case_not_a_mix_of_peaks(self):
        s = cap.audit(*fixture())
        self.assertEqual(s["cases"], 2)
        self.assertEqual(len(s["heads"]), 15)
        self.assertGreater(s["unresolved"], 0)
        self.assertTrue(s["issues"])
        json.dumps(s, allow_nan=False)
        diagram = s["diagram"]
        pos = np.array(diagram["nodes"])
        errors = np.array(diagram["loads"])
        for bar in diagram["bars"]:
            a, b = bar["a"], bar["b"]
            vec = pos[b] - pos[a]
            v = bar["force"] * vec / np.linalg.norm(vec)
            errors[a] += v
            errors[b] -= v
        np.testing.assert_allclose(errors, 0, atol=1e-5)

    def test_short_dowels_and_missing_node_block_verification(self):
        args = fixture()
        args[3]["shaft"]["ld"] = 200
        s = cap.audit(*args)
        self.assertTrue(any("Desarrollo" in issue for issue in s["issues"]))
        args[1][0]["transfer"]["pedestalSTM"] = {"issues": ["Sin desarrollo"]}
        with self.assertRaises(ValueError):
            cap.audit(*args)
