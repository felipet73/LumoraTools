"""Hydraulics checks with independent analytical cases, without Blender."""

from importlib import import_module
from pathlib import Path
from types import ModuleType
import math
import sys
import unittest

package = ModuleType("water_addon")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "blender" / "lumora_blender")]
sys.modules[package.__name__] = package
hydro = import_module("water_addon.cad_hydraulics")


def run(a, b, **options):
    water = dict(mode="PRESSURE", bore=50, minimumBar=1, roughness=0.0015, maxSpeed=3)
    water.update(options)
    return dict(category="IfcPipeSegment", points=[a, b], widthMm=60, kind="path", water=water)


class HydraulicsTest(unittest.TestCase):
    def test_reference_laminar_and_fitting(self):
        # Hagen–Poiseuille, independent of any friction-factor approximation.
        q, d = 0.000001, 0.05
        expected = 128 * hydro.NU * 100 * q / (math.pi * hydro.G * d**4)
        self.assertAlmostEqual(hydro.loss(q, d, 100, 0.0001, 0), expected, 12)
        self.assertAlmostEqual(hydro.loss(-q, d, 100, 0.0001, 0), -expected, 12)
        self.assertAlmostEqual(
            hydro.loss(0.001, d, 0, 0, 0.8), 0.8 * (0.001 / (math.pi * 0.025**2)) ** 2 / (2 * 9.80665)
        )
        self.assertAlmostEqual(hydro.friction(100000, 0.001), 0.02234, 4)

    def test_elevation_residual_and_safety_limits(self):
        a, b = (0, 0, 0), (0, 0, 15)
        p = run(a, b, start=["SOURCE", 2], end=["FLOW", 1], maxSpeed=0.4)
        result = hydro.solve({"A": p}, [])["A"]
        self.assertEqual(result["issues"], ["fast", "pressure"])
        self.assertAlmostEqual(result["bar"], 2 - (15 + result["loss"]) * 998.2 * 9.80665 / 1e5)

    def test_tee_tap_and_different_flows(self):
        a, p, b, c = (0, 0, 0), (5, 0, 0), (10, 0, 0), (5, 5, 0)
        members = {"A": run(a, b, start=["SOURCE", 3], end=["FLOW", 1]), "B": run(p, c, end=["FLOW", 2])}
        result = hydro.solve(members, [("A", "B", p, p)])
        self.assertAlmostEqual(result["A"]["flow"], 3)
        self.assertAlmostEqual(result["B"]["flow"], 2)
        self.assertAlmostEqual(
            result["A"]["loss"], sum(hydro.loss(q, 0.05, 5, 0.0000015, 0) for q in (0.003, 0.001))
        )

    def test_parallel_loop_balances_and_gravity_rejects_loops(self):
        a, b = (0, 0, 0), (10, 0, 0)
        items = {"A": run(a, b, start=["SOURCE", 3], end=["FLOW", 2]), "B": run(a, b)}
        links = [("A", "B", a, a), ("A", "B", b, b)]
        rows = hydro.solve(items, links)
        self.assertAlmostEqual(rows["B"]["flow"], 1)
        self.assertAlmostEqual(rows["A"]["loss"], rows["B"]["loss"])
        for p in items.values():
            p["water"]["mode"] = "GRAVITY"
        items["A"]["water"]["start"] = ["OUTLET", 0]
        with self.assertRaisesRegex(ValueError, "loop"):
            hydro.solve(items, links)

    def test_missing_and_disconnected_inputs(self):
        p = run((0, 0, 0), (1, 0, 0), start=["SOURCE", 3])
        with self.assertRaisesRegex(ValueError, "open"):
            hydro.solve({"a": p}, [])
        p["water"]["bore"] = 62
        with self.assertRaisesRegex(ValueError, "input"):
            hydro.solve({"a": p}, [])
        p["water"] = None
        with self.assertRaisesRegex(ValueError, "missing"):
            hydro.solve({"a": p}, [])

    def test_manning_half_full_and_reverse_discharge(self):
        capacity, v = hydro.manning(0.1, 0.02, 0.013, 0.5)
        self.assertAlmostEqual(v, 0.025 ** (2 / 3) * math.sqrt(0.02) / 0.013)
        self.assertAlmostEqual(capacity, v * math.pi * 0.1**2 / 8)
        p = run(
            (0, 0, 0),
            (10, 0, 0.2),
            mode="GRAVITY",
            bore=100,
            fill=75,
            minimumGrade=2,
            manning=0.013,
            minSpeed=0.5,
            start=["OUTLET", 0],
            end=["FLOW", capacity * 1000],
        )
        p["widthMm"] = 110
        result = hydro.solve({"P": p}, [])["P"]
        self.assertEqual(result["issues"], [])
        self.assertAlmostEqual(result["fill"], 50, 5)
        p["water"]["end"][1] = 100
        self.assertIn("capacity", hydro.solve({"P": p}, [])["P"]["issues"])
        p["points"].reverse()
        self.assertIn("uphill", hydro.solve({"P": p}, [])["P"]["issues"])

    def test_pump_curve_orientation_and_pressure(self):
        a, b, c, d = [(i, 0, 0) for i in range(4)]
        parts = {
            "a": run(a, b, start=["SOURCE", 2]),
            "b": run(c, d, end=["FLOW", 2]),
            "p": dict(
                category="IfcPump", k=0, ports=[b, c], pump=dict(rated=2, head=20, shut=25, efficiency=70)
            ),
        }
        links = [("b", "p", c, c), ("p", "a", b, b)]
        rows = hydro.solve(parts, links)
        self.assertAlmostEqual(rows["p"]["gain"], 20)
        self.assertAlmostEqual(rows["p"]["power"], 998.2 * 9.80665 * 0.002 * 20 / 700)
        self.assertAlmostEqual(rows["b"]["inletBar"], rows["a"]["bar"] + 20 / hydro.BAR)
        parts["p"]["pump"]["reverse"] = True
        with self.assertRaisesRegex(ValueError, "reversePump"):
            hydro.solve(parts, links)
        parts["p"]["pump"]["reverse"] = False
        parts["b"]["water"]["end"][1] = 6
        with self.assertRaisesRegex(ValueError, "pumpRange"):
            hydro.solve(parts, links)

    def test_bajante_accumulates_branches_and_reports_limit(self):
        a, b, c, d = (0, 0, 9), (0, 0, 6), (0, 0, 0), (10, 0, 6.2)
        opts = dict(mode="GRAVITY", manning=0.013, fill=75, minSpeed=0.6, minimumGrade=1)
        stack = run(a, c, **opts, start=["FLOW", 3], end=["OUTLET", 0])
        branch = run(d, b, **opts, start=["FLOW", 6])

        def row():
            return hydro.solve({"s": stack, "b": branch}, [("s", "b", b, b)])["s"]

        self.assertAlmostEqual(row()["flow"], 9)
        self.assertEqual(row()["stackOD"], 125)
        self.assertIn("stackSmall", row()["issues"])
        branch["water"]["start"][1] = 500
        self.assertIn("stackLimit", row()["issues"])
        self.assertNotIn("stackOD", row())

    def test_joukowsky_and_downsurge(self):
        surge = import_module("water_addon.cad_design").surge
        args = [100, 0, 0.1, 1, 20, 0.00001, 1000]
        fast = surge(*args, 0, 0.5)
        self.assertAlmostEqual(fast[1][2] - fast[0][2], 998.2 * 1000 * 1 / 1e5)
        slow = surge(*args, 2, 3)
        self.assertLess(max(r[4] for r in slow), max(r[4] for r in fast))
        trip = surge(*args, 0.1, 0.5, 20)
        self.assertAlmostEqual(trip[-1][1], 20 - 20 / hydro.BAR)
        self.assertAlmostEqual(trip[-1][2], trip[0][2])
        with self.assertRaises(ValueError):
            surge(*args, 2, 1)
