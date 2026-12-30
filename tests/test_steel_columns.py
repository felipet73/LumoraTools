"""Column optimization with full-frame reanalysis and storey-by-storey guards."""

from copy import deepcopy
import unittest
from unittest.mock import patch

import test_steel_resize as frames
from analytical_addon import steel_columns as columns, steel_ideas, steel_resize as resize


class SpectralColumns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = frames.IterativeSearch()
        fixture.setUp()
        model = resize.solve(dict(fixture.model["input"], spectralDesign=True), "frame")
        cls.initial, cls.original, _ = resize.size(model, fixture.cages, step=50, max_growth=150, rounds=1)
        cls.recipe = deepcopy(cls.original)
        cls.geometry = deepcopy(cls.initial["input"])
        cls.before = frames.checks.audit(cls.initial, cls.original)
        # Exercise the automatic hand-off in the general optimizer.
        cls.final, cls.cages, cls.stats = resize.size(
            cls.initial, cls.original, step=50, max_growth=150, rounds=1
        )
        _, _, cls.confirmed = steel_ideas.rebuild(cls.final, cls.cages)

    def test_resolves_four_and_preserves_coverage(self):
        self.assertEqual(self.geometry, self.initial["input"])
        self.assertEqual(self.recipe, self.original)
        self.assertEqual(self.before["summary"]["biaxialOutside"], 4)
        summary = self.confirmed["summary"]
        self.assertEqual(summary, self.stats["after"])
        self.assertEqual(summary["outside"], 0)
        self.assertEqual(summary["biaxialOutside"], 0)
        self.assertGreater(summary["pending"], 0)
        self.assertEqual(summary["jointCases"], 16)
        self.assertEqual([e["cases"] for e in self.confirmed["biaxial"]], [28] * 8)
        self.assertAlmostEqual(summary["maxBiaxial"], 0.913366, places=4)
        for key, x in columns.drifts(self.confirmed).items():
            self.assertLess(x, columns.drifts(self.before)[key])
        self.assertFalse(resize.rejection(self.before, self.confirmed))
        missing = deepcopy(self.confirmed)
        missing["biaxial"][1]["cases"] -= 1
        self.assertIn("combinaciones", resize.rejection(self.before, missing))

    def test_recheck_with_finer_angular_discretization(self):
        contours = frames.bi.contours
        with patch.object(frames.bi, "contours", lambda *args: contours(*args, steps=180)):
            result = frames.checks.audit(self.final, self.cages)
        self.assertLess(result["summary"]["maxBiaxial"], 1)
        self.assertAlmostEqual(
            result["summary"]["maxBiaxial"], self.stats["after"]["maxBiaxial"], delta=0.005
        )

    def test_trace_includes_beam_ends_and_real_materials(self):
        record = self.stats["history"][0]["columns"]
        self.assertEqual(record["materialsBefore"], steel_ideas.quantities(self.initial, self.original))
        self.assertEqual(record["materialsAfter"], steel_ideas.quantities(self.final, self.cages))
        self.assertLess(record["materialsAfter"]["steel"], record["materialsBefore"]["steel"])
        self.assertEqual({r["host"] for r in record["columns"]}, {"C00", "C04", "C60", "C64"})
        for row in record["columns"]:
            c = row["after"]
            self.assertEqual(
                (c["x"], c["y"], c["bars"], c["diameter"], c["tie"], c["pitch"]), (450, 400, 6, 32, 12, 65)
            )
            self.assertLess(c["ratio"], 1)
            self.assertGreater(row["before"]["ratio"], 1)
        self.assertEqual(set(self.stats["changed"]), {"C00", "C04", "C60", "C64", "B0", "B4"})
        self.assertAlmostEqual(
            record["materialsAfter"]["concrete"] - record["materialsBefore"]["concrete"], 0.224
        )

    def test_restricted_selection_and_locked_beam(self):
        _, _, stats = resize.size(
            self.initial, self.original, columns_only=True, selection={"C00"}, locked={"C00": "fija"}
        )
        self.assertFalse(stats["changed"])
        self.assertEqual(stats["after"]["outside"], 4)
        with self.assertRaisesRegex(ValueError, "B0"):
            columns.shape(self.initial, self.original, {"C00": (50, 0)}, {"B0": "fija"}, True)
        with self.assertRaisesRegex(ValueError, "contiguas"):
            columns.shape(self.initial, self.original, {"C00": (50, 0)}, {}, False)
        with self.assertRaisesRegex(ValueError, "espectro"):
            f = frames.IterativeSearch()
            f.setUp()
            resize.size(f.model, f.cages, columns_only=True)

    def test_storey_can_fail_while_global_max_improves(self):
        initial = dict(
            spectralDrifts=[dict(level=1, axis="x", value=0.035), dict(level=2, axis="y", value=0.019)],
            stability=[dict(level=1, action="EX", drift=0.012)],
        )
        change = deepcopy(initial)
        change["spectralDrifts"][0]["value"] = 0.028
        self.assertFalse(columns.drift_rejection(initial, change))
        for bad in (0.021, None, float("nan")):
            change["spectralDrifts"][1]["value"] = bad
            self.assertTrue(columns.drift_rejection(initial, change))
        change["spectralDrifts"][1]["value"] = 0.018
        change["stability"][0]["drift"] = 0.022
        self.assertIn("Estático", columns.drift_rejection(initial, change))
        change["stability"].clear()
        self.assertIn("cobertura", columns.drift_rejection(initial, change))


if __name__ == "__main__":
    unittest.main()
