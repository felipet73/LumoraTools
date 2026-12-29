import importlib
import unittest
from test_civil_geometry import civil

mass = importlib.import_module(civil.__package__ + ".mass_haul")


def solve(values, links, **options):
    rows = [
        dict(region="1/1", index=i, start=1000 * i, end=1000 * (i + 1), cut=max(v, 0), fill=max(-v, 0))
        for i, v in enumerate(values)
    ]
    cfg = dict(region="1/1", ratio=1, rate=2, cutRate=0, fillRate=0, swell=0, links=links)
    cfg.update(options)
    return mass.solve(rows, cfg)


def link(name, kind, at, capacity, km=1, rate=0.2, to=1):
    return dict(name=name, kind=kind, at=at, to=to, capacity=capacity, km=km, rate=rate, fee=0.1)


class Haul(unittest.TestCase):
    def test_longer_route_and_limit(self):
        r = solve([10, -10], [link("Desvío", "route", 0, 6, 1.5)], swell=20)
        self.assertTrue(r["complete"])
        self.assertAlmostEqual(r["haul"], (6 * 1.5 + 4) * 1.2)
        self.assertAlmostEqual(r["cost"], (6 * 1.5 * 0.2 + 4 * 2) * 1.2)
        self.assertEqual(r["parts"][1]["balance"], 0)
        self.assertEqual(r["parts"][0]["cost"], r["cost"])

    def test_global_not_greedy(self):
        flows, rem = mass._transport(
            [1, 1, -1, -1], [(0, 2, 1, 1), (0, 3, 1, 2), (1, 2, 1, 2), (1, 3, 1, 20)]
        )
        self.assertEqual(flows, [0, 1, 1, 0])
        self.assertFalse(any(rem))

    def test_replace_expensive_leg(self):
        r = solve([10, -12], [link("Cantera", "borrow", 1, 12), link("Depósito", "dump", 0, 9)])
        self.assertEqual((r["dump"], r["borrow"]), (9, 11))
        self.assertAlmostEqual(r["cost"], 8)
        self.assertTrue(r["complete"])

    def test_shortage_and_one_way(self):
        r = solve([2, -4], [link("Sentido", "route", 1, 4, to=0), link("P", "borrow", 1, 2)], axis=False)
        self.assertFalse(r["complete"])
        self.assertEqual([p["pending"] for p in r["parts"]], [2, -2])

    def test_local_and_conversions(self):
        r = solve([20, -12], [], ratio=0.6, cutRate=1, fillRate=3)
        self.assertAlmostEqual(r["cost"], 20 + 36 + 40)
        self.assertEqual(r["parts"][-1]["bankFill"], 20)
        self.assertTrue(solve([0], [], axis=False)["complete"])
        self.assertFalse(solve([4], [])["complete"])

    def test_invalid(self):
        for cfg in [
            dict(ratio=0),
            dict(rate=float("nan")),
            dict(region="2/1"),
            dict(links=[link("P", "borrow", 2, 1)]),
        ]:
            with self.assertRaises(ValueError):
                solve([1, -1], **dict({"links": []}, **cfg))
        with self.assertRaises(ValueError):
            mass.solve([dict(region="1/1", start=0, end=10)], dict(region="1/1"))
