"""Project-specific geotechnical options and three-dimensional route regressions."""

from unittest import TestCase
from unittest.mock import patch
import numpy as np
import test_frame  # noqa: F401
from analytical_addon import metal_cap_route as route, metal_cap_design as cap, metal_cap_ties as ties
from analytical_addon import metal_collective as group


def fixture():
    g = dict(
        size=[8, 8],
        mesh=[dict(count=3, pitch=3000, db=20)] * 2,
        piles=[dict(x=0, y=0)],
        shaft=dict(radius=272, count=12, db=32, ld=1050),
    )
    path = dict(
        diagram=dict(
            firstPile=2,
            nodes=[[1, 0.05, 1.35], [1, -0.05, 1.35], [0, 0, 0]],
            demands=[dict(a=i, b=2, area=180.0, case="ULS") for i in range(2)],
        )
    )
    choice = dict(h=2, groups=[g])
    o = dict(
        group.DEFAULTS,
        fc=28,
        cageFy=420,
        pileLength=16,
        pileArm=0.8,
        pileEfficiency=0.85,
        pileTie=True,
        pileCs=2100,
        pileVs=520,
        pileTs=1200,
        pileC=4800,
        pileV=1450,
        pileT=3000,
        blockC=40000,
        blockV=12000,
        blockT=22000,
        sharedMode="PILE",
    )
    return path, choice, o


class CapRoute(TestCase):
    def test_routes_preserve_bars_and_straight_anchorage(self):
        path, choice, o = fixture()
        base = ties.reinforce(path, choice, o)
        for mode in route.GOALS:
            trial = ties.reinforce(path, choice, o, route=mode)
            info = trial["routing"]
            self.assertGreater(info["before"]["pairs"], 0)
            self.assertEqual(info["after"]["pairs"], 0)
            self.assertEqual(trial["bars"], base["bars"])
            self.assertEqual(trial["unplaced"], 0)
            self.assertEqual(trial, ties.reinforce(path, choice, o, route=mode))
            for a, b in zip(base["schedule"], trial["schedule"]):
                for key in ("count", "db", "provided", "case", "ld", "upper", "radius"):
                    self.assertEqual(a[key], b[key])
                for line in b["lines"]:
                    points = ties.centerline(line, b["radius"])
                    self.assertAlmostEqual(-points[0, 2], b["ld"])
                    self.assertAlmostEqual(np.linalg.norm(points[-2] - points[-1]), b["upper"])
                    self.assertLessEqual(abs(points[:, :2]).max(), 4000 - 75 - b["db"] / 2)
        with self.assertRaises(ValueError):
            ties.reinforce(path, choice, o, route="SKIP")

    def test_obstacles_are_not_confused_with_tie_separation(self):
        line = np.array([[-1000.0, 0, 80], [1000.0, 0, 80]])
        crossing = np.array([[0.0, -500, 80], [0.0, 500, 80]])
        fixed = [(crossing + [0, 0, 20], 20, "Malla"), (crossing, 24, "Fuste")]
        self.assertEqual(route.collision_set([line], [20], fixed), {(0, 2)})
        self.assertEqual(route.collision_set([line, crossing + [0, 0, 20]], [20, 20], []), {(0, 1)})
        self.assertFalse(route.collision_set([], [], fixed))
        path, choice, o = fixture()
        path["diagram"]["demands"] = []
        plan = ties.reinforce(path, choice, o, route="CLEARANCE")
        self.assertEqual(plan["routing"]["after"]["pairs"], 0)

    def test_diameter_metadata_is_bounded_and_requires_own_capacity_fields(self):
        _, _, o = fixture()
        self.assertEqual([v["pileD"] for v, s in cap.profiles(o) if s is None], [800, 850, 900])
        self.assertEqual(cap.profiles(dict(o, pileD=2000)), [])
        entry = dict({k: o[k] for k in cap.PILE_KEYS}, pileD=800, source="Simulación · 1")
        for values in (
            [dict(entry, pileD=750)],
            [entry, entry],
            [dict(entry, source="  ")],
            [dict(entry, pileD=float("nan"))],
            [dict(entry, pileC=-1)],
            [{k: v for k, v in entry.items() if k != "blockV"}],
            [entry] * 4,
            [dict(entry, fc=49)],
        ):
            with self.assertRaises(ValueError):
                cap.profiles(dict(o, pileOptions=values))
        spec, source = cap.profiles(dict(o, pileOptions=[entry]))[0]
        self.assertEqual(source, entry["source"])
        group.validate(dict(o, **spec))
        self.assertEqual(
            group.search(
                {"positions": np.array([[0.0, 0.0]])}, "PILE", None, dict(o, **dict(spec, pileCs=0))
            )["tested"],
            0,
        )

    def test_better_sensitivity_never_substitutes_a_documented_case(self):
        _, _, o = fixture()

        def mock_layout(data, bases, item, options, objective):
            d = options["pileD"]
            row = dict(
                peak=1.2 if d == 750 else 0.96, failures=int(d == 750), ratio=0.96, steel=20.0, volume=3.0
            )
            return dict(groups=[{}], pileSTM=dict(optimization=dict(selected=row), issues=[]))

        spec = dict(
            {k: o[k] for k in cap.PILE_KEYS}, pileD=800, pileLength=20, pileCs=1910, source="Ensayo"
        )
        with (
            patch.object(cap, "layout_search", side_effect=mock_layout),
            patch.object(group, "search", return_value=dict(error="")),
            patch.object(ties, "reinforce", return_value=dict(issues=[])) as geometry,
        ):
            for options, expected in (([], 750), ([spec], 800)):
                result = cap.optimize({}, [], {}, dict(o, pileOptions=options), "MARGIN", "CLEARANCE")
                selected = geometry.call_args.args[2]
                self.assertEqual(selected["pileD"], expected)
                self.assertEqual(selected["pileCs"], 1910 if options else 2100)
                self.assertEqual(result["pileSTM"]["optimization"]["diameter"], expected)
                self.assertEqual(result["groups"][0].get("pileSpec"), spec if options else None)
