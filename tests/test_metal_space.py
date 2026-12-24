"""Analytical and failure checks, N, mm, MPa."""

from copy import deepcopy
import json
from math import sqrt
import unittest
import numpy as np
import test_frame
from analytical_addon import (
    metal_space as space,
    metal_member as steel,
    metal_rbs as rbs,
    metal_base as base,
    metal_space_report as pdf,
)

O = dict(space.OPTIONS, lb=1.5)
SITE = dict(test_frame.SITE, systemx="STEEL", systemy="STEEL", rx=3, ry=4, irregular=False)
COLUMN = (420, 220, 12, 18)
BEAM = (300, 160, 10, 14)


def sample():
    bars = []

    def add(a, b, kind, web, sec):
        bars.append(dict(name=str(len(bars) + 1), kind=kind, web=web, section=sec, a=a, b=b))

    for x in (0, 6000):
        for y in (0, 4500):
            add((x, y, 0), (x, y, 3200), "COLUMN", 0, COLUMN)
        add((x, 0, 3200), (x, 4500, 3200), "BEAM", 1, (260, 150, 9, 12))
    for y in (0, 4500):
        add((0, y, 3200), (6000, y, 3200), "BEAM", 0, BEAM)
    return bars


class Space(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = space.calculate(sample(), O)

    def test_cantilever_both_axes_chord_second_order_and_rotation(self):
        L = 3200
        p = steel.properties(COLUMN)
        P = p["kgm"] * 0.00980665 * L / 2
        for web in (0, 1):
            bar = dict(sample()[0], web=web)
            s, e = space.solve([bar], O)
            for j, case in enumerate(("4 WX+", "4 WY+")):
                row = next(c for c in s["cases"] if c["case"] == case)
                inertia = p["Ix" if web == j else "Iy"]
                f = (O["wind"], O["windY"])[j] * 1000
                exact = f / (3 * steel.E * inertia / L**3 - 1.2 * P / L)
                self.assertAlmostEqual(row["motion"][1][j], exact)
                self.assertAlmostEqual(row["motion"][1][1 - j], 0)
                self.assertAlmostEqual(abs(row["reactions"][0][4 - j]), L * f + 1.2 * P * exact, places=4)
        T = e[0]["k"][3, 3]
        self.assertAlmostEqual(T, steel.G * p["J"] / L)

    def test_equilibrium_cases_and_eccentricity(self):
        s = self.model["model"]
        self.assertGreater(len(s["cases"]), 50)
        for c in s["cases"]:
            np.testing.assert_allclose(np.sum(c["reactions"], axis=0)[:3], -np.array(c["load"]), atol=1e-6)
        rows = {c["case"]: c for c in s["cases"]}
        self.assertAlmostEqual(rows["5 EX+ +0.3Y ex+ ey-"]["load"][1], 0.3 * O["quakeY"] * 1000)
        left = rows["EX ex-"]["motion"]
        right = rows["EX ex+"]["motion"]
        self.assertNotAlmostEqual(left[1][0], right[1][0])
        self.assertAlmostEqual(left[1][0], right[3][0])
        self.assertGreater(max(m["torsion"] for m in self.model["members"]), 0)
        self.assertGreater(self.model["members"][0]["interaction"], 0)

    def test_site_weights_and_two_axes(self):
        bars = sample()
        s, e = space.solve(bars, dict(O, site=SITE))
        eq = s["eq"]
        weight = (
            sum(
                steel.properties(r["section"])["kgm"] * a["L"] * 0.00980665 * (0.5 if a["col"] else 1)
                for r, a in zip(bars, e)
            )
            / 1000
        )
        self.assertAlmostEqual(eq["weight"], weight + 21 * O["dead"])
        self.assertAlmostEqual(eq["directions"]["x"]["base"] * 3, eq["directions"]["y"]["base"] * 4)
        s2 = space.solve(bars, dict(O, site=SITE, storage=True))[0]
        self.assertAlmostEqual(s2["eq"]["weight"] - eq["weight"], 0.25 * 21 * O["live"])
        with self.assertRaises(ValueError):
            space.solve(bars, dict(O, site=dict(SITE, irregular=True)))

    def test_bad_topology(self):
        bars = sample()
        for bad in (
            dict(bars[-1], name="dup"),
            dict(bars[-1], name="skew", b=(6000, 10, 3200)),
            dict(bars[0], name="mid", a=(2000, 0, 0), b=(2000, 0, 3200)),
            dict(bars[-1], name="lost", a=(0, 0, 4000), b=(6000, 0, 4000)),
        ):
            with self.assertRaises(ValueError):
                space.solve([*bars, bad], O)
        with self.assertRaises(ValueError):
            space.solve(bars, dict(O, quakeY=float("nan")))

    def test_arc_and_probable_moment(self):
        g = rbs.geometry(BEAM, 80, 195, 22, 5580, "A572-50", 14.0)
        self.assertAlmostEqual(g["zr"], steel.properties(BEAM)["Zx"] - 2 * 22 * 14 * 286)
        self.assertAlmostEqual(g["mpr"], 397.5 * 1.1 * g["zr"])
        self.assertAlmostEqual(g["v"], 2 * g["mpr"] / 5225 + 7 * 5225)
        self.assertAlmostEqual(g["mf"], g["mpr"] + 177.5 * g["v"])
        self.assertAlmostEqual(sqrt(g["radius"] ** 2 - 97.5**2), g["radius"] - 22)
        for a, b, c in [(79, 195, 22), (80, 256, 22), (80, 195, 41)]:
            with self.assertRaises(ValueError):
                rbs.geometry(BEAM, a, b, c, 5580, "A572-50", 14.0)

    def test_flange_only_and_no_silent_qualification(self):
        r = self.model
        self.assertEqual(len(r["panels"]), 4)
        for j in r["joints"]:
            if j["name"] in ("3", "6"):
                self.assertIn("alma", j["error"])
            else:
                self.assertLess(j["mf"], j["mpe"])
                self.assertLessEqual(j["ratio"], 1)
        for p in r["panels"]:
            self.assertGreaterEqual(p["ratio"], 1)
            self.assertGreaterEqual(p["phiRn"], p["ru"])
        blocked = space.calculate(sample(), dict(O, lb=0))
        self.assertTrue(all("error" in g for g in blocked["joints"]))
        self.assertEqual(blocked["panels"], [])
        bad = sample()
        for v in bad:
            if v["kind"] == "COLUMN":
                v["section"] = (300, 160, 10, 14)
        self.assertTrue(any(p["issues"] for p in space.calculate(bad, O)["panels"]))

    def test_contact_pressure_uplift_and_biaxial_symmetry(self):
        L = np.array([[1e5, 0, 0], [-1e5, 0, 0], [0, 6e6, -8e6], [0, -6e6, 8e6]])
        q, T = base.contact(600, 400, base.SIGNS * [200, 150], L, 5000)
        self.assertAlmostEqual(q[0], 1e5 / 240000)
        self.assertEqual(max(T[0]), 0)
        self.assertEqual(q[1], 0)
        np.testing.assert_allclose(T[1], 25000)
        self.assertGreater(T[2].max(), 0)
        np.testing.assert_allclose(T[2], T[3, ::-1])
        self.assertAlmostEqual(q[2], q[3])

    def test_plate_selection_and_raw_limit(self):
        b = self.model["bases"][0]
        self.assertLessEqual(b["peak"], 1)
        self.assertGreater(b["pressure"], 0)
        self.assertGreater(b["tension"], 0)
        self.assertEqual(b["peak"], max(b["checks"].values()))
        bad = space.calculate(sample(), dict(O, pedestal=1050))["bases"][0]
        self.assertGreater(bad["peak"], 1)
        self.assertLess(bad["peak"], 1.01)
        self.assertIn("error", base.design(sample_col(), [("C", [0] * 6)], dict(O, pedestal=400)))

    def test_torsion_on_rod_group(self):
        b = base.design(sample_col(), [("T", [0, 0, 0, 0, 0, 1e6])], O)
        self.assertAlmostEqual(b["shear"], 1e6 / (4 * sqrt(b["x"] ** 2 + b["y"] ** 2)))
        self.assertEqual(b["pressure"], 0)

    def test_snapshot_and_pdf(self):
        before = deepcopy(self.model)
        actual = json.loads(json.dumps(self.model, allow_nan=False))
        self.assertEqual(pdf.summary(actual)["revision"], pdf.summary(self.model)["revision"])
        self.assertTrue(pdf.document(actual).startswith(b"%PDF"))
        self.assertEqual(before, self.model)


def sample_col():
    return dict(sample()[0], i=0)
