import importlib
import math
import unittest
from test_road_roll import corridor, roll, grade, nevi, settings

widen = importlib.import_module(roll.__package__ + ".road_widen")


def alignment(side=1, length=55, radius=180):
    # Midpoint integration independent of the quadrature in the add-on.
    x = y = heading = pk = 0
    sections = []
    for dist, ka, kb in [(0, 0, 0), (65, 0, 0), (length, 0, 1), (55, 1, 1), (length, 1, 0), (65, 0, 0)]:
        for j in range(2048):
            f = (j + 0.5) / 2048
            angle = heading + dist * f * (ka + f * (kb - ka) / 2) * side / radius
            x -= dist * math.sin(angle) / 2048
            y += dist * math.cos(angle) / 2048
        heading += dist * (ka + kb) * side / (2 * radius)
        pk += dist
        s = dict(pk=pk, region="1/1")
        for key, h in (("top", 0), ("datum", 0.4)):
            s[key] = [
                [o, x + o * math.cos(heading), y + o * math.sin(heading), pk * 0.013 - 0.02 * abs(o) - h]
                for o in (-3.65, 0, 3.65)
            ]
        sections.append(s)
    return sections


class Widening(unittest.TestCase):
    def setUp(self):
        self.g = settings()["grade"]
        self.v = self.g["nevi"]
        self.truck = dict(
            roadClass="C2", width=2.6, base=6, nose=1.5, tail=2.5, margin=0.15, steer=35, minimum=0
        )
        self.v.update(
            speed=50, roll=dict(zone="plain", lanes=2, crown=2, minRun=0, ice=False, truck=self.truck)
        )

    def run_case(self, src):
        nevi.validate(self.g)
        z = list(map(grade.centre, src))
        r = nevi.vertical([s["pk"] for s in src], z, self.g)
        sections = nevi.sections(src, z, r, self.v)
        roll.drainage(sections, r, self.v, 0)
        return r, r["roll"], sections

    def test_spiral_both_sides_and_swept_clearances(self):
        for side in (-1, 1):
            r, b, sections = self.run_case(alignment(side))
            self.assertEqual(r["issues"], [])
            c = b["curves"][0]
            self.assertEqual((c["ts"], c["pc"], c["pt"], c["st"]), (65, 120, 175, 230))
            self.assertAlmostEqual(c["Ain"] ** 2, 180 * 55, 4)
            self.assertAlmostEqual(c["width"], 1)
            self.assertEqual(widen.widths(b, 92.5), (3.9, 3.9))
            self.assertEqual(widen.widths(b, 120), (4.15, 4.15))
            for s in sections:
                self.assertAlmostEqual(s["top"][0][3] - s["datum"][0][3], 0.4)
            self.assertEqual([q["direction"] for q in b["sweeps"]], [1, -1])
            for path in b["sweeps"]:
                self.assertTrue(0.15 <= path["gap"] <= 0.526)
                self.assertTrue(1 < path["angle"] < 5)
                self.assertEqual(len(path["footprint"]), 4)

    def test_circle_widens_inside_and_requires_explicit_missing_rate(self):
        self.v["speed"] = 40
        for side in (-1, 1):
            self.truck["minimum"] = 0
            src = corridor(((90, 0), (60, 180 * side), (90, 0)))
            self.assertIn("TRUCK_TABLE", self.run_case(src)[0]["issues"])
            self.truck["minimum"] = 1
            r, b, _ = self.run_case(src)
            self.assertIn("TRUCK_MANUAL", r["warnings"])
            self.assertEqual(widen.widths(b, 105), (4.65, 3.65) if side == 1 else (3.65, 4.65))
            self.assertEqual(widen.widths(b, 0), (3.65, 3.65))

    def test_geometry_and_vehicle_limits(self):
        self.assertIn("TRUCK_SHORT", self.run_case(alignment(length=35))[0]["issues"])
        self.truck.update(width=3.9, base=13, steer=5)
        r, _, _ = self.run_case(alignment(radius=120))
        self.assertTrue({"TRUCK_SPACE", "TRUCK_STEER"} <= set(r["issues"]))
        src = alignment()
        for key in ("top", "datum"):
            for p in src[1][key]:
                p[1] += 0.1
        self.assertIn("ROLL_AXIS", self.run_case(src)[0]["issues"])
        self.truck["width"] = 0
        with self.assertRaises(ValueError):
            nevi.validate(self.g)

    def test_table_blank_and_zero_are_distinct(self):
        self.assertEqual(widen.tabular(1000, 50, "C1"), 0)
        self.assertIsNone(widen.tabular(200, 90, "C1"))
        self.assertAlmostEqual(widen.tabular(85, 50, "C3"), 1.6)
        self.assertIsNone(widen.tabular(69, 50, "C2"))
