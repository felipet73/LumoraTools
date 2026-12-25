"""Reference equilibrium and fail-closed checks. No project soil values."""

from copy import deepcopy
import json
import unittest

import numpy as np
from test_metal_space import O, sample, space, pdf
from analytical_addon import metal_collective as c, metal_collective_rc as rc


OPTIONS = dict(
    O,
    anchorMode="KEY",
    foundation=True,
    sharedMode="AUTO",
    soilMu=0.5,
    allowable=220,
    soilUlt=660,
    liveMax=1.5,
    pileD=750,
    pileLength=16,
    pileArm=0.8,
    pileTie=True,
    pileEfficiency=0.85,
    pileCs=2100,
    pileTs=1200,
    pileVs=520,
    pileC=4800,
    pileT=3000,
    pileV=1450,
    blockC=40000,
    blockT=22000,
    blockV=12000,
    footMaxH=2000,
    pedestalLimit=1200,
    depthLimit=600,
)


def frame():
    nodes = [(0, 0, 0), (0, 4500, 0), (6000, 0, 0), (6000, 4500, 0)]
    fixed = list(range(4))
    base = dict(
        thickness=100,
        grout=25,
        peak=0.85,
        cage=dict(side=2000, depth=1200, ld=1027),
        foundation=dict(hairpins=dict(peak=0.7, embed=0)),
    )
    bases = [dict(deepcopy(base), node=i, name=f"C{i}") for i in fixed]
    cases = []
    for k, (z, fx, fy) in enumerate(
        (([2805, 139, -33, -2699], 5330, 3750), ([-2699, -33, 139, 2805], -5330, -3750))
    ):
        forces = [[fx * 250, fy * 250, n * 1e3, 0, 0, 0] for n in z]
        cases.append(dict(case=f"CP7 {k}", reactions=forces, design=True, deadFactor=0.9))
    m = dict(
        nodes=nodes,
        fixed=fixed,
        cases=cases,
        failed=[],
        service=[dict(case="G", fs=3, reactions=[[0, 0, 100000, 0, 0, 0] for _ in fixed])],
    )
    return m, bases


class Equilibrium(unittest.TestCase):
    def test_simultaneous_shift_in_both_axes_and_torque(self):
        F = np.array([[[10.0, 20.0, 200.0, 11.0, 12.0, 13.0], [-5.0, 10.0, 100.0, 1.0, 2.0, 3.0]]])
        u = c.actions(
            np.array([[-2.0, 1.0], [2.0, -1.0]]), F, np.array([1.2]), np.array([10.0, 20.0]), 2, 100
        )
        np.testing.assert_allclose(u["total"], 456)
        np.testing.assert_allclose(u["first"], [[-176 - 14 - 10, 88 + 12 - 60]])
        np.testing.assert_allclose(u["torque"], 16 - 40 - 10 + 20 - 5)

    def test_pile_equilibrium_four_heads_and_torque(self):
        xy = np.array([[-1.0, -1.0], [-1.0, 1.0], [1.0, -1.0], [1.0, 1.0]])
        u = dict(
            total=np.array([400.0]),
            first=np.array([[600.0, -400.0]]),
            V=np.array([[0.0, 0.0]]),
            torque=np.array([80.0]),
        )
        n, v, r = c.pile_reactions(xy, u)
        np.testing.assert_allclose(n, [[50, -150, 350, 150]])
        np.testing.assert_allclose(v, 10 * np.sqrt(2))
        self.assertLess(r, 1e-8)

    def test_integrals_strip_shear_and_moment(self):
        rect = np.array([[0.0, 0.0, 6.0, 2.0]])
        g = dict(ns=0, xy=np.array([[0.0, 0.0]]))
        u = dict(load=np.array([[120.0]]), offset=np.zeros((1, 1, 2)), factor=np.array([1.0]))
        response = dict(rect=rect, q=np.array([34.0]), slope=np.zeros((1, 2)))
        v, m = rc.sections(g, u, response, rect, 1.0, 0, np.array([-3.0, -1.0, 1.0, 3.0]))
        np.testing.assert_allclose(v, [[0, 40, -40, 0]])
        np.testing.assert_allclose(m, [[0, 40, 40, 0]])

    def test_suspended_beam_does_not_bear_on_soil(self):
        xy = np.array([[-3.0, 0.0], [3.0, 0.0]])
        pads, concrete = c.plan(xy, 0, 1.0, 0.5)
        a = c.actions(xy, np.zeros((1, 2, 6)), np.ones(1), np.zeros(2), 1.0, 240.0)
        q, s, lo, hi = c.soil_reactions(pads, a)
        self.assertAlmostEqual(float(q[0]), 30.0)
        self.assertAlmostEqual(float(hi[0]), 30.0)
        self.assertAlmostEqual(float(lo[0]), 30.0)
        v, m = rc.sections(
            dict(ns=0, xy=xy),
            a,
            dict(q=q, slope=s, rect=pads),
            concrete,
            1.0,
            0,
            np.array([-4.0, 0.0, 4.0]),
        )
        np.testing.assert_allclose(v, 0)
        np.testing.assert_allclose(m, [[0.0, 48.0, 0.0]])

    def test_inertia_and_eccentric_pressure_on_separate_pads(self):
        pads, _ = c.plan(np.array([[-3.0, 0.0], [3.0, 0.0]]), 0, 1.0, 0.5)
        q, s, lo, hi = c.soil_reactions(
            pads, dict(total=np.array([800.0]), first=np.array([[200.0, 20.0]]))
        )
        self.assertAlmostEqual(float(q[0]), 100)
        self.assertAlmostEqual(float(s[0, 0]), 200 / (8 * (9 + 4 / 12)))
        self.assertAlmostEqual(float(hi[0]), 100 + 4 * s[0, 0] + s[0, 1])
        self.assertAlmostEqual(float(hi[0] + lo[0]), 200)

    def test_load_reversal_balanced_by_group(self):
        m, b = frame()
        r = c.analyze(m, b, OPTIONS)
        self.assertIsNotNone(r["selected"])
        selected = r["alternatives"][r["selected"]]
        self.assertEqual(selected["key"], "PILE")
        g = selected["groups"][0]
        self.assertLess(g["minN"], 0)
        self.assertLess(g["residual"], 1.0e-6)
        self.assertGreaterEqual(min(g["pitch"]), 2.25 - 1.0e-7)
        self.assertAlmostEqual(
            sum(p["axial"] for p in g["piles"]),
            212 + 0.9 * 24 * (g["size"][0] * g["size"][1] * selected["h"] + 4 * 4 * 1.2),
        )
        self.assertLessEqual(g["shaft"]["ld"], selected["h"] * 1000 - 180)
        self.assertEqual(r["uplift"], 2699)
        self.assertTrue(all(d["error"] for d in r["alternatives"][:-1]))
        json.dumps(r, allow_nan=False)

    def test_local_checks_are_not_released(self):
        m, b = frame()
        b[0]["peak"] = 2.5
        b[1]["foundation"]["hairpins"]["peak"] = 1.5
        r = c.analyze(m, b, OPTIONS)
        self.assertIsNotNone(r["selected"])
        self.assertEqual(r["local"], ["C0", "C1"])
        reverse = c.analyze(m, b[::-1], OPTIONS)
        self.assertAlmostEqual(reverse["alternatives"][-1]["peak"], r["alternatives"][-1]["peak"])
        self.assertEqual(reverse["alternatives"][-1]["layout"], r["alternatives"][-1]["layout"])

    def test_no_unqualified_tension_or_silent_capacity_defaults(self):
        m, b = frame()
        for setting in (
            dict(pileTie=False),
            dict(pileTs=0),
            dict(blockC=0),
            dict(pileLength=0),
            dict(pileArm=20),
            dict(pileV=20),
            dict(blockT=10),
            dict(pileEfficiency=0.1),
            dict(pileCs=1),
        ):
            r = c.analyze(m, b, dict(OPTIONS, sharedMode="PILE", **setting))
            self.assertIsNone(r["selected"], setting)
            self.assertTrue(r["alternatives"][0]["error"])
        with self.assertRaises(ValueError):
            c.analyze(m, b, dict(OPTIONS, pileTie="yes"))
        with self.assertRaises(ValueError):
            c.analyze(m, b, dict(OPTIONS, pileD=float("nan")))

    def test_unavailable_geometry_and_failed_cases_stop_selection(self):
        m, b = frame()
        for setting in (dict(footMaxH=800), dict(sharedEdge=600), dict(sharedMode="MAT", allowable=0)):
            self.assertIsNone(c.analyze(m, b, dict(OPTIONS, **setting))["selected"])
        m["failed"] = ["CP sin resolver"]
        self.assertIn("incompletos", c.analyze(m, b, OPTIONS)["error"])
        m["failed"] = []
        b[2]["grout"] = 40
        self.assertIn("cotas", c.analyze(m, b, OPTIONS)["error"])
        self.assertEqual(c.groups(np.array([[0, 0], [1, 1]]), 0), [])

    def test_full_frame_and_backward_compatibility(self):
        before = space.calculate(sample(), dict(OPTIONS, sharedMode="OFF"))
        after = space.calculate(sample(), OPTIONS)
        self.assertIsNone(before["shared"])
        self.assertEqual(before["model"], after["model"])
        self.assertEqual(before["bases"], after["bases"])
        s = pdf.summary(after)
        choices = s["shared"]["alternatives"]
        self.assertEqual(len(choices), 6)
        self.assertTrue(all(not r["error"] for r in choices))
        best = choices[s["shared"]["selected"]]
        self.assertAlmostEqual(best["volume"], min(r["volume"] for r in choices))
        self.assertEqual(len(best["groups"]), 2)
        self.assertTrue(all(0 < g["step"] <= 200 for g in best["groups"]))
        self.assertTrue(pdf.document(after).startswith(b"%PDF"))
