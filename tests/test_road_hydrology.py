import importlib
import unittest
import math
from test_road_project import project

hyd = importlib.import_module(project.__package__ + ".road_hydrology")
bodies = importlib.import_module(project.__package__ + ".road_bodies")


class HydrologyTests(unittest.TestCase):
    def test_plane_and_limit(self):
        tin = hyd.geo.terrain([(0, 0, 5), (5, 0, 0), (5, 5, 0), (0, 5, 5)], [(0, 1, 2), (0, 2, 3)])
        grid = hyd.Watershed(tin, 1)
        self.assertIsNone(grid.basin((-5, -5), 2))
        b = grid.basin((3.5, 2.5), 1)
        self.assertEqual(b["pour"], [4, 2])
        self.assertTrue(b["edge"])
        self.assertEqual(b["cells"], 5)
        self.assertAlmostEqual(b["area"], 0.0005)
        self.assertEqual(sum(i * l - j * k for i, j, k, l in b["outline"]), 10)
        self.assertEqual(grid.basin((3.5, 2.5), 0)["cells"], 4)
        with self.assertRaises(ValueError):
            hyd.Watershed(tin, 0.01)

    def test_float_precision_does_not_redirect_flow(self):
        def basin(epsilon):
            tin = hyd.geo.terrain(
                [(0, 0, 0.020 + epsilon), (5, 0, 0.005), (5, 5, 0.005), (0, 5, 0.020 + epsilon)],
                [(0, 1, 2), (0, 2, 3)],
            )
            return hyd.Watershed(tin, 1).basin((4.5, 2.5), 0)

        self.assertEqual(basin(-1e-8), basin(1e-8))

    def test_closed_pit(self):
        tin = hyd.geo.terrain(
            [(0, 0, 2), (5, 0, 2), (5, 5, 2), (0, 5, 2), (2.5, 2.5, 0)],
            [(i, (i + 1) % 4, 4) for i in range(4)],
        )
        grid = hyd.Watershed(tin, 1)
        self.assertAlmostEqual(grid.basin((2.5, 2.5), 0)["fill"], 1.6)
        self.assertEqual(sum(grid.acc[p] for p in grid.boundary), 25)

    def test_idf(self):
        rows = [dict(period=10, minutes=20, rain=60), dict(period=10, minutes=5, rain=135)]
        self.assertAlmostEqual(hyd.intensity(rows, 10, 10), 90)
        for period, t in ((11, 10), (10, 21), (10, 4)):
            with self.assertRaises(ValueError):
                hyd.intensity(rows, period, t)

    def test_control(self):
        for q, regime in ((0.5, "free"), (math.pi / 2, "transition"), (2, "submerged")):
            r = hyd.control(1, q, 0.02, 12, 0.013, 0.5, 0)
            self.assertEqual(r["regime"], regime)
            self.assertEqual(r["control"], "inlet")
            high = hyd.control(1, q, 0.02, 12, 0.013, 0.5, 4)
            self.assertEqual(high["control"], "outlet")
            self.assertGreater(high["outletHead"], r["outletHead"])
            self.assertAlmostEqual(high["inletHead"], r["inletHead"])

    def test_hec14_si_example(self):
        x = dict(granular=True, drop=0.914, peak=30, d16=1, d84=1.87**2)
        r = hyd.scour(0.457, 0.764, 0.02, x)
        for key, expected in zip(("depth", "width", "length"), (1.14, 8.82, 7.06)):
            self.assertAlmostEqual(r[key], expected, delta=0.01)
        for change in (dict(granular=False), dict(drop=2)):
            self.assertIsNone(hyd.scour(0.457, 0.764, 0.02, {**x, **change}))

    def test_watertight_bore_and_headwalls(self):
        from collections import Counter

        shapes = list(bodies.line((0, 0, 5), (6, 8, 4), 0.5, 0.1, 0, 0.25, 1.5))
        self.assertEqual(len(shapes), 3)
        for v, f in shapes:
            edges = Counter(tuple(sorted([i, j])) for face in f for i, j in zip(face, face[1:] + face[:1]))
            self.assertEqual(set(edges.values()), {2})
        self.assertAlmostEqual(min(p[2] for p in shapes[2][0]), 4 - 0.75 - 1.5)
