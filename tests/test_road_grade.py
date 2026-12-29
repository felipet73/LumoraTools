from copy import deepcopy
import importlib
import unittest
from test_road_geometry import pilot, road

grade = importlib.import_module(road.__package__ + ".road_grade")


def config():
    links = [dict(kind="borrow", name="Cantera", at=1, km=5, fee=3, capacity=80, rate=0.5)]
    links.extend(dict(kind="dump", name=f"D{i}", at=i, km=6, fee=1, capacity=60, rate=0.3) for i in range(2))
    soils = [dict(name="Grava", dig=40, reuse=70), dict(name="Arcilla", dig=30, reuse=85)]
    settings = dict(
        step=0.05,
        limit=0.3,
        slope=14,
        change=7,
        locked=[],
        soils=soils,
        digUSD=55,
        place=50,
        placeUSD=45,
        haul=80,
        haulUSD=30,
        hours=8,
    )
    return dict(
        region="1/1",
        ratio=0.9,
        swell=20,
        cutRate=2,
        fillRate=4,
        rate=0.5,
        axis=True,
        links=links,
        grade=settings,
    )


class Grade(unittest.TestCase):
    def setUp(self):
        self.s, self.t = pilot()
        self.c = config()
        self.g = self.c["grade"]

    def solve(self):
        return grade.optimise(self.s, self.t, self.c, 0, road.quantities(self.s, self.t)["intervals"])

    def test_exact_against_fresh_mesh_and_conservation(self):
        original = deepcopy(self.s)
        r = self.solve()
        self.assertEqual(original, self.s)
        self.assertTrue(r["complete"] and r["grade"]["exhaustive"])
        self.assertEqual(r["grade"]["evaluations"], 13)
        self.assertEqual([p["dz"] for p in r["grade"]["profile"]], [0, -0.25, 0])
        self.assertAlmostEqual(r["cost"], 322.452444, 5)
        self.assertLess(r["cost"], r["grade"]["original"]["cost"])
        self.assertAlmostEqual(r["rejected"], 11.475)
        self.assertAlmostEqual(r["parts"][-1]["balance"] + r["borrow"], r["dump"], 5)
        shifted = [grade.shifted(s, p["dz"]) for s, p in zip(self.s, r["grade"]["profile"])]
        integrated = road.quantities(shifted, self.t)
        self.assertAlmostEqual(integrated["cut"], 39)
        self.assertAlmostEqual(integrated["fill"], 24)
        self.assertAlmostEqual(r["hours"], 37.5 / 40 + 1.5 / 30 + 24 / 50 + r["haul"] / 80)
        self.assertAlmostEqual(
            r["cost"],
            39 * 2
            + 24 * 4
            + sum(p["machine"] for p in r["parts"])
            + sum(
                m["bank"] * m["fee"] + m["haul"] * (0.3 if m["kind"] == "dump" else 0.5) for m in r["moves"]
            ),
        )

    def test_constraints_and_lock(self):
        self.g["locked"] = [1]
        self.assertEqual(self.solve()["grade"]["profile"][1]["dz"], 0)
        self.g.update(locked=[], slope=11, change=2)
        self.assertAlmostEqual(self.solve()["grade"]["slope"], 11)
        self.g["slope"] = 9
        self.assertFalse(self.solve()["complete"])

    def test_spoil_never_fills(self):
        self.c["links"] = self.c["links"][:1]
        r = self.solve()
        self.assertFalse(r["complete"])
        self.assertGreater(r["grade"]["noDump"], 0)
        self.assertFalse(any(m["kind"] == "dump" for m in r["moves"]))

    def test_window_and_invalid_data(self):
        self.g.update(
            hours=1,
            window=dict(
                id="A", task="T", name="Corte", version=1, start="2026-12-01", finish="2026-12-01", hours=1
            ),
        )
        r = self.solve()
        self.assertFalse(r["complete"])
        self.assertGreater(r["grade"]["delay"], 0)
        self.g["hours"] = 2
        with self.assertRaises(ValueError):
            self.solve()
        self.g.pop("window")
        self.g["soils"][0]["reuse"] = 110
        with self.assertRaises(ValueError):
            self.solve()

    def test_no_unit_cost_or_time_twice(self):
        self.g.update(locked=[1], digUSD=0, placeUSD=0, haulUSD=0)
        for s in self.g["soils"]:
            s["reuse"] = 100
        self.assertAlmostEqual(self.solve()["cost"], 200.18, 4)

    def test_faster_route_when_deadline_binds(self):
        self.g.update(locked=[1], digUSD=0, placeUSD=0, haulUSD=0)
        for s in self.g["soils"]:
            s["reuse"] = 100
        self.c["links"].append(dict(kind="route", at=0, to=1, km=5, rate=0, capacity=50, name="Vía lenta"))
        self.assertTrue(any(m["name"] == "Vía lenta" for m in self.solve()["moves"]))
        self.g["hours"] = 2
        fast = self.solve()
        self.assertTrue(fast["complete"])
        self.assertFalse(any(m["name"] == "Vía lenta" for m in fast["moves"]))
        self.assertAlmostEqual(fast["cost"], 200.18, 4)
