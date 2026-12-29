import importlib
import unittest
from copy import deepcopy

from test_road_nevi import settings, grade, road, geo, root

sight = importlib.import_module(road.__package__ + ".road_sight")


def strip(start, end, z, kind):
    a, b, c, d = (start, -2, z), (end, -2, z), (end, 2, z), (start, 2, z)
    return [((a, b, c), kind), ((a, c, d), kind)]


def index(items):
    return road.Index([(road.bounds(tri), (tri, v)) for tri, v in items])


def terrain(start=0, end=100, z=3):
    return road.Index([(road.bounds(t), t) for t, _ in strip(start, end, z, "TIN")])


class Sight(unittest.TestCase):
    def setUp(self):
        self.lane = dict(spacing=5, lane=1, eye=1.08, target=0.6)
        self.sections = [dict(pk=x, top=[[-2, x, 2, 0], [2, x, -2, 0]]) for x in (0, 50, 100)]
        self.road = strip(0, 100, 0, "TOP")

    def test_cut_replaces_old_ground_and_tests_reverse_lane(self):
        r = sight.analyse(self.sections, self.road, terrain(), self.lane, 50)
        self.assertEqual(r["blocked"], 0)
        self.assertEqual(r["missing"], 0)
        self.assertEqual(len(r["rays"]), 40)
        self.assertEqual(r["partial"], 18)
        self.assertEqual(r["rays"][0]["a"], (0, -1, 1.08))
        self.assertEqual(r["rays"][20]["a"], (100, 1, 1.08))
        self.lane["lane"] = 2.01
        with self.assertRaises(ValueError):
            sight.analyse(self.sections, self.road, terrain(), self.lane, 50)

    def test_terrain_outside_platform_gap_and_side(self):
        a, b = (0, 0, 1), (100, 0, 1)
        project = strip(0, 20, 0, "TOP") + strip(70, 100, 0, "TOP")
        (t, kind), covered = sight.surface_hit(a, b, index(project), terrain())
        self.assertTrue(covered)
        self.assertAlmostEqual(t, 0.2)
        self.assertEqual(kind, "TIN")
        (_, kind), covered = sight.surface_hit(a, b, index(project), terrain(0, 35, 0))
        self.assertFalse(covered)
        self.assertEqual(kind, "")
        project += strip(20, 70, 2, "SIDE")
        (t, kind), _ = sight.surface_hit(a, b, index(project), terrain())
        self.assertEqual(kind, "SIDE")
        self.assertAlmostEqual(t, 0.2)

    def test_spatial_chord_across_horizontal_bend(self):
        sections = [self.sections[0], dict(pk=50, top=[[-2, 50, 10, 0], [2, 50, 6, 0]]), self.sections[2]]
        road_ends = strip(0, 5, 0, "TOP") + strip(95, 100, 0, "TOP")
        result = sight.analyse(sections, road_ends, terrain(), self.lane, 100)
        self.assertEqual(result["rays"][0]["obstacle"], "TIN")
        self.assertAlmostEqual(result["rays"][0]["hit"][0], 5)
        copied = deepcopy(result)
        copied["rays"][0]["hit"] = (0, 0, 0)
        with self.assertRaises(ValueError):
            sight.verify(copied, result)

    def test_optimisation_avoids_obstacle_and_keeps_costs(self):
        class Screen:
            stamp = "A"
            count = 1

            def cast(self, a, b):
                if a[0] < 785321.1 or not a[1] < 9978173.65 <= b[1]:
                    return None
                f = (9978173.65 - a[1]) / (b[1] - a[1])
                if road.lerp(a, b, f)[2] < 2811.20:
                    return f, "BIM"

        items = {p.key: p for p in geo.landxml((root / "Vial-R1.xml").read_bytes())[0]}
        src = items["CORRIDOR/C1"].civil["sections"]
        t = items["TIN/T1"]
        ground = road.terrain(t.points, t.faces)
        rows = road.quantities(src, ground)["intervals"]
        c = settings()
        c["grade"]["nevi"]["sight"] = self.lane
        base = grade.optimise(src, ground, c, 0, rows)
        other = grade.optimise(src, ground, c, 0, rows, Screen())
        self.assertTrue(base["complete"] and other["complete"])
        self.assertGreater(other["grade"]["profile"][1]["z"], base["grade"]["profile"][1]["z"])
        self.assertGreater(other["cost"], base["cost"])
        self.assertEqual(other["grade"]["nevi"]["sight"]["blocked"], 0)
        self.lane["eye"] = float("nan")
        with self.assertRaises(ValueError):
            grade.validate(c, 2)
