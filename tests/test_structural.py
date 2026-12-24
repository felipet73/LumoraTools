"""Independent examples in kN, m and MPa. No Blender runtime required."""

import math
import sys
import unittest
from importlib import import_module
from pathlib import Path
from types import ModuleType

root = ModuleType("structure_addon")
root.__path__ = [str(Path(__file__).resolve().parents[1] / "blender" / "lumora_blender")]
sys.modules[root.__name__] = root
nec = import_module("structure_addon.structural_loads")
rc = import_module("structure_addon.structural_concrete")

SITE = dict(
    soil="D",
    zone=4,
    region="ANDES",
    importance=1.0,
    plan=1.0,
    elevation=1.0,
    systemx="RC",
    systemy="WALL",
    rx=8,
    ry=5,
    specific=False,
    sax=0.0,
    say=0.0,
)
FLOOR = dict(height=3, dead=1000, live=200, storage=False, kx=0, ky=0)


class LoadsTest(unittest.TestCase):
    def test_seven_combinations(self):
        a = {name: (round(g, 4), w, e) for name, g, w, e in nec.combinations(10, 3, 1, 2, 4)}
        self.assertEqual(len(a), 13)
        self.assertEqual(a["1"], (14, 0, 0))
        self.assertEqual(a["2"], (18.8, 0, 0))
        self.assertEqual(a["3L"], (21.4, 0, 0))
        self.assertEqual(a["3W−"], (18.4, -0.5, 0))
        self.assertEqual(a["4+"], (17, 1, 0))
        self.assertEqual(a["5−"], (15.4, 0, -1))
        self.assertEqual(a["6−"], (9, -1, 0))
        self.assertEqual(a["7+"], (9, 0, 1))
        self.assertTrue(all(not w * e for _, w, e in a.values()))

    def test_spectrum(self):
        r = nec.spectrum(4, "D", "ANDES", 0.2)
        self.assertAlmostEqual(r["Sa"], 2.48 * 0.4 * 1.2)
        self.assertAlmostEqual(r["Tc"], 0.55 * 1.28 * 1.19 / 1.2)
        self.assertAlmostEqual(nec.spectrum(4, "D", "ANDES", r["Tc"] * 2)["Sa"], r["Sa"] / 2)
        r = nec.spectrum(5, "E", "COAST", 0.01)
        self.assertAlmostEqual(nec.spectrum(5, "E", "COAST", 2 * r["Tc"])["Sa"], 0.5 * 0.85 * 1.8 / 2**1.5)
        with self.assertRaises(ValueError):
            nec.spectrum(1, "F", "EAST", 0.5)

    def test_floor_shear_and_overturning(self):
        r = nec.seismic([FLOOR, dict(FLOOR, height=6, storage=True)], SITE)
        self.assertEqual(r["weight"], 2050)
        x = r["directions"]["x"]
        base = 2050 * 2.48 * 0.4 * 1.2 / 8
        self.assertAlmostEqual(x["base"], base)
        first, top = x["rows"]
        self.assertAlmostEqual(first["force"], base * 1000 / (1000 + 2100))
        self.assertAlmostEqual(top["force"] + first["force"], base)
        self.assertAlmostEqual(top["shear"], top["force"])
        self.assertAlmostEqual(x["overturning"], 3 * first["force"] + 6 * top["force"])
        self.assertNotIn("drift", top)
        self.assertAlmostEqual(r["directions"]["y"]["base"], base * 8 / 5)

    def test_stiffness_rayleigh_drift_and_cap(self):
        r = nec.seismic([dict(FLOOR, kx=10000, ky=100000)], SITE)
        x = r["directions"]["x"]
        self.assertAlmostEqual(x["rayleigh"], 2 * math.pi * math.sqrt(1000 / 9.80665 / 10000))
        self.assertAlmostEqual(x["period"], 1.3 * 0.055 * 3**0.9)
        self.assertAlmostEqual(x["rows"][0]["drift"], x["base"] / 10000 / 3 * 0.75 * 8)
        self.assertTrue(any("2 %" in msg for msg in r["warnings"]))

    def test_missing_critical_inputs(self):
        for floors, site in [
            ([], SITE),
            ([FLOOR, FLOOR], SITE),
            ([FLOOR, dict(FLOOR, height=6, kx=1)], SITE),
            ([FLOOR], dict(SITE, importance=1.3)),
            ([FLOOR], dict(SITE, rx=0)),
        ]:
            with self.assertRaises(ValueError):
                nec.seismic(floors, site)
        y = nec.seismic([FLOOR], dict(SITE, importance=1.5, sax=2, say=0.2))["directions"]
        self.assertEqual(y["x"]["usedSa"], 2)
        self.assertAlmostEqual(y["y"]["usedSa"], 1.1904)


class ConcreteTest(unittest.TestCase):
    def test_beam_uniform_and_self_weight(self):
        r = rc.design("IfcBeam", [0.3, 0.55, 6], dict(dead=4, live=2, tributary=3))
        c = r["current"]
        expected = 1.2 * (12 + 0.3 * 0.55 * 24) + 1.6 * 6
        self.assertAlmostEqual(c["Mu"], expected * 36 / 8)
        self.assertAlmostEqual(c["Vu"], expected * 3)
        self.assertEqual(c["MuCase"], "2")
        self.assertGreaterEqual(c["bottom"]["phiMn"], c["Mu"])
        area = c["bottom"]["provided"]
        self.assertAlmostEqual(
            c["bottom"]["phiMn"], 0.9 * area * 420 * (492 - area * 420 / (2 * 0.85 * 28 * 300)) / 1e6
        )
        self.assertGreaterEqual(c["ties"]["phiVs"], c["Vu"])

    def test_load_reversal_and_no_automatic_reduction(self):
        c = rc.design("IfcBeam", [0.35, 0.6, 5], dict(tributary=2, eq_m=90, eq_v=-60, live=1))["current"]
        self.assertEqual(c["MuCase"], "5+")
        self.assertAlmostEqual(c["Vu"], 60 + 2.5 * (1.2 * 0.35 * 0.6 * 24 + 2))
        self.assertGreater(c["top"]["required"], 0)
        self.assertAlmostEqual(c["top"]["demand"], 90)

    def test_slab_candidate_rechecks_self_weight(self):
        r = rc.design("IfcSlab", [5, 0.12, 4], dict(cover=20, bar=12, live=3))
        self.assertTrue(r["current"]["issues"])
        c = r["proposal"]
        self.assertAlmostEqual(c["dimensions"][1], 0.2)
        self.assertAlmostEqual(c["loads"]["D"], 4.8)
        self.assertAlmostEqual(c["transverseMin"], 360)
        self.assertGreaterEqual(c["phiVc"], c["Vu"])

    def test_tied_column_pm_and_limits(self):
        r = rc.design(
            "IfcColumn", [0.5, 0.5, 3], dict(fixed=950, live=3, tributary=40, eq_m=80, eq_v=40, bar=20)
        )
        c = r["current"]
        self.assertAlmostEqual(
            c["phiPn"], 0.65 * 0.8 * (0.85 * 28 * (250000 - c["provided"]) + 420 * c["provided"]) / 1000
        )
        self.assertTrue(0.01 <= c["ratio"] <= 0.03)
        self.assertTrue(all(row["phiMn"] > abs(row["Mu"]) for row in c["cases"]))
        r = rc.design("IfcColumn", [0.5, 0.5, 3], dict(fixed=950, eq_m=700, bar=20))
        self.assertIn("Interacción P–M excedida", r["current"]["issues"])
        r = rc.design("IfcColumn", [0.3, 0.3, 4], dict(fixed=900, eq_n=2000))
        self.assertTrue(any("Tracción" in m for m in r["current"]["issues"]))
        self.assertTrue(any("Esbeltez" in m for m in r["current"]["issues"]))

    def test_footing_contact_shear_and_punching(self):
        c = rc.design(
            "IfcFooting",
            [2.5, 0.55, 2.5],
            dict(
                cover=75, bar=16, fixed=700, live=5, tributary=40, allowable=200, support_x=0.4, support_y=0.4
            ),
        )["current"]
        self.assertAlmostEqual(c["service"], 900 / 6.25 + 0.55 * 24)
        qu = (1.2 * 700 + 1.6 * 200) / 6.25
        self.assertAlmostEqual(c["ultimateNet"], qu)
        self.assertAlmostEqual(c["punch"], qu * (6.25 - (0.4 + 0.451) ** 2))
        self.assertAlmostEqual(c["phiPunch"], 0.75 * 0.33 * math.sqrt(28) * 4 * 851 * 451 / 1000)
        self.assertAlmostEqual(c["x"]["Mu"], qu * 1.05**2 / 2)
        self.assertAlmostEqual(c["x"]["Vu"], qu * (1.05 - 0.451))
        self.assertEqual(c["issues"], [])

    def test_unsupported_inputs_fail_closed(self):
        for kind, params in [
            ("IfcBeam", dict(tributary=0)),
            ("IfcSlab", dict(dead=float("nan"))),
            ("IfcColumn", dict(fixed=100, ratio=0.04)),
            ("IfcFooting", dict(fixed=300, cover=75)),
            ("IfcFooting", dict(fixed=300, allowable=100, cover=75, eq_m=10)),
        ]:
            with self.assertRaises(ValueError):
                rc.design(kind, [0.3, 0.4, 5], params)


class ModalTest(unittest.TestCase):
    def test_one_story_equilibrium(self):
        x = nec.seismic([dict(FLOOR, kx=100000)], SITE)["directions"]["x"]
        m = x["modal"]
        self.assertAlmostEqual(m["modes"][0]["period"], 2 * math.pi * math.sqrt(1000 / 9.80665 / 100000))
        self.assertAlmostEqual(m["participation"], 1.0)
        self.assertAlmostEqual(m["elasticBase"], 1190.4)
        self.assertAlmostEqual(m["base"], x["base"])
        self.assertAlmostEqual(m["drifts"][0], x["rows"][0]["drift"])
        self.assertNotIn(
            "modal", nec.seismic([dict(FLOOR, kx=100000)], dict(SITE, sax=1.5))["directions"]["x"]
        )

    def test_two_story_eigenvalues_and_short_period_branch(self):
        floors = [dict(FLOOR, kx=200000, height=h) for h in (3, 6)]
        m = nec.seismic(floors, SITE)["directions"]["x"]["modal"]
        self.assertAlmostEqual(m["modes"][0]["massRatio"], 0.5 + 1 / math.sqrt(5))
        for i, root in enumerate(((3 - math.sqrt(5)) / 2, (3 + math.sqrt(5)) / 2)):
            self.assertAlmostEqual(m["modes"][i]["period"], 2 * math.pi / math.sqrt(200 * 9.80665 * root))
        second = m["modes"][1]
        self.assertAlmostEqual(
            second["Sa"], 0.4 * 1.2 * (1 + 1.48 * second["period"] / (0.1 * 1.28 * 1.19 / 1.2))
        )
        self.assertAlmostEqual(m["participation"], 1.0)

    def test_irregular_dynamic_minimum(self):
        x = nec.seismic([dict(FLOOR, kx=1000)], dict(SITE, irregular=True))["directions"]["x"]
        self.assertAlmostEqual(x["modal"]["base"], 0.85 * x["base"])
        self.assertGreater(x["modal"]["adjustment"], 1)


class ReportTest(unittest.TestCase):
    def test_escape_imported_labels_and_partial_results(self):
        report = import_module("structure_addon.structural_report")
        beam = rc.design("IfcBeam", [0.25, 0.11, 4], dict(tributary=3))
        html = report.render(
            dict(
                members=[dict(name="<script>alert(1)</script>", output=beam)],
                basis=nec.BASIS,
                scope="",
                building=None,
            )
        )
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("Alternativa preliminar", html)
