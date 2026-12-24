"""Reference solutions and regression tests for semi-rigid joints and HSS crosses."""

import json
from math import pi
import unittest

import numpy as np

from test_metal_space import sample, O, SITE, steel, space, pdf
from analytical_addon import metal_brace as brace, metal_moment as moment, metal_gusset


def frame():
    bars = sample()
    for b in bars:
        if b["kind"] == "COLUMN":
            b["section"] = (520, 260, 16, 22)
        elif b["web"] == 1:
            b["section"] = (220, 140, 8, 12)
    return bars


OPTIONS = dict(O, braceAxes="XY", momentWeb=True, jointK=40.0, pedestal=1400.0)


def demo():
    bars = frame()
    for b in bars:
        b["section"] = (
            (580, 320, 20, 26)
            if b["kind"] == "COLUMN"
            else ((420, 300, 14, 24), (260, 180, 10, 14))[b["web"]]
        )
    return bars


class Springs(unittest.TestCase):
    def test_fixed_end_load_and_recovered_rotations(self):
        L = 4500.0
        p = steel.properties((220, 140, 8, 12))
        k = space.solver.local_stiffness(L, steel.E, steel.E * p["A"], steel.G * p["J"], p["Ix"], p["Iy"])
        f = np.zeros((12, 1))
        f[4] = 13 * L * L / 12
        f[10] = -f[4]
        for sides in ((True, False), (True, True)):
            for C in (1.0, 40.0, 500.0):
                kc, fc, (dofs, rot, loads) = moment.springs(k, f, sides, C)
                factor = 2 if sides[1] else 4
                expected = f[4, 0] / (1 + factor * steel.E * p["Ix"] / (L * C * 1e9))
                self.assertAlmostEqual(fc[4, 0], expected, places=6)
                np.testing.assert_allclose(kc, kc.T)
                u = np.arange(12) * 0.0003
                v = u.copy()
                v[dofs] = loads[:, 0] - rot @ u
                action = kc @ u - fc[:, 0]
                np.testing.assert_allclose(action, k @ v - f[:, 0], atol=1e-5)
                np.testing.assert_allclose(action[dofs], (u[dofs] - v[dofs]) * C * 1e9, atol=1e-5)

    def test_web_only_overrides_and_mixed_ends(self):
        bars = frame()
        bars[2].update(momentWeb=False, simpleWeb=True)
        r = space.calculate(bars, OPTIONS)
        self.assertEqual([j.get("kind") for j in r["joints"]], ["WEB", "MOMENT", None, None])
        bars[4]["web"] = 1
        r = space.calculate(bars, OPTIONS)
        joint = next(g for g in r["joints"] if g["name"] == bars[5]["name"])
        self.assertEqual(joint["connected"], [True, False])
        self.assertIn("mixtos", joint["error"])

    def test_no_false_solution_when_plate_clearance_or_stiffness_fails(self):
        for bars, k in ((sample(), 40), (frame(), 500)):
            r = space.calculate(bars, dict(OPTIONS, jointK=k))
            web = [j for j in r["joints"] if j.get("kind") == "MOMENT"]
            self.assertEqual(len(web), 2)
            for j in web:
                self.assertIn("error", j)
                self.assertNotIn("plate", j)
            self.assertTrue(pdf.document(r).startswith(b"%PDF"))


class Bracing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = space.calculate(frame(), OPTIONS)

    def test_spring_plate_and_joint_capacity(self):
        # Capacity mechanisms exhaust the old X beam. Retain that regression
        # and check the clearance against an actual strong-axis continuity plate.
        self.assertTrue(any("error" in j for j in self.r["joints"] if "kind" not in j))
        r = space.calculate(demo(), OPTIONS)
        moments = [j for j in r["joints"] if j.get("kind") == "MOMENT"]
        self.assertEqual(len(moments), 2)
        for j in moments:
            self.assertGreater(j["rotation"], 0)
            self.assertGreaterEqual(j["upper"], OPTIONS["jointK"])
            self.assertGreaterEqual(j["mu"], j["mp"])
            self.assertLessEqual(j["peak"], 1)
            for seat in j["seats"]:
                self.assertGreaterEqual(j["mu"], seat["m82"])
                self.assertGreaterEqual(seat["clear"], 260 + 2 * j["plate"] + 12)
        self.assertTrue(any("358" in s for s in self.r["reviews"]))
        self.assertTrue(any("PEAC" in s for s in self.r["reviews"]))
        copy = json.loads(json.dumps(self.r, allow_nan=False))
        self.assertEqual(pdf.document(copy), pdf.document(self.r))

    def test_hss_closed_form_and_assembly(self):
        d = brace.section(193.7, 9.5, 5000.0, 1.0)
        wall = 0.93 * 9.5
        area = pi * wall * (193.7 - wall)
        self.assertAlmostEqual(d["phiT"], 0.9 * 290 * area)
        self.assertAlmostEqual(d["expectedT"], 1.4 * 290 * area)
        r2 = (193.7**2 + (193.7 - 2 * wall) ** 2) / 16
        self.assertAlmostEqual(
            d["phiC"], 0.9 * 290 * area * 0.658 ** (290 * 5000**2 / (pi**2 * steel.E * r2))
        )
        K = np.zeros((12, 12))
        F = np.zeros((12, 1))
        masses = np.zeros((2, 2))
        ids, force, geo = brace.assemble(
            [dict(d, i=0, j=1, length=5000)], [(0, 0, 0), (4000, 0, 3000)], K, F, masses
        )[0]
        np.testing.assert_allclose(K, K.T)
        self.assertEqual(np.linalg.matrix_rank(K), 1)
        self.assertAlmostEqual(K[0, 0], steel.E * area / 5000 * 0.8**2)
        self.assertAlmostEqual(K[2, 6], -steel.E * area / 5000 * 0.8 * 0.6)
        self.assertAlmostEqual(force[-1], steel.E * area / 5000 * 0.6)
        np.testing.assert_allclose(geo @ np.array([0, 0, 0, 4, 0, 3]), 0, atol=1e-18)
        self.assertAlmostEqual(-F.sum(), d["kg"] * 9.80665)
        self.assertAlmostEqual(masses.sum(), -F.sum() / 1000)

    def test_both_axes_reactions_and_drift(self):
        s = self.r["model"]
        self.assertEqual(len(s["braces"]), 8)
        self.assertEqual(
            {(d["axis"], d["d"], d["t"]) for d in s["braces"]}, {("X", 193.7, 9.5), ("Y", 168.3, 8)}
        )
        unbraced = space.solve(frame(), dict(OPTIONS, braceAxes="NONE"))[0]
        for c in s["cases"]:
            np.testing.assert_allclose(np.sum(c["reactions"], axis=0)[:3], -np.array(c["load"]), atol=1e-6)
        for a, axis in enumerate("XY"):
            cases = [c for c in s["cases"] if c["case"].startswith("E" + axis)]
            self.assertEqual({np.sign(c["load"][a]) for c in cases}, {-1, 1})
            ref = next(c for c in unbraced["cases"] if c["case"] == cases[0]["case"])
            self.assertLess(
                np.linalg.norm(np.array(cases[0]["motion"])[:, a]),
                np.linalg.norm(np.array(ref["motion"])[:, a]),
            )
        for d in s["braces"]:
            self.assertTrue(0.30 <= d["share"] <= d["shareMax"] <= 0.70)
            self.assertGreater(d["compression"], 0)
            self.assertGreater(d["tension"], 0)

    def test_seismic_weight_axis_system_and_missing_demand(self):
        s = space.solve(frame(), dict(OPTIONS, braceAxes="X", site=dict(SITE, systemx="BRACED")))[0]
        ref = space.solve(frame(), dict(OPTIONS, braceAxes="NONE", site=SITE))[0]
        self.assertAlmostEqual(
            s["eq"]["weight"] - ref["eq"]["weight"], sum(d["kg"] for d in s["braces"]) * 0.00980665 / 2
        )
        with self.assertRaisesRegex(ValueError, "arriostrado en Y"):
            space.solve(frame(), dict(OPTIONS, site=dict(SITE, systemx="BRACED")))
        r = space.calculate(frame(), dict(OPTIONS, quakeY=0))
        self.assertTrue(any("Eje Y · Falta demanda" in note for note in r["reviews"]))

    def test_line_width_grouping_and_no_chaining(self):
        nodes = [(0, y, 0) for y in (0, 900, 1000, 1500, 10000)]
        ds = [dict(i=i, axis="X", level=3200) for i in range(len(nodes))]
        groups = list(brace.lines(ds + [dict(ds[0], level=6400)], nodes))
        self.assertEqual(sorted(len(group) for group in groups), [1, 1, 1, 3])
        self.assertEqual([d["line"] for d in ds], [0, 0, 0, 1500, 10000])

    def test_exclusions_and_multi_storey_continuity(self):
        bars = frame()
        bars += [
            dict(
                r,
                name="F2-" + r["name"],
                a=(*r["a"][:2], r["a"][2] + 3200),
                b=(*r["b"][:2], r["b"][2] + 3200),
            )
            for r in list(bars)
        ]
        bars[-1]["noBrace"] = True
        s = space.solve(bars, OPTIONS)[0]
        self.assertEqual(len(s["braces"]), 14)
        for d in s["braces"]:
            self.assertEqual(s["nodes"][d["j"]][2] - s["nodes"][d["i"]][2], 3200)
        bars[-2]["noBrace"] = True
        with self.assertRaisesRegex(ValueError, "vano arriostrado en X a Z 6.4"):
            space.solve(bars, OPTIONS)

    def test_crossing_with_insufficient_space_is_pending(self):
        r = self.r
        from copy import deepcopy

        tiny = deepcopy(r["model"])
        for d in tiny["braces"]:
            d["length"] *= 0.25
        # Scale down the layout while retaining the actual tube schedule.
        tiny["nodes"] = [tuple(x * 0.25 for x in n) for n in tiny["nodes"]]
        bays = metal_gusset.design(tiny, r["members"], OPTIONS)
        self.assertTrue(all(g["failed"] for g in bays))
        self.assertTrue(any("error" in e for g in bays for e in g["ends"]))

    def test_iteration_and_exhaustion_keep_evaluated_sizes(self):
        for o, expected in (
            (dict(OPTIONS, quake=750, quakeY=550, braceDrift=0.05), True),
            (dict(OPTIONS, braceMax=140), False),
        ):
            s = space.solve(frame(), o)[0]
            history = s["braceHistory"]
            self.assertAlmostEqual(history[-1]["kg"], sum(d["kg"] for d in s["braces"]))
            self.assertTrue(all(d["d"] <= o["braceMax"] for d in s["braces"]))
            self.assertEqual(history[-1]["peak"] <= 1, expected)
            if expected:
                self.assertGreater(len(history), 1)
                self.assertTrue(all(a["kg"] < b["kg"] for a, b in zip(history, history[1:])))
                self.assertFalse(history[-1]["failed"])
            else:
                self.assertTrue(history[-1]["failed"])
                self.assertTrue(any("agotada" in n for n in brace.reviews(s, o)))
