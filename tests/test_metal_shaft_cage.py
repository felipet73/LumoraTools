"""Synthetic circular cages with known joint ordinate, loads and clearances."""

from copy import deepcopy
import json
from math import pi
import unittest
import numpy as np

from test_metal_layout import irregular, PILES, sample, m
from analytical_addon import metal_shaft_cage as shaft, metal_reinforced_path as path
from analytical_addon import metal_layout_clash as clash


class Shaft(unittest.TestCase):
    def setUp(self):
        self.name = "Pilote 1"
        self.cap = 1500
        self.rods = [
            dict(
                id=f"S{j}",
                owner=self.name,
                db=25,
                kind="START",
                points=[[350 * np.cos(theta), 350 * np.sin(theta), z] for z in (-2000, -550)],
            )
            for j, theta in enumerate(np.arange(12) * pi / 6)
        ]
        link = shaft.hoop(self.name, [0, 0], 900, -1305, 20, 395, "ORIGINAL")
        link.update(nodeBand="PILE", bandDC=0.7)
        self.bars = self.rods + [link]
        self.row = dict(
            name=self.name,
            origin=[0, 0, -1500],
            ids=[x["id"] for x in self.rods],
            areaMM2=12 * pi * 25**2 / 4,
            dc=0.7,
        )
        self.evidence = dict(node=dict(areaMM2=None), availableMM=None)
        self.proof = dict(attached=False, stale=False, piles=[self.evidence])
        self.g = dict(
            cap=[0, 0, 2600, 2700, self.cap], supports={}, piles=[[0, 0]], tuning={}, pathway=["COMPACT"]
        )
        self.r = dict(
            pileD=1050,
            pileLength=0,
            layout=self.g,
            assumptions=dict(fcMPa=28, fyMPa=420, coverMM=50),
            seismic=dict(proof=self.proof, starters={self.name: dict(count=12)}),
        )
        self.actions = np.array([[[40, 0, 500]], [[0, 350, -800]]], float)

    def design(self):
        trial = shaft.design(self.r, [self.row], self.bars, self.actions, ["C", "U"])
        json.dumps(trial, allow_nan=False)
        return trial

    def test_shaft_length_in_project_metres(self):
        bars = sample()[:3]
        o = dict(PILES, pileLength=12.5)
        trial = m.calculate(bars, o, irregular(bars, o))
        self.assertEqual(trial["pileLength"], 12500)
        self.assertEqual(trial["assumptions"]["pile"]["pileLength"], 12.5)

    def test_shaft_continuous_without_double_counting(self):
        old = deepcopy(self.bars)
        trial = self.design()
        self.assertEqual(old, self.bars)
        self.assertFalse(trial["summary"]["approved"])
        self.assertEqual(trial["summary"]["pending"], 1)
        row = trial["rows"][0]
        self.assertFalse(row["known"])
        self.assertFalse(row["documented"])
        self.assertEqual(row["case"], "U")
        self.assertAlmostEqual(row["splitKN"], 200)
        self.assertGreater(row["beforeDC"], 1)
        self.assertLess(row["developmentDC"], 1)
        self.assertGreater(row["bridge"], 0)
        self.assertEqual(row["touched"], len(self.rods))
        self.assertEqual(row["restraint"], row["count"])
        for b in trial["bars"]:
            z = b["points"][0][-1] + self.cap
            self.assertGreaterEqual(shaft.corner_cover(self.r["pileD"], b["radius"], z, b["db"]), 75 - 1e-6)
        self.assertLessEqual(row["bridgeMM"], 100)
        drawn = [shaft.extend(b, trial["details"]) for b in self.bars] + trial["bars"]
        self.assertEqual(len(set(b["id"] for b in drawn)), len(drawn))
        self.assertEqual(clash.audit(drawn, [], []), [])
        self.assertEqual(drawn[0]["points"][0][2], -3600)
        self.assertEqual(drawn[0]["points"][1], old[0]["points"][1])

    def test_shaft_report_must_match_and_cannot_approve(self):
        self.proof.update(attached=True)
        self.evidence.update(availableMM=600, pileFcMPa=21)
        self.r.update(pileLength=12500)
        row = self.design()["rows"][0]
        self.assertEqual(row["modelMM"], 12425)
        self.assertTrue(row["documented"])
        self.assertGreater(row["ldMM"], 722)
        self.assertTrue(any("acreditar" in x for x in row["issues"]))
        self.proof.update(stale=True)
        trial = self.design()
        self.assertFalse(trial["rows"][0]["documented"])
        self.assertEqual(trial["rows"][0]["fcMPa"], 28)
        self.assertIsNone(trial["rows"][0]["reportedMM"])

    def test_shaft_short_and_overloaded_do_not_pass(self):
        self.r.update(pileLength=700)
        self.evidence["node"]["areaMM2"] = 15000
        trial = self.design()
        self.assertGreater(trial["rows"][0]["developmentDC"], 1)
        self.assertGreater(trial["rows"][0]["faceDC"], 1)
        self.assertEqual(trial["summary"]["failed"], 1)
        self.r.update(pileLength=400)
        with self.assertRaises(ValueError):
            self.design()

    def test_shaft_broken_bar_missing_hoop_and_infeasible_cage(self):
        del self.bars[-1]
        with self.assertRaisesRegex(ValueError, "jaula nodal"):
            self.design()
        self.rods[0]["points"][0][0] += 5
        with self.assertRaisesRegex(ValueError, "discontinuo"):
            self.design()
        with self.assertRaisesRegex(ValueError, "No caben"):
            shaft.select_ring(1050, 75, 445, 2100, 100, 28, 420, 1000, 250, "LIGHT")

    def test_shaft_reentrant_corner_rejects_outer_hoop(self):
        self.assertLess(shaft.corner_cover(1050, 495, 53.5, 20), 75)
        self.assertGreater(shaft.corner_cover(1050, 450.5, 53.5, 20), 75)
        self.assertEqual(shaft.corner_cover(1050, 444, -30, 12), 75)

    def test_shaft_tangent_real_overlap_and_finite_end(self):
        ring = shaft.hoop(self.name, [0, 0], 1, -100, 12, 444, "SHAFT")
        rod = dict(id="vertical", kind="START", db=25, points=[[425.5, 0, -500], [425.5, 0, 10]])
        self.assertFalse(clash.audit([ring, rod], [], []))
        for pt in rod["points"]:
            pt[0] += 0.1
        self.assertEqual(clash.audit([rod, ring], [], [])[0]["reason"], "Cruce")
        rod["points"][0][2] = -60
        self.assertFalse(clash.audit([ring, rod], [], []))
        ring["points"][0][0] += 1
        with self.assertRaises(ValueError):
            clash.audit([ring, rod], [], [])

    def test_shaft_goals_by_pile_only(self):
        for strategy in shaft.GOALS:
            path.validate(dict(self.g, shaft=[strategy]))
        for value in (True, None, [], ["DENSE", "LIGHT"], ["APPROVE"], [{"db": 20}]):
            with self.assertRaises(ValueError):
                path.validate(dict(self.g, shaft=value))
        self.g.update(shaft=["DENSE"])
        dense = self.design()["rows"][0]
        self.g.update(shaft=["FEWER"])
        few = self.design()["rows"][0]
        self.assertLess(dense["pitchMM"], few["pitchMM"])
