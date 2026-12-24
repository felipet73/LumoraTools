"""Topology trials run independently of Blender and the language model."""

import math
import unittest
import sys
from pathlib import Path
from copy import deepcopy

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import test_steel_resize as frames
from analytical_addon import steel_topology as layout, steel_ideas, frame_exchange


class Layouts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        frame = frames.IterativeSearch()
        frame.setUp()
        cls.model, cls.cages, cls.audit = steel_ideas.rebuild(frame.model, frame.cages)
        cls.rows = layout.catalog(cls.model, {"C00"})
        cls.by_kind = {r["brief"]["kind"]: r for r in cls.rows[:3]}

    def test_wall_cantilever_under_unit_load_in_both_directions(self):
        for b, h in ((0.2, 1.8), (1.8, 0.2)):
            L = 3.25
            E = 4700 * math.sqrt(28) * 1000
            k, t = frames.fe.stiffness(dict(axis=2, length=L, b=b, h=h, fc=28, wall=True), 0.7)
            compliance = np.linalg.inv((t.T @ k @ t)[6:, 6:])
            for axis, I in enumerate([b * h**3 / 12, h * b**3 / 12]):
                exact = L**3 / (3 * E * 0.7 * I) + L / ((5 / 6) * (E / 2.4) * b * h)
                self.assertAlmostEqual(compliance[axis, axis], exact, places=13)

    def test_only_distinct_local_choices(self):
        self.assertEqual(set(self.by_kind), {"wall", "column", "beam"})
        self.assertEqual(layout.catalog(self.model, {"unrelated"}), [])
        good = dict(slot=1, reason="Verificar")
        for bad in (
            good,
            dict(good, slot=True),
            dict(good, slot=2, apply=True),
            dict(good, slot=2, reason="<script>"),
            dict(good, slot=13),
        ):
            with self.assertRaisesRegex(ValueError, "STEEL_INVALID"):
                layout.choices(self.rows, [good, bad])
        self.assertEqual(len(layout.choices(self.rows[:1], [good])), 1)
        self.assertEqual(len(layout.choices(self.rows)), 3)
        self.assertEqual(
            set(self.rows[0]["brief"]),
            {"kind", "count", "levels", "spanMm", "sectionMm", "contacts", "slot", "axis", "newSupports"},
        )

    def test_analysis_recomputes_all_three_without_mutating_model(self):
        original = deepcopy(self.model), deepcopy(self.cages)
        for kind, row in self.by_kind.items():
            m, c, report, added = layout.evaluate(self.model, self.cages, row)
            self.assertEqual(m["input"]["site"], self.model["input"]["site"])
            self.assertGreater(m["result"]["totals"][0], self.model["result"]["totals"][0])
            self.assertAlmostEqual(m["result"]["totals"][1], self.model["result"]["totals"][1])
            self.assertLess(max(m["result"]["balance"]), 1e-6)
            self.assertNotEqual(m["result"]["floors"], self.model["result"]["floors"])
            self.assertAlmostEqual(sum(b["area"] for b in m["bars"]), 6 * 3.86)
            self.assertEqual(len(m["nodes"]), len(self.model["nodes"]) + 2 * len(added))
            with self.assertRaises(ValueError):
                frames.resize.check_topology(self.model, m)
            if kind == "wall":
                self.assertEqual(
                    sum(bool(b.get("wall")) for b in frame_exchange.exchange_data(m)["bars"]), 2
                )
                self.assertEqual(report["summary"]["missing"], 2)
                self.assertEqual(c.keys(), self.cages.keys())
                for name in added:
                    self.assertTrue(
                        any(v["host"] == name and v["state"] == "REVISAR" for v in report["rows"])
                    )
            else:
                self.assertEqual(set(added), c.keys() - self.cages.keys())
                self.assertEqual(report["summary"]["missing"], 0)
            if kind == "beam":
                self.assertGreater(sum(b["area"] for b in m["bars"] if b["name"] in added), 0)
                self.assertGreaterEqual(sum(r["item"].startswith("Viga N") for r in report["rows"]), 5)
            saved = {p["name"]: c[p["name"]]["options"] for p in row["pieces"] if p["name"] in c}
            repeated = steel_ideas.rebuild(
                self.model, self.cages, dict(data=m["input"], recipes=saved, additions=added)
            )
            self.assertEqual(repeated[2]["summary"], report["summary"])
        self.assertEqual(original, (self.model, self.cages))

    def test_lost_support_and_unstable_or_incomplete_trial(self):
        m, _, _, names = layout.evaluate(self.model, self.cages, self.by_kind["wall"])
        next(n for n in m["nodes"] if n.get("footing"))["support"] = None
        with self.assertRaisesRegex(ValueError, "conexión"):
            layout.verify(self.model, m, names)
        removed = deepcopy(self.audit)
        next(r for r in removed["rows"] if r.get("category") and r["state"] != "REVISAR")["state"] = (
            "REVISAR"
        )
        self.assertIn("pierde", layout.block(self.audit, removed))
        for delta in (
            dict(unstable=True),
            dict(outside=999),
            dict(maxBiaxial=999),
            dict(biaxialEnds=0),
            dict(joints=0),
        ):
            self.assertTrue(
                layout.block(self.audit, dict(self.audit, summary={**self.audit["summary"], **delta}))
            )

    def test_no_duplicate_members_at_existing_midspans(self):
        m, _, _, _ = layout.evaluate(self.model, self.cages, self.by_kind["column"])
        row = self.by_kind["column"]
        self.assertTrue(all(r["pieces"] != row["pieces"] for r in layout.catalog(m, {"C00"})))
