"""Control-point checks without Blender or licensed desktop software."""

import importlib
import math
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

package = ModuleType("control_test_addon")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "blender" / "lumora_blender")]
sys.modules[package.__name__] = package
coord = importlib.import_module("control_test_addon.coordination")


class Scene(dict):
    def __init__(self):
        super().__init__()
        self.unit_settings = SimpleNamespace(scale_length=0.01)


class Controls(unittest.TestCase):
    here = [(2, 3, 4), (52, 3, 8), (15, 20, 2)]
    there = [(785300 - y, 9978100 + x, 2800 + z) for x, y, z in here]

    def test_oblique_offset_and_direction(self):
        frame, errors = coord.fit(self.there, self.here, 32717)
        self.assertLess(max(errors), 1e-4)
        meta = dict(frame=frame, offset=[v * 1000 for v in frame["origin"]])
        a, b, _ = self.there
        row = dict(start=[v * 1000 for v in a], end=[v * 1000 for v in b], normal=[-1, 0, 0])
        local = coord.project_row(row, meta)
        self.assertLess(math.dist(local["start"], [2000, 3000, 4000]), 1e-5)
        self.assertLess(math.dist(local["normal"], [0, 1, 0]), 1e-6)
        self.assertLess(math.dist(coord.to_native(local["end"], meta), row["end"]), 1e-5)
        with self.assertRaises(ValueError):
            coord.paired(row, meta, row, {})

    def test_bad_order_degenerate_or_wrong_units(self):
        for p in (self.here[::-1], self.here[:2], [(0, 0, 0), (10, 10, 0), (20, 20.001, 0)]):
            with self.assertRaises(ValueError):
                coord.fit(p, self.here)
        _, errors = coord.fit([(x * 1000, y * 1000, z * 1000) for x, y, z in self.here], self.here)
        self.assertGreater(max(errors), 1000)

    def test_scale_model_and_source_are_scoped(self):
        scene = Scene()
        frame, errors = coord.fit(self.there, self.here)
        record = dict(frame=frame, errors=errors, scale=0.01, name="Eje", datum="Nivel local", tolerance=1)
        coord.remember(scene, record, "Tekla", "Torre")
        self.assertEqual(coord.configured(scene, "Tekla", "Torre"), frame)
        self.assertIsNone(coord.configured(scene, "ETABS", "Torre"))
        self.assertIsNone(coord.configured(scene, "Tekla", "Nave"))
        coord.remember(scene, record, "SITE", "")
        coord.remember(scene, record, "SITE", "")
        self.assertEqual(len(list(coord.survey_sites(scene))), 1)
        scene.unit_settings.scale_length = 1
        with self.assertRaises(ValueError):
            coord.configured(scene, "Tekla", "Torre")

    def test_spanish_decimal_and_nonfinite(self):
        self.assertEqual(coord.parse_point("1,25; -75,45; 30"), (1.25, -75.45, 30))
        for text in ("nan 0 0", "0 0 inf", "3 4", "0,0,0", ""):
            with self.assertRaises(ValueError):
                coord.parse_point(text)
