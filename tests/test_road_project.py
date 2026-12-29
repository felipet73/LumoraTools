import copy
import importlib
import math
import unittest

from test_road_axis import axis
import test_road_axis as axes
from test_road_roll import grade, road, nevi

project = importlib.import_module(axis.__package__ + ".road_project")
FRAME = dict(origin=[0, 0, 0], x=[1, 0], y=[0, 1])


def lot(key="LOT", use="acquire"):
    return dict(
        id=key, use=use, price=20, improvements=750, ring=[[-500, -50], [500, -50], [500, 500], [-500, 500]]
    )


def specification():
    return dict(
        parcels=[lot()],
        paving=32,
        ditch=12,
        protection=6,
        utility=2000,
        fixed=5000,
        contingency=10,
        clearance=0.3,
        strip=2,
        cohesion=18,
        phi=34,
        gamma=19,
        ru=0.1,
        fs=1.3,
        slip=2,
        maxVelocity=8,
        avoid=False,
    )


class Project(unittest.TestCase):
    def test_lots_and_coordinate_frame(self):
        p = specification()
        p["parcels"][0]["ring"] = [[0, 0], [3, 0], [3, 1], [1, 1], [1, 3], [0, 3], [0, 0]]
        site = project.prepare(p, (dict(origin=[1, 0, 0], x=[0, 1], y=[-1, 0]), []))
        self.assertEqual(site["lots"].bound, (0, -2, 3, 1))
        self.assertAlmostEqual(sum(road.orient(*t) / 2 for t, _ in site["lots"].query((-1, -3, 4, 4))), 5)
        p["parcels"].append(lot("OTHER"))
        with self.assertRaisesRegex(ValueError, "superpuestos"):
            project.prepare(p, (FRAME, []))
        with self.assertRaises(ValueError):
            project.polygon([(0, 0), (10, 10), (0, 10), (10, 0)])

    def test_soil_water_and_clearances(self):
        p = specification()
        dry = project.stability(p, 2, 2)
        self.assertAlmostEqual(dry, 18 * 5 / (19 * 2 * 2) + 0.9 * 2 * math.tan(math.radians(34)))
        self.assertLess(project.stability(dict(p, ru=0.6), 2, 2), dry)
        tri = [(0, 0, 0), (2, 0, 0), (0, 2, 0)]
        pipe = dict(a=(-2, 1, -0.4), b=(5, 1, -0.4), radius=0.1)
        self.assertTrue(project.crossing(pipe, tri, 0.31, [2]))
        self.assertFalse(project.crossing(pipe, tri, 0.1, [2]))
        self.assertFalse(project.crossing(dict(pipe, a=(-2, 1, 5), b=(5, 1, 5)), tri, 0.3, [2]))

    def test_curve_pairing_and_cost_conservation(self):
        base = axes.DesignAxis()
        base.setUp()
        p = specification()
        base.v["roll"]["alignment"]["project"] = p
        g = base.c["grade"]
        g.update(locked=[], limit=0.05)
        spec = copy.deepcopy(base.c)
        networks = [dict(id="pipe", a=[-4, 10, 0.4], b=[6, 10, 0.4], radius=0.25, civil=True)]
        rows = road.quantities(base.src, base.tin)["intervals"]
        layout = axis.layout(base.src, base.v, 0)
        bend = layout[1][0]
        vertical = nevi.vertical([0, 150, 300], [0, 2, 3.9], g, [bend])
        self.assertAlmostEqual(vertical["curves"][0]["start"], bend["pc"])
        self.assertAlmostEqual(vertical["curves"][0]["end"], bend["pt"])
        g["locked"] = [1, 2, 3]
        result = grade.optimise(base.src, base.tin, base.c, 0, rows, context=(FRAME, networks))
        report = result["grade"]["nevi"]["project"]
        total = report["costs"]
        self.assertEqual(len(report["hits"]), 1)
        self.assertEqual(total["utilities"], 2000)
        self.assertAlmostEqual(total["acquisition"], report["lots"][0]["area"] * 20 + 750)
        self.assertEqual(total["fixed"], 5000)
        self.assertAlmostEqual(result["cost"], sum(total.values()))
        self.assertAlmostEqual(result["cost"], sum(part["cost"] for part in result["parts"]))
        self.assertAlmostEqual(result["cost"] / 11, total["contingency"])
        self.assertAlmostEqual(report["uncovered"], 0)
        self.assertEqual(spec["grade"]["nevi"], base.v)
        self.assertEqual(len(result["grade"]["alignment"]["choices"]), 5)

    def test_filter_protected_land_clashes_and_unsafe_slopes(self):
        base = axes.DesignAxis()
        base.setUp()
        p = specification()
        p.update(avoid=True, fs=4.9, cohesion=0, parcels=[lot(use="protected")], maxVelocity=0.1)
        base.v["roll"]["alignment"]["project"] = p
        networks = [dict(id="test", a=[-4, 10, 0.4], b=[6, 10, 0.4], radius=0.25, civil=True)]
        ctx = project.prepare(p, (FRAME, networks))
        trial = axis.layout(base.src, base.v, 0)
        rows = road.quantities(base.src, base.tin)["intervals"]
        result = grade.optimise(base.src, base.tin, base.c, 0, rows, context=ctx, _layout=trial)
        self.assertFalse(result["complete"])
        self.assertTrue(
            {"ROW_PROTECTED", "UTILITY_CONFLICT", "SLOPE_FS", "SIDE_SPEED"}.issubset(
                result["grade"]["nevi"]["issues"]
            )
        )

    def test_drain_falls_both_directions_and_missing_outlet(self):
        p = specification()
        base = axes.DesignAxis()
        base.setUp()
        v = base.v
        v["roll"]["alignment"]["project"] = p
        r = dict(issues=[], warnings=[], flow=0.1, capacity=0.4)
        imp = project.Impact(v, r, project.prepare(p, (FRAME, [])), 1)

        def s(pk, h):
            x = [-3.65, 0, pk, h]
            y = [3.65, 7.3, pk, h]
            return dict(top=[x, y], datum=[x, y], pk=pk)

        for j, (h, k) in enumerate([(1, 0), (0, 0)]):
            imp.side(
                0,
                0,
                s(j * 50, h),
                s((j + 1) * 50, k),
                (-1, j * 50, h),
                (-1, (j + 1) * 50, k),
                dict(cutHV=2, fillHV=2),
            )
        self.assertTrue({"SIDE_FLOW", "SIDE_OUTLET"}.issubset(imp.flags))
