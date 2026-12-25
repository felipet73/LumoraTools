"""Coordinated anchorage trial. Synthetic concurrent actions in N, mm."""

from itertools import product
import unittest
import numpy as np
from test_metal_anchor_transfer import COL, OPTIONS
from analytical_addon import metal_jacket, metal_member
from analytical_addon import (
    metal_anchor_transfer as tr,
    metal_breakout,
    metal_joint_cage as joint,
    metal_pedestal_stm as region,
)


class JointCage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.F = np.array(
            [
                [1864479 * x, 1257605 * y, z, 170313408 * mx, 257564933 * my, 189189996 * mz]
                for z in (3063055, -2697548)
                for x, y, mx, my, mz in product((-1, 1), repeat=5)
            ],
            dtype=float,
        )
        cls.labels = [str(i) for i in range(len(cls.F))]
        cls.column = dict(
            COL,
            jacket=metal_jacket.geometry(COL["section"], 3200, OPTIONS),
            cap=metal_member.properties(COL["section"]),
        )
        cls.base = dict(
            checks={tr.RAW[-1]: 3}, search={}, foundation=dict(hairpins={}), count=4, inches=1.125
        )
        cls.opts = dict(
            OPTIONS,
            optimizeClosures=True,
            customSleeve="Alternative",
            customOuter=45,
            customLength=222,
            linkResistance=850,
            stretchLength=520,
            hookReserve=20,
            vendor=dict(
                strategy="MARGIN", diameterMM=63.5, embedMM=860, capacityKN=850, limitKN=600, closureKN=170
            ),
            verifyPath=True,
            jointCage="ECONOMY",
            regionGoal="MASS",
            pedestal=2850,
            pedestalLimit=2850,
            optimizeSTM=True,
            jacket=True,
        )
        cls.b, cls.hp = tr.search(cls.column, cls.F, cls.labels, cls.opts, 4400, cls.base)

    def test_return_and_mass(self):
        b = dict(self.b, foundation=dict(hairpins=self.hp))
        t = b["transfer"]
        rings = t["links"]
        self.assertTrue(rings["external"])
        self.assertEqual(rings["sleeve"]["count"], len(rings["spans"]) * rings["rows"])
        self.assertGreaterEqual(rings["sleeve"]["clearance"], 25)
        self.assertEqual(rings["castingFactor"], 1.3)
        p = metal_breakout.review(b, self.hp, self.F, t["_tensions"], self.labels, self.opts)
        self.assertFalse(p["issues"])
        self.assertEqual(p["leg"]["missed"], 0)
        self.assertTrue(all(r["developed"] and r["back"] >= p["ld"] for r in p["rings"]))
        s = region.design(b, list(zip(self.labels, self.F)), self.opts, "MASS", 2000)
        first = t["coordination"]["alternatives"][0]
        self.assertAlmostEqual(first["kg"], b["kg"] + s["kg"])
        self.assertGreater(first["concrete"], 1)
        self.assertIn("box", b["key"])
        self.assertNotIn("stm", t)

    def test_no_space_no_optimistic_result(self):
        o = dict(self.opts, pedestal=2400, pedestalLimit=3000)
        self.assertIsNone(tr.search(self.column, self.F, self.labels, o, 2400, self.base))
        self.assertEqual(self.base["count"], 4)

    def test_incomplete_takeoff_is_not_zero(self):
        self.assertIsNone(joint.takeoff({}, 28))
        cap = dict(key="PILE", pileSTM=dict(rebar=dict(unplaced=1)))
        self.assertIsNone(joint.takeoff(dict(shared=dict(selected=0, alternatives=[cap])), 28))
