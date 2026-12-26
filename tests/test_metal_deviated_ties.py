"""Synthetic load-path studies. Trial geometry must not change the installed cage."""

import json
from copy import deepcopy
import unittest

import numpy as np

import test_metal_layout  # noqa: F401  bootstrap the Blender-free package
from analytical_addon import metal_deviated_ties as bent, metal_layout_search as search


def fixture():
    starters = []
    for j in range(12):
        x, y = 380 * np.array([np.cos(j * np.pi / 6), np.sin(j * np.pi / 6)])
        starters.append(
            dict(id=f"S{j}", kind="START", owner="Pilote 1", db=25, points=[[x, y, -2000], [x, y, -200]])
        )
    return dict(
        layout=dict(piles=[[0, 0]], cap=[0, 0, 3200, 3200, 1500], diameter=32, depth=1200, supports={}),
        pileD=1050,
        pileLength=0,
        assumptions=dict(fcMPa=28, fyMPa=420, coverMM=50),
        steel=dict(bars=starters),
        seismic=dict(starters={"Pilote 1": dict(link=12, step=60, db=25, radius=380, ld=1300)}),
    )


def ray():
    return dict(
        nodes=[
            dict(xyz=[470, 100, -500], kind="Anclaje", owner="A", index=1),
            dict(xyz=[0, 0, -1500], kind="Pilote", index=1),
        ],
        links=[dict(i=0, j=1, trial={}, tensionKN=82, tensionCase="S", tieMM2=82000 / 315)],
    )


class DeviatedTies(unittest.TestCase):
    def test_qualified_strength_is_never_inferred_from_a_clear_route(self):
        r = fixture()
        before = deepcopy(r)
        for mode in bent.ROUTES:
            d = bent.design(r, ray(), mode)
            self.assertEqual(r, before)
            json.dumps(d, allow_nan=False)
            q = d["summary"]
            self.assertFalse(q["approved"] or q["shaftKnown"])
            self.assertEqual(q["routed"], 1)
            self.assertFalse(d["conflicts"])
            self.assertEqual(q["heads"], 2 * q["bars"])
            self.assertLessEqual(q["bearingPeak"], 1)
            self.assertGreater(q["peakKN"], 0)
            b = next(x for x in d["bars"] if x["kind"] == "BENT")
            self.assertAlmostEqual(b["deviationKN"], 2 * b["forceKN"] * np.sin(np.deg2rad(b["angle"]) / 2))
            np.testing.assert_allclose(np.linalg.norm(b["bendVectorKN"]), b["deviationKN"])
            self.assertGreaterEqual(b["radius"], 6 * b["db"])

    def test_cover_and_short_shaft_cannot_be_bypassed(self):
        for patch in (dict(pileLength=100), dict(pileD=800)):
            r = dict(fixture(), **patch)
            d = bent.design(r, ray(), "RADIAL")
            self.assertEqual(d["summary"]["cages"], 0)
            self.assertEqual(d["summary"]["openForceKN"], 82)
            self.assertFalse(d["bars"])
        r = fixture()
        r["pileD"] = 956
        coil = bent.cage(r, 0, r["steel"]["bars"])
        self.assertEqual(coil["db"], 10)
        self.assertGreaterEqual(coil["db"] ** 2 / coil["pitch"], 12**2 / 60)
        self.assertLessEqual(coil["radius"] + coil["db"] / 2 + 75, r["pileD"] / 2)

    def test_head_seat_and_bend_are_checked_against_vertical_steel_and_pockets(self):
        c = bent.Clearance(fixture())
        solid = c.lines([dict(db=25, kind="START", points=[[0, 0, 0], [0, 0, 1000]])])
        paths = np.array([[[-80, 60, 500], [80, 60, 500]], [[-80, 100, 500], [80, 100, 500]]], float)
        self.assertEqual(c.clear(paths, 10, solid).tolist(), [True, True])
        self.assertEqual(c.clear(paths, 35, solid, True).tolist(), [False, True])
        c.pockets = [("V", np.array([-10, 90, 470]), np.array([10, 110, 530]))]
        self.assertEqual(c.clear(paths, 35, solid, True).tolist(), [False, False])

    def test_no_unverified_actions_or_partial_credit(self):
        d = ray()
        d["links"][0].update(tieMM2=20000, tensionKN=6300)
        result = bent.design(fixture(), d, "CW")
        self.assertEqual(result["summary"]["routed"], 0)
        self.assertEqual(result["summary"]["openForceKN"], 6300)
        for invalid in (1, "RADIAL", True):
            with self.assertRaises(ValueError):
                search.optimize([], {}, {}, {}, deviated=invalid)

    def test_bend_pressure_does_not_resize_the_trial_or_hide_a_short_tangent(self):
        b = dict(
            radius=120,
            db=20,
            forceKN=90,
            angle=60,
            points=[[0, 0, 0], [60, 0, 0], [120, 60, 0], [120, 120, 0]],
        )
        before = deepcopy(b)
        q = bent.bend_screen(b, 28)
        self.assertEqual(q["pressureMPa"], 37.5)
        self.assertGreater(q["ratio"], 1)
        self.assertLess(q["straightMarginMM"], 0)
        self.assertGreaterEqual(q["radiusMM"] * 20 * q["referenceMPa"], 90000)
        self.assertEqual(b, before)

    def test_larger_radius_keeps_seats_and_reactions_and_checks_clearance(self):
        r = fixture()
        trial = bent.design(r, ray(), "CW")
        bar = next(x for x in trial["bars"] if x["kind"] == "BENT")
        self.assertEqual(trial["summary"]["enlarged"], 1)
        old = bent.refillet(bar, bar["initialRadius"])
        before, after = np.array(old["points"]), np.array(bar["points"])
        np.testing.assert_allclose(before[[0, -1]], after[[0, -1]])
        for i, j in ((1, 0), (-1, -2)):
            np.testing.assert_allclose(bent.unit(before[i] - before[j]), bent.unit(after[i] - after[j]))
        self.assertLessEqual(bar["bend"]["ratio"], 1)
        self.assertGreater(bar["initialPressureMPa"], bar["bend"]["pressureMPa"])
        self.assertFalse(trial["conflicts"])
        blocked = dict(bar, **old)
        p = after[len(after) // 2]
        r["steel"]["bars"].append(dict(kind="LONG", id="R1", db=32, points=[p - [0, 0, 30], p + [0, 0, 30]]))
        bent.refine(r, [blocked], [])
        self.assertEqual(blocked["resize"], "Interferencia al ampliar")
        self.assertEqual(blocked["points"], old["points"])
