import unittest
import importlib
import math
from types import SimpleNamespace
from test_road_project import project
from test_road_works import options, works

drain = importlib.import_module(project.__package__ + ".road_drainage")
storm = importlib.import_module(project.__package__ + ".road_storm")
mesh = importlib.import_module(project.__package__ + ".road_runoff_mesh")


class DrainageTests(unittest.TestCase):
    def test_riprap_hec14_table_10_1(self):
        d = drain.riprap(1.5, 2.33, 0.5)
        self.assertAlmostEqual(d, 0.13, delta=0.005)
        self.assertEqual(next(s for s in drain.ROCK if s[0] >= d), (0.15, 4, 3.3))
        self.assertAlmostEqual(d, drain.riprap(1.5, 2.33, 0))
        self.assertAlmostEqual(d / 2.5, drain.riprap(1.5, 2.33, 4))

    def test_feed_reaches_each_crossing_once(self):
        def edge(a, b, q):
            return dict(start=a, end=b, local=q, path=[[a, 0, 1], [b, 0, 0]], capacity=0.8, side=0)

        rows = [edge(0, 1, 0.3), edge(1, 2, 0.5), edge(2, 3, 0.2), edge(4, 3, 0.4)]
        flows, spill = drain.route(rows, {(0, 1), (0, 3)})
        self.assertEqual(spill, [])
        self.assertAlmostEqual(flows[0, 1], 0.3)
        self.assertAlmostEqual(flows[0, 3], 1.1)
        self.assertAlmostEqual(rows[2]["flow"], 0.7)
        # A collector interrupts the chain, even when overloaded.
        flows, spill = drain.route(rows, {(0, 1), (0, 3)}, 2, True)
        self.assertAlmostEqual(sum(flows.values()) + sum(v for _, v in spill), 2.8)
        self.assertAlmostEqual(rows[2]["flow"], 0.7)

    def test_chute_requires_positive_available_energy(self):
        cfg = {"dropRate": 100}
        self.assertIsNone(drain.feeder(cfg, options(), 0.2, [1, 0, 1], [3, 0, 0], 1.1, 4))
        pipe = drain.feeder(cfg, options(), 0.2, [1, 0, 3], [3, 0, 0], 0.8, 4)
        self.assertGreaterEqual(pipe["capacity"], 0.2)
        self.assertAlmostEqual(pipe["cost"], 100 * pipe["diameter"] * math.sqrt(13))

    def test_storage_no_crossing_nodata_and_outside_tin(self):
        grid = SimpleNamespace(x=0, y=0, step=1, z={(0, 0): 2, (1, 0): 2, (3, 0): 0}, boundary={(0, 0)})
        f = storm.spread(grid, [[([0.2, 0.2], 2), ([10, 2], 0.5)], []], 2)
        self.assertAlmostEqual(f["storage"], 4)
        self.assertAlmostEqual(f["unmapped"], 1)
        self.assertTrue(f["edge"])
        self.assertEqual(f["area"], 2)
        self.assertFalse(any(c[0] == 3 for c in f["wet"]))
        self.assertEqual(storm.spread(grid, [[]], 2)["wet"], [])

    def test_rock_frustum_matches_cost_quantity(self):
        v, faces = mesh.apron((0, 0, 2), (1, 0, 1), 2, 6, 4.5, 8.5, 0.1, 0.5)
        self.assertEqual(len(faces), 6)
        self.assertAlmostEqual(
            (v[1][1] - v[0][1] + v[2][1] - v[3][1]) / 2 * (v[2][0] - v[1][0]) * (v[0][2] - v[4][2]), 19.5
        )

    def test_requires_hydrology_and_consistent_event(self):
        w = options()
        w["network"] = dict(
            reserve=2,
            storm=1,
            minutes=40,
            freeboard=0.1,
            scales=3,
            dropRate=400,
            slabRate=200,
            rockRate=50,
            slab=0.15,
            trigger=2,
        )
        with self.assertRaises(ValueError):
            works.validate(w)
        w["hydro"] = dict(
            source="Test",
            grid=5,
            snap=5,
            footRate=120,
            headWidth=0.25,
            drainDiameter=0.2,
            idf=[dict(period=25, minutes=10, rain=150), dict(period=25, minutes=30, rain=120)],
        )
        w["crossings"][0].update(auto=True, granular=False, duration=20, peak=30, drop=0.1)
        with self.assertRaises(ValueError):
            works.validate(w)
        w["network"]["storm"] = 3
        works.validate(w)
