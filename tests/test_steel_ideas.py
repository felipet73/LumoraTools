"""Numerical and validation checks independent of Blender and an AI provider."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import test_steel_resize as frames
from analytical_addon import steel_ideas as ideas, steel_resize as resize, steel_checks as checks

WIDTH = dict(strategy="width", mm=10, boost=0, reason="Verificar cambios de rigidez.")
STEEL = dict(strategy="steel", mm=0, boost=1, reason="Verificar separación.")


class Alternatives(unittest.TestCase):
    def setUp(self):
        fixture = frames.IterativeSearch()
        fixture.setUp()
        self.model, self.cages, _ = resize.size(
            fixture.model, fixture.cages, rounds=1, step=10, max_growth=30
        )
        self.base = checks.audit(self.model, self.cages)
        self.scope = ideas.scope(self.model, self.cages, self.base, None, {}, {}, True, 30)

    def test_summary_discloses_no_names_or_geometry(self):
        brief = self.scope["brief"]
        self.assertEqual((brief["columns"], brief["connectedBeams"], brief["errors"]), (4, 2, 4))
        self.assertFalse(set(brief) & {"input", "parts", "hosts", "revision", "scene", "names", "ticket"})
        for name in self.cages:
            self.assertNotIn('"' + name + '"', json.dumps(brief))

    def test_script_unknown_fields_bad_parameters_and_duplicates_rejected(self):
        brief = self.scope["brief"]
        self.assertEqual(ideas.validate([STEEL, WIDTH], brief), [STEEL, WIDTH])
        for other in [
            None,
            STEEL,
            dict(STEEL, reason="Otro texto"),
            dict(WIDTH, mm=40),
            dict(WIDTH, mm=0),
            dict(WIDTH, mm=True),
            dict(WIDTH, boost=1),
            dict(WIDTH, mm=-10),
            dict(WIDTH, mm=15),
            dict(WIDTH, strategy="loads"),
            dict(WIDTH, script="exec"),
            dict(WIDTH, reason="<code>"),
            dict(WIDTH, ok=True),
            dict(STEEL, boost=0),
        ]:
            with self.assertRaises(ValueError):
                ideas.validate([STEEL, other], brief)
        for choices in ([], [STEEL], [STEEL, WIDTH] * 2):
            with self.assertRaises(ValueError):
                ideas.validate(choices, brief)

    def test_selected_only_no_neighbours_and_no_growth(self):
        scope = ideas.scope(self.model, self.cages, self.base, {"C00"}, {}, {}, True, 0)
        self.assertFalse(scope["connected"])
        self.assertEqual(scope["targets"], {"C00"})
        self.assertEqual(scope["brief"]["strategies"], ["steel", "ties"])
        with self.assertRaises(ValueError):
            ideas.validate([STEEL, WIDTH], scope["brief"])
        with self.assertRaisesRegex(ValueError, "STEEL_EMPTY"):
            ideas.scope(self.model, self.cages, self.base, {"C00"}, {"C00": "linked"}, {}, True, 50)

    def test_sibling_proposals_are_independent_and_all_actions_recomputed(self):
        original = deepcopy((self.model, self.cages, self.base))
        self.model["result"]["totals"][0] = 0
        a, _, _, _, _ = ideas.evaluate(self.model, self.cages, self.base, self.scope, STEEL)
        self.assertAlmostEqual(original[0]["result"]["totals"][0], a["result"]["totals"][0])
        self.model["result"]["totals"][0] = original[0]["result"]["totals"][0]
        for _ in range(2):
            solved, new, report, changed, reason = ideas.evaluate(
                self.model, self.cages, self.base, self.scope, WIDTH
            )
            self.assertEqual(reason, "")
            self.assertEqual(report["summary"]["outside"], 0)
            self.assertEqual(report["summary"]["pending"], self.base["summary"]["pending"])
            self.assertEqual(set(changed), {"V0", "V6"})
            self.assertGreater(
                ideas.quantities(solved, new)["concrete"],
                ideas.quantities(self.model, self.cages)["concrete"],
            )
            self.assertEqual(original, (self.model, self.cages, self.base))
            self.assertEqual(report, checks.audit(solved, new))

    def test_mats_compare_minimum_layout_and_closer_spacing(self):
        for name in ("L", "Z00"):
            with self.subTest(name=name):
                part = next(p for p in self.model["parts"] if p["name"] == name)
                bad = frames.steel.layout(part, dict(tighten=0, pitch_x=450, pitch_y=450))
                cages = dict(self.cages, **{name: bad})
                base = checks.audit(self.model, cages)
                scope = ideas.scope(self.model, cages, base, {name}, {}, {}, False, 0)
                self.assertEqual(scope["brief"]["strategies"], ["steel"])
                layouts = []
                for choice in ideas.local(scope["brief"]):
                    _, new, _, changed, _ = ideas.evaluate(self.model, cages, base, scope, choice)
                    self.assertEqual(changed, [name])
                    layouts.append(new[name])
                self.assertGreater(len(layouts[1]["bars"]), len(layouts[0]["bars"]))
                self.assertFalse(cages[name]["options"]["tighten"])

    def test_no_automatic_acceptance_of_manual_check(self):
        solved, cages, report, _, why = ideas.evaluate(self.model, self.cages, self.base, self.scope, WIDTH)
        self.assertFalse(why)
        self.assertGreater(report["summary"]["pending"], 0)
        with self.assertRaisesRegex(ValueError, "STEEL_EMPTY"):
            ideas.scope(solved, cages, report, None, {}, {}, True, 50)
