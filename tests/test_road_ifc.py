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
        self.assertEqual(json.loads(unquote(roads.encode(result))), result)

    def test_assembly_and_hoop(self):
        v = [(0, 0, 0), (0, 0, 2), (0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 0, 0)]
        pts, faces, weight = roads.bars(v, [(0, 1), (2, 3), (3, 4), (4, 5)], 20, True)
        self.assertEqual(len(pts), 64)
        self.assertEqual(len(faces), 112)
        self.assertAlmostEqual(weight, 7850 * pi * (0.01**2 * 2 + 0.005**2 * (2 + 2**0.5)))
