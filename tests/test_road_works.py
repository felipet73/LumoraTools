import copy
import math
import unittest
import importlib
from test_road_project import project, specification, FRAME

works = importlib.import_module(project.__package__ + ".road_works")


def options():
    return dict(
        manning=0.013,
        blockage=20,
        cover=0.6,
        barrels=3,
        headwalls=500,
        inletK=0.5,
        wallCost=220,
        drainCost=30,
        meshCost=45,
        drainedRu=0.08,
        shear=10,
        wallAbove=0,
        wallLimit=5,
        wallGamma=24,
        friction=0.65,
        surcharge=4,
        waterRatio=0.05,
        bearing=200,
        slide=1.5,
        turn=2,
        pipes=[dict(diameter=0.9, thickness=0.08, rate=240), dict(diameter=1.2, thickness=0.1, rate=375)],
        crossings=[
            dict(
                pk=28,
                area=4,
                rain=120,
                runoff=0.65,
                period=25,
                inlet=2500,
                outlet=2499.9,
                head=2,
                tail=0.1,
                reverse=False,
                gutter=True,
            )
        ],
    )


class RoadWorks(unittest.TestCase):
    def setUp(self):
        self.p = specification()
        self.w = options()
        self.p.update(works=self.w)
        self.x = self.w["crossings"][0]

    def size(self, network=()):
        site = project.prepare(self.p, (FRAME, network))
        return works.culvert(
            self.w,
            self.x,
            dict(datum=[[-4, 1, 0, 3], [0, 5, 0, 2], [4, 9, 0, 3]]),
            [(0, 0, 3), (10, 0, 3)],
            2500,
            0.12,
            6,
            site,
            self.p,
        )

    def test_cost_cover_and_gutter_once(self):
        item = self.size()
        self.assertEqual(item["diameter"], 0.9)
        self.assertEqual(item["count"], 1)
        self.assertAlmostEqual(item["cover"], 2.05 - 0.98)
        self.assertAlmostEqual(item["cost"], math.hypot(10, 0.1) * 240 + 500)
        self.assertAlmostEqual(item["flow"], 0.12 + 4 * 120 * 0.65 / 360)
        self.x.update(reverse=True)
        self.assertEqual(self.size()["path"][0][0], 10)
        self.w["cover"] = 1.2
        self.assertIsNone(self.size())

    def test_catalog_compares_multiple_barrels(self):
        self.x["area"] = 14
        self.w["pipes"][1]["rate"] = 5000
        item = self.size()
        self.assertGreater(item["count"], 1)
        self.assertGreaterEqual(item["capacity"], item["flow"])
        self.w["barrels"] = 1
        self.assertIsNone(self.size())  # A single pipe exceeds headwater or capacity at 14 ha.
        self.x["area"] = 10
        self.assertEqual(self.size()["diameter"], 1.2)
        self.x["tail"] = 2
        self.assertIsNone(self.size())

    def test_rejects_duplicate_crossing_and_adverse_grade(self):
        self.w["crossings"].append(copy.deepcopy(self.x))
        with self.assertRaises(ValueError):
            works.validate(self.w)
        self.w["crossings"].pop()
        self.x["outlet"] = 2501
        with self.assertRaises(ValueError):
            works.validate(self.w)

    def test_utility_crossing_at_depth(self):
        line = dict(a=(5, -2, 0.3), b=(5, 2, 0.3), id="NETWORK/P", radius=0.1)
        self.assertEqual(self.size([line])["conflicts"], ["NETWORK/P"])
        self.p["avoid"] = True
        self.assertIsNone(self.size([line]))
        line.update(a=(5, -2, -6), b=(5, 2, -6))
        self.assertIsNotNone(self.size([line]))

    def test_gravity_wall_and_capacity(self):
        item = works.gravity(self.p, self.w, 2, 0)
        self.assertGreaterEqual(item["sliding"], self.w["slide"])
        self.assertGreaterEqual(item["overturn"], self.w["turn"])
        self.assertLessEqual(item["pressure"], self.w["bearing"])
        self.w["bearing"] = 5
        self.assertIsNone(works.gravity(self.p, self.w, 2, 0))

    def test_treatment_respects_space_and_does_not_charge_safe_face(self):
        span = dict(
            points=[(1.5, 2)], length=10, width=3, area=36, path=[(0, 0, 0), (10, 0, 0)], signs={True}
        )
        self.assertEqual(works.treatment(self.p, self.w, span), {})
        self.w["wallAbove"] = 1.8
        choice = works.treatment(self.p, self.w, span)
        self.assertEqual(choice["kind"], "wall")
        self.assertAlmostEqual(choice["cost"], choice["base"] * 2 * 10 * 220)
        span["width"] = 0.1
        self.assertIsNone(works.treatment(self.p, self.w, span))
        self.w["wallAbove"] = 0
        self.p.update(cohesion=8, ru=0.4)
        self.assertEqual(works.treatment(self.p, self.w, span)["kind"], "drain")
        self.w["drainCost"] = 0
        self.assertEqual(works.treatment(self.p, self.w, span)["kind"], "mesh")
        self.w["meshCost"] = 0
        self.assertIsNone(works.treatment(self.p, self.w, span))
