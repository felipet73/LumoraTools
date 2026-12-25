"""Synthetic test histories only. No product resistance is implied."""

import json
import unittest
from copy import deepcopy
from test_metal_anchor_transfer import trial
from analytical_addon import metal_cyclic as cycles


class Cyclic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = trial(optimizeClosures=True, positionCoupler=True)
        cls.base["name"] = "Base 1"
        audit = cls.base["transfer"]["audit"]
        audit["cycles"] = cycles.review(cls.base, {}, "Work")
        cls.blank = cycles.template([cls.base], "Work")

    def setUp(self):
        self.b = deepcopy(self.base)
        self.data = deepcopy(self.blank)
        self.entry = self.data["supports"]["Base 1"]
        self.entry.update(protocol="Demo", demandSource="Sintético")
        for key in ("bolt", "sleeve"):
            item = self.entry[key]
            low = 0 if key == "bolt" else -180
            blocks = [dict(cycles=12, minKN=0, maxKN=100), dict(cycles=4, minKN=low, maxKN=800)]
            item.update(
                lot="X",
                report="Demo",
                protocol="Demo",
                designKN=1000,
                residualKN=900,
                slipMM=0.4,
                slipLimitMM=0.5,
                demand=blocks,
                test=deepcopy(blocks),
            )
        self.entry["bolt"].update(product="Test", freeMM=8 * self.b["diameter"])
        self.entry["sleeve"].update(grade="Test", requiredGrade="Test")

    def check(self):
        records = cycles.parse(json.dumps(self.data), "Work")
        return cycles.review(self.b, records, "Work")

    def test_inventory(self):
        s = self.b["transfer"]["links"]["sleeve"]
        self.assertEqual((s["count"], s["od"], s["length"]), (27, 46, 228))
        self.assertGreaterEqual(s["clearance"], 25)
        self.assertEqual(len(self.b["transfer"]["audit"]["rodBounds"]), self.b["count"])
        self.assertRaises(ValueError, cycles.parse, json.dumps(self.blank), "Work")
        self.assertEqual(cycles.review(self.b, {}, "Work")["bolt"]["state"], "Pendiente")
        self.assertRaises(ValueError, cycles.parse, json.dumps(self.data), "Different")
        self.assertNotEqual(cycles.storage("Work"), cycles.storage("Other"))

    def test_matching_documentation_keeps_concrete_warnings(self):
        c = self.check()
        for key in ("bolt", "sleeve"):
            self.assertFalse(c[key]["issues"])
            self.assertEqual(c[key]["testedCycles"], 16)
            self.assertAlmostEqual(c[key]["slipRatio"], 0.8)
            self.assertAlmostEqual(c[key]["utilization"], 800 / 900)
        self.assertTrue(self.b["transfer"]["audit"]["evidence"])

    def test_disjoint_reports_and_stale_detail(self):
        self.entry["bolt"] = None
        c = self.check()
        self.assertFalse(c["sleeve"]["issues"])
        self.assertTrue(c["bolt"]["issues"])
        self.b["hef"] += 10
        c = self.check()
        self.assertTrue(c["stale"])
        self.assertEqual(c["sleeve"]["state"], "Pendiente")

    def test_insufficient_or_reordered_blocks_and_material(self):
        self.entry["sleeve"]["test"].reverse()
        self.entry["sleeve"].update(product="Other", slipMM=0.6, residualKN=500)
        self.entry["bolt"].update(freeMM=15, protocol="Other", grade="Other")
        self.entry["bolt"]["test"][1]["cycles"] = 3
        c = self.check()
        self.assertEqual(c["sleeve"]["failed"], [1, 2])
        self.assertEqual(c["bolt"]["failed"], [2])
        for key in ("bolt", "sleeve"):
            self.assertGreaterEqual(len(c[key]["issues"]), 4)

    def test_reversal_and_lower_limit(self):
        self.entry["sleeve"]["test"][1]["minKN"] = 0
        self.entry["bolt"]["demand"][1]["maxKN"] = 200
        c = self.check()
        self.assertEqual(c["sleeve"]["failed"], [2])
        self.assertIn("extremos estáticos", c["bolt"]["issues"][0])

    def test_independent_protocols(self):
        self.entry["protocol"] = {"bolt": "Demo", "sleeve": "Alternate"}
        self.entry["sleeve"].update(protocol="Alternate")
        self.assertFalse(self.check()["sleeve"]["issues"])
        self.entry["sleeve"]["requiredGrade"] = "Other"
        self.assertIn("Grado", self.check()["sleeve"]["issues"][0])

    def test_invalid(self):
        self.assertRaises(ValueError, cycles.parse, '{"project":"Work","project":"Work"}', "Work")
        for values in [dict(cycles=True), dict(cycles=0), dict(minKN=-1), dict(maxKN=float("nan"))]:
            self.entry["bolt"]["test"][0] = dict(dict(cycles=2, minKN=0, maxKN=100), **values)
            self.assertRaises(ValueError, self.check)
