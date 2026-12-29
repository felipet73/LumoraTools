import copy
import importlib
import math
import unittest

from test_road_nevi import grade, nevi, road, settings

roll = importlib.import_module(road.__package__ + ".road_roll")


def corridor(parts=((50, 0), (50, 180), (50, 180), (50, 0)), slope=0.013):
    x = y = t = pk = 0
    src = []
    for length, radius in ((0, 0), *parts):
        if radius:
            new = t + length / radius
            x += radius * (math.cos(new) - math.cos(t))
            y += radius * (math.sin(new) - math.sin(t))
            t = new
        else:
            x -= length * math.sin(t)
            y += length * math.cos(t)
        pk += length
        s = dict(region="1/1", pk=pk)
        for key, dz in (("top", 0), ("datum", 0.4)):
            s[key] = [
                [o, x + o * math.cos(t), y + o * math.sin(t), pk * slope - 0.02 * abs(o) - dz]
                for o in (-3.65, 0, 3.65)
            ]
        src.append(s)
    return src


class Banking(unittest.TestCase):
    def setUp(self):
        self.g = settings()["grade"]
        self.g["soils"] *= 2
        self.v = self.g["nevi"]
        self.v["roll"] = dict(lanes=2, zone="plain", crown=2, minRun=0, ice=False)
        self.tin = road.terrain(
            [(x, y, 1.3) for x, y in ((-120, -20), (120, -20), (120, 230), (-120, 230))],
            [(0, 1, 2), (0, 2, 3)],
        )

    def result(self, s):
        z = list(map(grade.centre, s))
        r = nevi.vertical([p["pk"] for p in s], z, self.g)
        moved = nevi.sections(s, z, r, self.v)
        roll.drainage(moved, r, self.v, 0)
        return r

    def test_rotation_and_replay(self):
        for sign in (1, -1):
            src = corridor(((50, 0), (50, 180 * sign), (50, 180 * sign), (50, 0)))
            before = copy.deepcopy(src)
            rows = road.quantities(src, self.tin)["intervals"]
            out, r, moved = nevi.analyse(src, self.tin, [0] * 5, self.g, rows, 0, True)
            self.assertEqual(src, before)
            self.assertFalse(r["issues"])
            a = r["roll"]
            c = a["curves"][0]
            self.assertAlmostEqual(c["radius"], 180)
            self.assertEqual((c["begin"], c["zeroIn"], c["run"], c["end"]), (1, 15, 35, 199))
            self.assertAlmostEqual(c["f"], 1600 / (127 * 180) - 0.05)
            self.assertEqual(roll.slopes(a, 50), (-5 * sign, 5 * sign))
            self.assertEqual(roll.slopes(a, 0), (-2, -2))
            self.assertAlmostEqual(roll.slopes(a, 15)[int(sign > 0)], 0)
            self.assertAlmostEqual(roll.slopes(a, 185)[int(sign > 0)], 0)
            self.assertNotAlmostEqual(sum(p["cut"] for p in rows), sum(p["cut"] for p in out))
            for s in moved:
                self.assertAlmostEqual(grade.centre(s), s["pk"] * 0.013)
                for top, base in zip(s["top"], s["datum"]):
                    self.assertAlmostEqual(top[-1] - base[-1], 0.4)
            stale = copy.deepcopy(a)
            roll.verify(stale, a)
            stale["stations"][0][2] = 5
            with self.assertRaises(ValueError):
                roll.verify(stale, a)

    def test_near_zero_daylight_fill_stays_positive(self):
        fill = road._positive(3, [-1, 1e-14, 2e-14])
        self.assertAlmostEqual(fill / 1e-28, 7, places=10)
        self.assertAlmostEqual(road._positive(3, [-1, 1, 2]), 2 + 1 / 6)

    def test_diagnostics(self):
        self.assertIn("ROLL_DRAIN", self.result(corridor(slope=0))["issues"])
        self.assertIn(
            "ROLL_OVERLAP",
            self.result(corridor(((50, 0), (50, 180), (60, 0), (50, -180), (50, 0))))["issues"],
        )
        s = corridor()
        for k in ("top", "datum"):
            for p in s[2][k]:
                p[1] += 0.2
        self.assertIn("ROLL_AXIS", self.result(s)["issues"])
        self.v["speed"] = 90
        bad = self.result(corridor())
        self.assertTrue({"ROLL_RADIUS", "ROLL_LENGTH"} <= set(bad["issues"]))
        self.assertFalse(bad["roll"]["applied"])
        self.v["speed"] = 40
        self.v["roll"]["ice"] = True
        self.assertIn("ROLL_ICE", self.result(corridor(slope=0.09))["issues"])

    def test_tables_and_limits(self):
        nevi.validate(self.g)
        for zone, cap in roll.CAP.items():
            self.v["roll"].update(zone=zone)
            for speed in range(40, 91, 10):
                self.v["speed"] = speed
                for radius in roll.TABLE["radius"]:
                    c = roll.design(radius, self.v, 3.65)
                    self.assertLessEqual(abs(c["e"]), cap)
                    if radius >= c["minimum"]:
                        self.assertLessEqual(abs(c["f"]), c["limit"])
        self.v["speed"] = 80
        self.v["roll"].update(zone="suburban", lanes=4)
        self.assertEqual(roll.design(300, self.v, 7.3)["run"], 120)
        self.v["speed"] = 30
        with self.assertRaises(ValueError):
            nevi.validate(self.g)

    def test_crown_between_vertices(self):
        s = corridor()
        for q in s:
            for key in ("top", "datum"):
                q[key].pop(1)
        self.assertTrue(self.result(s)["roll"]["applied"])
