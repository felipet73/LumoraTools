"""Interiorismo → Blender: coordinates, sky, settings, scripts and links (no bpy needed)."""

import importlib.util
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "link"))

from lumora_link import LinkError, LinkServer  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "interior_plan", os.path.join(os.path.dirname(__file__), "..", "blender", "lumora_blender", "interior_plan.py")
)
plan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plan)


def rotate(euler, v):
    """Applies a Blender XYZ euler to a vector (for checking look_rotation)."""
    x, y, z = v
    ax, ay, az = euler
    y, z = y * math.cos(ax) - z * math.sin(ax), y * math.sin(ax) + z * math.cos(ax)
    x, z = x * math.cos(ay) + z * math.sin(ay), -x * math.sin(ay) + z * math.cos(ay)
    x, y = x * math.cos(az) - y * math.sin(az), x * math.sin(az) + y * math.cos(az)
    return (x, y, z)


class InteriorPlanTest(unittest.TestCase):
    def test_three_to_blender_axes(self):
        # three: Y up, -Z north → Blender: Z up, +Y north.
        self.assertEqual(plan.to_blender([1, 2, 3]), (1.0, -3.0, 2.0))
        self.assertEqual(plan.to_blender([0, 0, -5]), (0.0, 5.0, 0.0))
        with self.assertRaises(LinkError):
            plan.to_blender([1, 2])
        with self.assertRaises(LinkError):
            plan.to_blender([float("nan"), 0, 0])

    def test_camera_looks_at_target(self):
        for pos, target in [((0, -10, 2), (0, 0, 1)), ((5, 5, 3), (0, 0, 0)), ((-3, 2, 1.6), (4, -1, 1.6))]:
            d = [t - p for p, t in zip(pos, target)]
            n = math.sqrt(sum(c * c for c in d))
            fwd = rotate(plan.look_rotation(pos, target), (0, 0, -1))
            for a, b in zip(fwd, d):
                self.assertAlmostEqual(a, b / n, places=6)

    def test_sky_angles_match_nishita_convention(self):
        # Sun to the east (three +X) at 30° → Nishita direction (-cos e·sin r, cos e·cos r, sin e).
        e30 = math.radians(30)
        direction = [math.cos(e30), math.sin(e30), 0]
        elevation, rotation = plan.sky_angles(direction)
        self.assertAlmostEqual(elevation, e30, places=6)
        x, y, z = plan.to_blender(direction)
        self.assertAlmostEqual(-math.cos(elevation) * math.sin(rotation), x, places=6)
        self.assertAlmostEqual(math.cos(elevation) * math.cos(rotation), y, places=6)

    def test_render_settings_are_bounded_and_engine_falls_back(self):
        s = plan.render_settings({"settings": {"engine": "BLENDER_EEVEE_NEXT", "samples": 99999, "width": 10, "height": 2160, "exposure": 2}}, ["CYCLES", "BLENDER_EEVEE"])
        self.assertEqual(s["engine"], "BLENDER_EEVEE")
        self.assertEqual(s["samples"], 4096)
        self.assertEqual(s["width"], 64)
        self.assertEqual(s["height"], 2160)
        self.assertAlmostEqual(s["exposure_stops"], 1.0)
        self.assertTrue(s["denoise"])
        self.assertEqual(plan.render_settings({}, ["CYCLES"])["engine"], "CYCLES")
        self.assertEqual(plan.render_settings({"settings": {"engine": "X"}}, ["BLENDER_WORKBENCH", "CYCLES"])["engine"], "CYCLES")

    def test_panorama_forces_cycles_and_two_to_one(self):
        s = plan.render_settings({"settings": {"engine": "BLENDER_EEVEE_NEXT", "width": 4097, "height": 900, "panorama": True}}, ["CYCLES", "BLENDER_EEVEE_NEXT"])
        self.assertEqual(s["engine"], "CYCLES")
        self.assertTrue(s["panorama"])
        self.assertEqual((s["width"], s["height"]), (4096, 2048))
        self.assertFalse(plan.render_settings({"settings": {"panorama": "yes"}}, ["CYCLES"])["panorama"])

    def test_scripts_are_checked_again(self):
        ok = "import bpy\nimport math\nfor o in bpy.data.objects:\n    o.location.z += 0.1\nprint(len(bpy.data.objects))"
        self.assertEqual(plan.script_issues(ok), [])
        self.assertIn("Importa un módulo no permitido", plan.script_issues("import os\nos.remove('x')"))
        self.assertIn("Acceso a archivos", plan.script_issues("open('/etc/passwd')"))
        self.assertIn("Ejecución dinámica de código", plan.script_issues("exec('1')"))
        self.assertIn("Operación de archivo o cierre de Blender", plan.script_issues("import bpy\nbpy.ops.wm.quit_blender()"))
        self.assertIn("Importación dinámica", plan.script_issues("__import__('os')"))
        self.assertEqual(plan.script_issues(""), ["Script vacío"])
        self.assertIn("Script demasiado largo", plan.script_issues("#" * 60001))

    def test_colors_and_lamps(self):
        self.assertEqual(plan.hex_color("#ffffff"), (1.0, 1.0, 1.0))
        r, g, b = plan.hex_color("#808080")
        self.assertAlmostEqual(r, 0.2158605, places=5)
        self.assertEqual(plan.hex_color("rojo", (0.1, 0.2, 0.3)), (0.1, 0.2, 0.3))
        self.assertEqual(plan.lamp_power("POINT", 60), 75.0)
        self.assertEqual(plan.lamp_power("AREA", 10), 20.0)
        self.assertEqual(plan.lamp_power("POINT", -1), 0.0)
        self.assertEqual(plan.lamp_power("POINT", 1e9), 5000.0)

    def test_interior_url_and_code(self):
        self.assertEqual(
            plan.interior_url("https://lumora.example/tools/", 47812, "abc"),
            "https://lumora.example/?app=interior-design#aplicaciones&link=47812&token=abc",
        )
        self.assertEqual(
            plan.interior_url("http://127.0.0.1:4300", 47812, "abc"),
            "http://127.0.0.1:4300/?app=interior-design#aplicaciones&link=47812&token=abc",
        )
        # Development: the tools server (:4305) hands over to the LumoraNet app (:4300).
        self.assertEqual(
            plan.interior_url("http://127.0.0.1:4305/tools/", 48731, "abc"),
            "http://127.0.0.1:4300/?app=interior-design#aplicaciones&link=48731&token=abc",
        )
        self.assertEqual(
            plan.interior_url("http://localhost:4305/tools", 48731, "abc"),
            "http://localhost:4300/?app=interior-design#aplicaciones&link=48731&token=abc",
        )
        with self.assertRaises(LinkError):
            plan.interior_url("http://evil.example/tools/", 1, "t")
        self.assertEqual(plan.link_code(47812, "abc"), "47812:abc")

    def test_link_accepts_the_web_app_in_development(self):
        server = LinkServer("blender", "Blender", {}, web_url="https://lumora.example/tools/")
        self.assertIn("http://127.0.0.1:4300", server.origins)
        self.assertIn("https://lumora.example", server.origins)


if __name__ == "__main__":
    unittest.main()
