import importlib
import unittest

from test_road_grade import road, grade, config
from test_civil_geometry import geo, root

nevi = importlib.import_module(road.__package__ + ".road_nevi")


def settings():
    c = config()
    for link in c["links"]:
        link.update(to=1, capacity=1000)
    g = c["grade"]
    g.update(
        nevi=dict(
            speed=40,
            terrain=0,
            friction=0.35,
            rain=80,
            basin=1,
            runoff=0.7,
            ditchGrade=1,
            roughness=0.03,
            bottom=0.4,
            water=0.4,
            bank=1,
            capture=2,
            outlets=[],
        ),
        hours=80,
        slope=8,
        change=10,
    )
    for s in g["soils"]:
        s.update(
            cutHV=1.5,
            fillHV=2,
            reach=10,
            layer=0.6,
            depth=3,
            fillLimit=4,
            deepName="Roca",
            deepReuse=30,
            deepDig=10,
        )
    return c


class Road(unittest.TestCase):
    def setUp(self):
        self.c = settings()
        self.g = self.c["grade"]
        self.v = self.g["nevi"]

    def test_sag_outfall_and_sight(self):
        def run():
            return nevi.vertical([0, 50, 100], [1, 0, 1], self.g)

        r = run()
        self.assertEqual(r["issues"], ["OUTLET"])
        c = r["curves"][0]
        self.assertAlmostEqual(c["length"], 36)
        self.assertAlmostEqual(c["low"], 50)
        self.assertAlmostEqual(nevi.at(c, 0, 50), 0.18)
        self.assertAlmostEqual(nevi.at(c, 0, 68), 0.36)
        self.assertGreaterEqual(c["visible"], r["required"])
        self.v["outlets"] = [49]
        self.assertFalse(run()["issues"])
        self.v["rain"] = 300
        self.assertIn("FLOW", run()["issues"])
        self.v["speed"] = 90
        self.assertIn("OVERLAP", run()["issues"])
        self.v["speed"] = 45
        with self.assertRaises(ValueError):
            grade.validate(self.c, 2)

    def test_grade_low_friction_and_locked(self):
        self.g["locked"] = [1]
        r = nevi.vertical([0, 250, 500], [0, 23, 21], self.g)
        self.assertIn("GRADE", r["issues"])
        self.assertIn("LOCK", r["issues"])
        self.assertGreater(r["required"], 50)
        self.v["friction"] = 0.1
        self.assertIn("STOP", nevi.vertical([0, 50, 100], [0, 6, 6], self.g)["issues"])

    def test_strata_and_side_volumes(self):
        items = {p.key: p for p in geo.landxml((root / "Vial-R1.xml").read_bytes())[0]}
        s = items["CORRIDOR/C1"].civil["sections"]
        t = items["TIN/T1"]
        ground = road.terrain(t.points, t.faces)
        rows = road.quantities(s, ground)["intervals"]
        plan = grade.optimise(s, ground, self.c, 0, rows)
        r = plan["grade"]["nevi"]
        self.assertTrue(plan["complete"])
        self.assertAlmostEqual(plan["cost"], 1903.04, 2)
        self.assertAlmostEqual(r["curves"][0]["length"], 29.64)
        self.assertAlmostEqual(dict(r["samples"])[1050], 2811.35 - 7.8 * 29.64 / 800)
        self.assertGreater(len(r["samples"]), 8)
        self.assertAlmostEqual(r["flow"], 0.7 * 80 / 360)
        for p in plan["parts"]:
            self.assertTrue(0 < p["deep"] < p["cut"])
            self.assertGreater(p["sideCut"], 0)
            self.assertGreater(p["sideFill"], 0)
            self.assertAlmostEqual(p["usable"] + p["rejected"], p["cut"], 3)
        self.g["soils"][0].update(depth=0.2, fillLimit=0.1)
        other = grade.optimise(s, ground, self.c, 0, rows)
        self.assertFalse(other["complete"])
        self.assertTrue({"DEPTH", "FILL"} <= set(other["grade"]["nevi"]["issues"]))
        self.g["soils"][0]["reach"] = 0.1
        self.assertIn("DAYLIGHT", nevi.analyse(s, ground, [0] * 3, self.g, rows, 0)[1]["issues"])

    def test_horizontal_layer_exact_integral(self):
        tri = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        tin = road.terrain([(x, y, 2) for x, y, z in tri], [(0, 1, 2)])
        self.assertEqual(nevi.integrate(tri, tin, 0.5), (1, 0, 0.75, 2, 0))
