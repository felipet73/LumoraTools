import importlib
import unittest
import json
from math import pi
from urllib.parse import unquote
from test_road_project import project

roads = importlib.import_module(project.__package__ + ".road_ifc")


class RoadLedgerTests(unittest.TestCase):
    def test_material_and_regions(self):
        def section(x, region):
            return dict(
                top=[[-2, x, -2, 1], [2, x, 2, 1]],
                datum=[[-2, x, -2, 0], [2, x, 2, 0]],
                pk=x,
                region=region,
                layers={"base": dict(area=4, code="Base")},
            )

        result = roads.corridor([section(50, "A"), section(70, "A"), section(100, "B")], 500)
        self.assertEqual(result["intervals"][0]["quantities"], [["Base", 80]])
        self.assertEqual(sum(len(x["quantities"]) for x in result["intervals"]), 1)
        self.assertEqual(result["profiles"][0]["top"][0], [-2, 501])
        self.assertEqual(result["profiles"][0]["ribbon"][0], [50, -2, 1])
        self.assertEqual(result["profiles"][1]["ribbon"][-1], [70, 2, 1])
        self.assertEqual(json.loads(unquote(roads.encode(result))), result)

    def test_pipe_uses_three_dimensional_chainage_and_separate_crossing(self):
        path = [(0, 0, 0), (3, 0, -4), (3, 12, -4)]
        length, axis = roads.pipe_axis(path, 0.6, 1555)
        self.assertEqual(length, 17)
        self.assertEqual(axis["diameterMm"], 600)
        self.assertEqual(axis["crossingPk"], 1555)
        bodies = importlib.import_module(project.__package__ + ".road_bodies")
        rings = [bodies.sleeve(a, b, 0.3, 0.35)[0] for a, b in zip(path, path[1:])]
        recovered, diameter = roads.sleeve_axis(rings[0] + rings[1])
        self.assertAlmostEqual(diameter, 0.7)
        self.assertAlmostEqual(roads.pipe_axis(recovered, diameter)[0], 17)
        with self.assertRaises(ValueError):
            roads.sleeve_axis(rings[0] + rings[0])
        with self.assertRaises(ValueError):
            roads.pipe_axis([(0, 0, 0)], 0.4)

    def test_assembly_and_hoop(self):
        v = [(0, 0, 0), (0, 0, 2), (0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 0, 0)]
        pts, faces, weight = roads.bars(v, [(0, 1), (2, 3), (3, 4), (4, 5)], 20, True)
        self.assertEqual(len(pts), 64)
        self.assertEqual(len(faces), 112)
        self.assertAlmostEqual(weight, 7850 * pi * (0.01**2 * 2 + 0.005**2 * (2 + 2**0.5)))

    def test_ditch_uses_station_order_and_actual_panel_surface(self):
        network = importlib.import_module(project.__package__ + ".road_runoff_mesh").network
        # The flow is reversed upstream. Segment lengths in the model differ from the PK spacing.
        channels = [
            dict(side=0, start=1010, end=1000, path=[(12, 0, 0), (0, 0, 0)]),
            dict(side=0, start=1010, end=1020, path=[(12, 0, 0), (20, 0, 0)]),
        ]
        for bottom in (0, 1):
            _, (v, faces), _, info = next(
                network([], dict(channels=channels, height=0.5, bottom=bottom, bank=1))
            )
            stations = info["estacionesCuneta"]
            self.assertEqual(stations, [1000, 1010, 1020])
            size = len(v) // len(stations)
            markers = [roads.ribbon(v[i:i + size]) for i in range(0, len(v), size)]
            self.assertEqual([m[0][0] for m in markers], [0, 12, 20])
            triangles = [t for a, b, c, d in faces for t in ((a, b, c), (c, d, a))]
            intervals = roads.ditch_panels(v, triangles, stations)
            for i, (a, b, area) in enumerate(intervals):
                self.assertEqual((a, b), (stations[i], stations[i + 1]))
                self.assertAlmostEqual(area, (12 if i == 0 else 8) * (bottom + 2**0.5), places=4)
            for invalid in (stations[::-1], [1, 1, 2], [1, 2]):
                with self.assertRaises(ValueError):
                    roads.ditch_panels(v, triangles, invalid)
            with self.assertRaises(ValueError):
                roads.ditch_panels(v, triangles[:-1], stations)
