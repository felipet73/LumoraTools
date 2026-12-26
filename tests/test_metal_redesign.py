"""Redesign with synthetic offers. No manufacturer approval is implied."""

import unittest
from copy import deepcopy
from test_metal_cycle_compare import candidate
from test_metal_anchor_transfer import trial, OPTIONS
from analytical_addon import metal_redesign as rd


class CommercialStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = dict(OPTIONS, optimizeClosures=True, positionCoupler=True, cycleRecords={})
        cls.base = trial(**cls.o)
        cls.base["name"] = "A"

    def offer(self, part, name):
        patch = candidate(self.base, part, name)
        citations = patch["record"]["evidence"]["refs"][0]["citations"]
        citations.extend(dict(citations[0], field=f) for f in sorted(rd.GEOMETRY[part]))
        return patch

    def setUp(self):
        self.bolt = self.offer("bolt", "Alpha")
        self.sleeve = self.offer("sleeve", "Beta")

    def plan(self, *extra):
        return rd.plan({"A": self.base}, "Work", {}, [self.bolt, self.sleeve, *extra], self.o)

    def test_cartesian_and_missing(self):
        plan = self.plan(self.offer("sleeve", "Gamma"), self.offer("bolt", "Delta"))
        self.assertEqual(
            {(r["bolt"], r["sleeve"]) for (r,) in plan["runs"]}, {(0, 1), (0, 2), (3, 1), (3, 2)}, plan
        )
        bad = candidate(self.base, "bolt", "Epsilon")
        plan = self.plan(bad)
        self.assertEqual(len(plan["runs"]), 1)
        self.assertEqual(plan["rejected"][0]["candidate"], 2)
        self.assertTrue(rd.plan({"A": self.base}, "Work", {}, [self.bolt], self.o)["blocked"])

    def test_invalid_rod_and_sleeve(self):
        self.bolt["record"].update(threadTPI=2)
        self.sleeve["record"].update(outerMM=100)
        plan = self.plan()
        self.assertFalse(plan["runs"])
        self.assertEqual(len(plan["rejected"]), 2)
        self.assertTrue(plan["blocked"])

    def test_no_extrapolation_from_failed_test(self):
        self.bolt["record"]["test"][0]["cycles"] = 1
        self.assertFalse(self.plan()["runs"])

    def test_frozen_hardware_and_solver(self):
        changes = [self.bolt, self.sleeve]
        self.sleeve["record"].update(outerMM=45, lengthMM=222)
        before = deepcopy(changes)
        pairs = self.plan()["runs"][0]
        with self.assertRaises(ValueError):
            rd.prepare(self.o, "Work", changes, pairs, "OVERRIDE")
        for mode in ("MARGIN", "MASS"):
            revised = rd.prepare(self.o, "Work", changes, pairs, mode)
            opts = rd.design_options(self.o, revised["cycleRecords"]["A"])
            self.assertEqual(opts["vendor"]["capacityKN"], 900)
            self.assertEqual(opts["vendor"]["limitKN"], 800)
            result = trial(**opts)
            self.assertEqual(result["diameter"], self.bolt["record"]["diameterMM"])
            self.assertEqual(result["hef"], self.bolt["record"]["embedMM"])
            sleeve = result["transfer"]["links"]["sleeve"]
            self.assertEqual((sleeve["od"], sleeve["length"]), (45, 222))
            self.assertLessEqual(result["transfer"]["peak"], 1)
            opts["vendor"].update(embedMM=2700)
            self.assertNotIn("transfer", trial(**opts))
        self.assertEqual(self.o["cycleRecords"], {})
        self.assertEqual(before, changes)

    def test_recombine_only_existing_pairs_at_their_own_supports(self):
        runs = [[dict(name=name, bolt=i, sleeve=i + 1) for name in ("A", "B")] for i in (0, 2)]
        self.assertEqual(rd.resolve(runs, 2, [1, 0]), [runs[1][0], runs[0][1]])
        for index, mix in [
            (0, [0, 1]),
            (2, []),
            (2, [True, False]),
            (2, [0, 2]),
            (2, [-1, 0]),
            (3, [0, 1]),
        ]:
            with self.assertRaises(ValueError):
                rd.resolve(runs, index, mix)

    def test_recheck_concrete_regression_and_other_supports(self):
        old = deepcopy(self.base)
        old["transfer"]["audit"]["cycles"] = rd.cycles.review(old, {}, "Work")
        changes = [self.bolt, self.sleeve]
        pairs = self.plan()["runs"][0]
        options = rd.prepare(
            dict(self.o, cycleProject="Work", cycleRecords={"B": {"untouched": True}}),
            "Work",
            changes,
            pairs,
            "MARGIN",
        )
        current = deepcopy(old)
        current["transfer"]["audit"]["rows"].append(
            dict(name="Trial failure", group="Hormigón", ratio=1.12)
        )
        data = dict(
            shared=None, bases=[current], pending=0, reviews=[], options=options, model=dict(cases=[{}])
        )
        result = rd.evaluate(data, dict(bases=[old], pending=0), pairs)
        self.assertTrue(any("Empeora" in x for x in result["issues"]))
        self.assertTrue(any("Trial failure" in x for x in result["concreteAlerts"]))
        self.assertEqual(options["cycleRecords"]["B"], {"untouched": True})
        self.assertFalse(any(row["name"] == "Trial failure" for row in old["transfer"]["audit"]["rows"]))

    def test_only_verified_rod_diameter_is_tried(self):
        self.bolt["record"].update(diameterMM=57.15, threadTPI=4.5)
        rows = self.plan()["runs"][0]
        options = rd.prepare(self.o, "Work", [self.bolt, self.sleeve], rows, "MASS")
        updated = rd.design_options(self.o, options["cycleRecords"]["A"])
        self.assertAlmostEqual(updated["vendor"]["diameterMM"], 57.15)
        result = trial(**updated)
        if "transfer" in result:
            self.assertAlmostEqual(result["diameter"], 57.15)
        else:
            self.assertIn("resizeNote", result["foundation"])
