import copy
import importlib
import math
import unittest

from test_road_roll import corridor, roll, grade, nevi, road, settings

axis = importlib.import_module(roll.__package__ + ".road_axis")


class DesignAxis(unittest.TestCase):
    def setUp(self):
        self.c = settings()
        g = self.c["grade"]
        g["soils"] *= 2
        g.update(hours=1000, locked=[1, 2, 3])
        self.c["links"] = [
            dict(l, name=l["kind"] + str(i), at=i, to=i, capacity=10000)
            for i in range(4)
            for l in self.c["links"][:2]
        ]
        self.v = g["nevi"]
        self.trailer = dict(kind="semi", base=8, width=2.6, nose=1.2, tail=3, hitch=-0.2, joint=45)
        self.truck = dict(
            roadClass="C2",
            width=2.6,
            base=4,
            nose=1.5,
            tail=0.8,
            trailer=self.trailer,
            margin=0.15,
            steer=35,
            minimum=0,
        )
        self.v.update(
            speed=50,
            roll=dict(
                zone="plain",
                lanes=2,
                crown=2,
                minRun=0,
                ice=False,
                truck=self.truck,
                alignment=dict(jerk=0.5, step=5, shift=4),
            ),
        )
        self.src = corridor(((60, 0), (90, 180), (90, 180), (60, 0)))
        self.tin = road.terrain(
            [(x, y, 1.7) for x, y in ((-300, -20), (300, -20), (300, 340), (-300, 340))],
            [(0, 1, 2), (0, 2, 3)],
        )

    def test_fixed_stations_and_tangent_closure(self):
        for side in (1, -1):
            src = corridor(((60, 0), (90, 180 * side), (90, 180 * side), (60, 0)))
            before = copy.deepcopy(src)
            for i in range(5):
                layout, curves = axis.layout(src, self.v, i)
                c = curves[0]
                self.assertEqual(c["side"], side)
                self.assertAlmostEqual(c["spiralIn"], 55 + 5 * i)
                self.assertAlmostEqual((c["pt"] - c["ts"]) / c["radius"], 1)
                self.assertLess(math.dist(axis.pose(layout, 300), roll.frame(src[-1])), 1e-6)
                self.assertTrue(0 < layout["shift"] <= 4)
            self.assertEqual(src, before)

    def test_conflicting_constraints_and_invalid_vehicle(self):
        self.v["roll"]["alignment"]["shift"] = 0.02
        self.assertIsNone(axis.layout(self.src, self.v, 0))
        self.trailer["kind"] = "drawbar"
        with self.assertRaises(ValueError):
            nevi.validate(self.c["grade"])
        self.trailer["hitch"] = 1
        self.v["roll"]["alignment"]["jerk"] = 0
        with self.assertRaises(ValueError):
            nevi.validate(self.c["grade"])
        with self.assertRaises(ValueError):
            axis.layout(self.src, self.v, -1)

    def test_articulation_lag_and_limit_in_both_directions(self):
        self.v["roll"].pop("alignment")
        self.trailer.update(kind="drawbar", hitch=1, joint=5, base=11)
        src = corridor(((110, 0), (65, 100), (65, 100), (110, 0)))
        r = dict(issues=[], warnings=[])
        roll.plan(src, self.v, r)
        self.assertIn("TRUCK_JOINT", r["issues"])
        for path in r["roll"]["sweeps"]:
            self.assertGreater(path["joint"], 5)
            self.assertEqual(len(path["rearFootprint"]), 4)
            self.assertEqual(len(path["track"]), len(path["rearTrack"]))
            start, axle = path["track"][0], path["rearTrack"][0]
            self.assertAlmostEqual(math.dist(start[3:], axle[1:3]), 16, places=5)
            self.assertEqual(axle[3], 0)

    def test_rank_cost_only_after_feasibility_and_replay(self):
        rows = road.quantities(self.src, self.tin)["intervals"]
        result = grade.optimise(self.src, self.tin, self.c, 0, rows)
        options = result["grade"]["alignment"]
        self.assertTrue(result["complete"])
        self.assertEqual(result["cost"], min(x["cost"] for x in options["choices"] if x["complete"]))
        self.assertEqual(
            [(x["start"], x["end"]) for x in result["parts"]], [(x["start"], x["end"]) for x in rows]
        )
        report = result["grade"]["nevi"]["roll"]
        self.assertEqual(report["alignment"]["option"], options["selected"])
        changed = copy.deepcopy(report)
        changed["sweeps"][0]["rearTrack"][2][2] += 0.02
        with self.assertRaises(ValueError):
            roll.verify(changed, report)

    def test_multiple_curves_both_directions(self):
        src = corridor(((70, 0), (160, 180), (160, 0), (160, -180), (70, 0)))
        controls, curves = axis.layout(src, self.v, 0)
        self.assertEqual([c["side"] for c in curves], [1, -1])
        self.assertLess(math.dist(axis.pose(controls, 620), roll.frame(src[-1])), 1e-5)
