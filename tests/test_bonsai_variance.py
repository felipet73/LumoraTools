"""Comparison semantics are independent of the 3D viewport."""
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "blender/lumora_blender/bonsai_variance.py"
spec = importlib.util.spec_from_file_location("variance", path)
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class Variance(unittest.TestCase):
    def test_all_comparisons(self):
        row = dict(Presupuestado="10", Planificado=8, Ejecutado=9)
        self.assertEqual(v.delta(row, "USE_PLAN"), (1, 12.5))
        self.assertEqual(v.status(row, "USE_PLAN", 12.49), "HIGH")
        self.assertEqual(v.status(row, "USE_PLAN", 12.5), "OK")
        self.assertEqual(v.status(row, "USE_BUDGET", 5), "LOW")
        self.assertEqual(v.delta(row, "PLAN_BUDGET"), (-2, -20))

    def test_no_data_is_not_zero(self):
        row = dict(Planificado=0)
        for invalid in (None, "", "NaN", "Inf", "abc"):
            self.assertEqual(v.status(dict(row, Ejecutado=invalid), "USE_PLAN", 0), "UNKNOWN")
        self.assertEqual(v.status(dict(row, Ejecutado=0), "USE_PLAN", 0), "OK")
        self.assertEqual(v.status(dict(row, Ejecutado=1), "USE_PLAN", 100), "HIGH")
        self.assertEqual(v.delta(dict(row, Ejecutado=1), "USE_PLAN"), (1, None))

    def test_mixed_materials(self):
        steel = dict(Unidad="kg", Planificado=10, Ejecutado=14)
        pipe = dict(Unidad="m", Planificado=7, Ejecutado=3)
        self.assertEqual(v.classify([steel, pipe], "USE_PLAN", 0), "MIXED")
        self.assertEqual(v.classify([steel, {}], "USE_PLAN", 0), "HIGH")
        self.assertEqual(v.classify([pipe, {}], "USE_PLAN", 0), "LOW")
        self.assertEqual(v.classify([{}, dict(pipe, Ejecutado=7)], "USE_PLAN", 0), "UNKNOWN")
        self.assertEqual(v.classify([], "USE_PLAN", 0), "OTHER")

    def test_ledger(self):
        self.assertEqual(v.movements({}), [])
        self.assertEqual(v.movements({"Movimientos": '[{"invoice":"F6"}]'})[0]["invoice"], "F6")
        for invalid in ("not JSON", "{}", "[1]"):
            self.assertIsNone(v.movements({"Movimientos": invalid}))
