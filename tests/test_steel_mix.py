"""Per-member choices and cost evaluation without a Blender installation."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import test_steel_resize as frames
from analytical_addon import steel_ideas as ideas, steel_mix as mix, steel_resize as resize


def plan(slots, option):
    return dict(reason="Verificar el anclaje.", moves=[dict(slots=slots, option=option)])


class Optimization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = frames.IterativeSearch()
        fixture.setUp()
        m, c, _ = resize.size(fixture.model, fixture.cages, rounds=1, step=10, max_growth=30)
        cls.base = ideas.rebuild(m, c)
        cls.scope = ideas.scope(*cls.base, None, {}, {}, True, 30)
        cls.run0 = mix.start(cls.base, cls.scope, None, True, "balanced", 4)
        cls.beams = [r["slot"] for n, r in cls.run0["rows"] if r["kind"] == "beam"]

    def test_combination_contract_and_private_packet(self):
        self.assertEqual(len(self.beams), 2)
        left, right = self.beams
        rows = self.run0["rows"]
        combination = plan([left], "width10")
        combination["moves"].append(dict(slots=[right], option="depth10"))
        codes = mix.validate([combination, plan(self.beams, "depth20")], rows)[0][0]
        self.assertEqual(set(codes), {"V0", "V6"})
        result, _, _ = mix.combine(self.base, self.scope, codes)
        by_name = {p["name"]: p for p in result[0]["parts"]}
        self.assertAlmostEqual(by_name["V0"]["size"][0], 0.31)
        self.assertAlmostEqual(by_name["V6"]["size"][2], 0.51)
        for bad in (
            plan([left, left], "width10"),
            plan([True], "steel1"),
            plan([left], "section10"),
            plan([right], "width40"),
            plan([right], "steel2"),
            plan([1000], "width10"),
            dict(combination, moves=list(reversed(combination["moves"]))),
            dict(combination, script="run"),
        ):
            with self.assertRaisesRegex(ValueError, "STEEL_INVALID"):
                mix.validate([combination, bad], rows)
        for n in self.base[1]:
            self.assertNotIn('"' + n + '"', json.dumps(mix.packet(self.run0)))

    def test_optimizes_both_materials_after_zero_and_retains_manual_reviews(self):
        before = deepcopy(self.run0)
        run, trials, winner = mix.advance(
            self.run0, [plan(self.beams, "width20"), plan(self.beams, "depth20")]
        )
        self.assertEqual(self.run0, before)
        self.assertTrue(trials[winner]["local"])
        self.assertEqual(run["base"][2]["summary"]["outside"], 0)
        self.assertGreater(run["base"][2]["summary"]["pending"], 0)
        for m in ("steel", "concrete"):
            self.assertLess(run["amounts"][m], min(t["amounts"][m] for t in trials[:2]))
        self.assertTrue(run["stop"])
        with self.assertRaisesRegex(ValueError, "STEEL_STALE"):
            mix.packet(run)

    def test_weights_never_offset_violations(self):
        base = dict(steel=100, concrete=10)
        a = dict(steel=101, concrete=12)
        b = dict(steel=120, concrete=10)
        audit = self.base[2]

        def score(value, priority):
            return mix.rank(audit, value, base, priority)

        self.assertLess(score(a, "steel"), score(b, "steel"))
        self.assertGreater(score(a, "concrete"), score(b, "concrete"))
        worse = deepcopy(audit)
        worse["summary"]["outside"] += 1
        self.assertGreater(mix.rank(worse, base, base, "balanced"), score(b, "balanced"))

    def test_cumulative_growth_not_reset_and_scope_is_enforced(self):
        rows = mix.catalog(self.base, self.scope, {"V0": 30, "V6": 20})
        self.assertNotIn("V0", dict(rows))
        self.assertEqual(set(dict(rows)["V6"]["available"]), {"depth10", "width10"})
        scope = ideas.scope(*self.base, {"C00"}, {}, {"C00": "IFC"}, True, 50)
        rows = mix.catalog(self.base, scope, {})
        self.assertEqual(set(dict(rows)), {"C00"})
        self.assertEqual(rows[0][1]["available"], ["steel1", "steel2", "ties1", "ties2"])
        for v in (9, True, 0, -1):
            with self.assertRaisesRegex(ValueError, "STEEL_INVALID"):
                mix.start(self.base, scope, None, True, "balanced", v)

    def test_stall_is_bounded_and_failures_never_edit_the_source(self):
        rows = self.run0["rows"]
        column = next(r["slot"] for n, r in rows if r["kind"] == "column")
        opts = [plan([column], "ties1"), plan([column], "ties2")]
        run, _, best = mix.advance(self.run0, opts)
        self.assertIsNone(best)
        self.assertFalse(run["stop"])
        self.assertNotIn("C00", json.dumps(mix.packet(run)))
        self.assertTrue(mix.packet(run)["optimization"]["previous"])
        run, _, best = mix.advance(run, opts)
        self.assertTrue(run["stop"])
        self.assertIs(run["base"], self.base)
