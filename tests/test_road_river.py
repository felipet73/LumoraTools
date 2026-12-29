import importlib
import unittest
from types import SimpleNamespace

import numpy as np
from test_road_project import project

river = importlib.import_module(project.__package__ + ".road_river")
solver = importlib.import_module(project.__package__ + ".road_inertia")
mesh = importlib.import_module(project.__package__ + ".road_runoff_mesh")


class RiverTests(unittest.TestCase):
    def setUp(self):
        self.r = dict(
            along=5,
            across=6,
            span=6.0,
            piers=0.0,
            beam=0.4,
            tail=0,
            bridge=True,
            width=6.0,
            bend=0,
            depth=0,
            channelN=0.035,
            bankN=0.06,
        )
        self.bed = np.zeros((10, 12))
        self.rough = self.bed + 0.035

    def run_reach(self, flow=6.0, deck=2.0):
        source = [[0, 0, 0, 0, flow * (1 - abs((i + 0.5) / 12 - 1))] for i in range(24)]
        return solver.solve(self.bed, self.rough, 1.0, deck, self.r, source, 3.0)

    def test_dry_and_unobstructed(self):
        dry = self.run_reach(0)
        self.assertFalse(dry["reached"])
        self.assertFalse(dry["wet"])
        self.r["bridge"] = False
        data = self.run_reach()
        self.assertEqual(data["overtopped"], 0)
        self.assertGreater(data["outflow"], 0)
        self.assertAlmostEqual(data["inflow"], 216)
        self.assertAlmostEqual(data["inflow"], data["outflow"] + data["storage"])
        # Symmetry across the channel tests both lateral flux directions.
        cells = {(i, j): d for i, j, z, d in data["wet"]}
        for (i, j), d in cells.items():
            self.assertAlmostEqual(d, cells[i, 11 - j])
        self.assertTrue(all(a[5] >= 0 and a[6] >= 0 for a in data["series"]))

    def test_backwater_and_finite_bypass(self):
        base = self.run_reach()
        self.r["piers"] = 4
        restricted = self.run_reach()
        self.assertGreater(restricted["stage"], base["stage"])
        self.r["tail"] = 0.5
        flood = self.run_reach(12.0, 0.8)
        self.assertGreater(flood["overtopped"], 0)
        self.assertAlmostEqual(flood["inflow"], flood["outflow"] + flood["storage"])
        with self.assertRaises(ValueError):
            self.run_reach(2.0, 0.2)

    def test_oriented_grid_on_survey_and_missing_cells(self):
        grid = SimpleNamespace(
            z={(i, j): 0.1 * i + 0.2 * j for i in range(20) for j in range(20)}, step=1, x=0, y=0
        )
        z, n = river.terrain(grid, [10, 10, 3], [0, 1], self.r)
        self.assertAlmostEqual(z[1, 0] - z[0, 0], 0.2)
        self.assertAlmostEqual(z[0, 1] - z[0, 0], -0.1)
        self.assertAlmostEqual(n[4, 6], 0.035)
        self.assertAlmostEqual(n[4, 0], 0.06)
        with self.assertRaises(ValueError):
            river.terrain(grid, [0, 0, 3], [0, 1], self.r)

    def test_design_envelope_and_local_closure(self):
        events = [
            dict(period=10, design=True, blockage=20, peak=1),
            dict(period=50, design=True, blockage=60, pk=8, peak=2),
            dict(period=50, design=False, blockage=100, pk=9, peak=2),
        ]
        w = dict(
            hydro=dict(
                idf=[dict(period=p, minutes=t, rain=i) for p, i in [(10, 90), (50, 180)] for t in [5, 20]]
            ),
            network=dict(minutes=1, reserve=1, river=dict(cases=events, receivers=[8, 9], roadMinutes=10)),
            blockage=10,
            crossings=[dict(pk=k, duration=10, runoff=1, gutter=False, reverse=False) for k in [8, 9]],
        )
        self.assertEqual(river.design_rain(w, 10, 40), 180)
        self.assertEqual(river.design_rain(w, 10, 210), 210)
        self.assertEqual([river.blockage(w, x) for x in w["crossings"]], [60, 20])
        works = dict(
            network=dict(road=1, channels=[dict(start=0, end=1, side=0, capacity=2, local=1)]),
            culverts=[
                dict(pk=k, outfall=dict(rated=1, downpipe=None), hydrology=dict(area=2)) for k in [8, 9]
            ],
        )
        inlets, series = river.hydrographs(w, works, events[2], 180)
        self.assertEqual(inlets[1]["capacity"], 0)
        self.assertAlmostEqual(inlets[1]["spill"], 30)
        self.assertAlmostEqual(inlets[0]["spill"], 0)
        for total, passed, lost, received, external in series:
            self.assertAlmostEqual(total, passed + lost + received)

    def test_selected_mesh_in_local_frame(self):
        r = dict(
            self.r,
            step=2,
            center=[4, 5, 10],
            axis=[0, 1],
            selected=1,
            cases=[{}, dict(period=25, wet=[[5, 6, 1, 0.25]])],
        )
        deck, water = mesh.river(r)
        self.assertAlmostEqual(deck[-1]["soffit"], 9.6)
        self.assertEqual(water[1][0][0], (4, 5, 1.25))
        self.assertEqual(water[1][0][2], (2, 7, 1.25))
        self.assertEqual(water[-1]["period"], 25)
