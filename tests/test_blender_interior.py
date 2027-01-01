"""Interiorismo → Blender: coordinates, sky, settings, scripts and links (no bpy needed)."""

import base64
import importlib.util
import types
from pathlib import Path
from unittest.mock import patch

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


class PanoramaLinkTest(unittest.TestCase):
    def setUp(self):
        package = types.ModuleType("_panorama_test")
        package.__path__ = [str(Path(__file__).resolve().parents[1] / "blender" / "lumora_blender")]
        sys.modules[package.__name__] = package
        self.addCleanup(sys.modules.pop, package.__name__)
        from _panorama_test import panorama_jobs
        self.jobs = panorama_jobs
        self.addCleanup(self.jobs.clear)

    def test_detached_queue_restarts_at_first_missing_tile(self):
        import json
        import tempfile
        batch = self.jobs.batch
        calls = []
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            batch.write(root, "job", {"views": [{}, {}], "batch": "b"})
            batch.write(root, "state", {"stage": "starting", "index": 0})
            def render(_root, meta, folder, _wait, _progress):
                calls.append(meta["first"])
                for i in range(meta["first"], 512):
                    (folder / f"{i}.jpg").write_bytes(b"jpg")
                    if len(calls) == 1 and i == 15:
                        raise RuntimeError("interrupted")

            with patch.object(batch, "post", side_effect=[OSError(), None, None, None]) as post, patch.object(batch.time, "sleep"):
                with self.assertRaises(RuntimeError):
                    batch.run(root, render)
                batch.run(root, render)
            self.assertEqual(calls, [0, 16, 0])
            self.assertEqual(post.call_args_list[0], post.call_args_list[1])
            self.assertEqual(post.call_args_list[-1].args[1], "render/b/complete")
            self.assertEqual(json.loads((root / "state").read_text())["stage"], "done")
            self.assertFalse((root / "job").exists())

    def test_detached_destinations_are_pinned(self):
        with self.assertRaises(ValueError):
            self.jobs.batch.api_base("https://other.example/api")

    def test_ordered_upload_and_cleanup(self):
        jobs = self.jobs
        data = b"glTF" + (2).to_bytes(4, "little") + (jobs.BLOCK + 12).to_bytes(4, "little") + bytes(jobs.BLOCK)
        first = base64.b64encode(data[:jobs.BLOCK]).decode()
        last = base64.b64encode(data[jobs.BLOCK:]).decode()
        start = {"bytes": len(data), "camera": {}, "blend": "/untrusted"}
        token = jobs.start(start)
        root = jobs._active.root
        self.assertNotIn("untrusted", (root / "scene.json").read_text())
        with self.assertRaises(LinkError):
            jobs.start(start)
        with self.assertRaises(LinkError):
            jobs.cancel({"job": "wrong"})
        with self.assertRaises(LinkError):
            jobs.append({**token, "data": first, "offset": 1})
        jobs.append({**token, "data": first, "offset": 0})
        with self.assertRaises(LinkError):
            jobs.append({**token, "data": first, "offset": 0})
        with patch.object(jobs._Capture, "launch") as launch:
            jobs.append({**token, "data": last, "offset": jobs.BLOCK})
            launch.assert_called_once()
        self.assertEqual((root / "scene.glb").read_bytes(), data)
        jobs.cancel(token)
        self.assertFalse(root.exists())

    def test_resume_and_pause_drain_completed_cells(self):
        jobs = self.jobs
        for offset in (-1, 512, "1", True):
            with self.assertRaises(LinkError):
                jobs.start({"bytes": 20, "camera": {}, "first": offset})
        token = jobs.start({"bytes": 20, "camera": {}, "first": 510})
        self.assertEqual(token["first"], 510)
        job = jobs._active
        job.process = types.SimpleNamespace(poll=lambda: 0)
        for n in [510, 511]:
            (job.root / f"{n}.jpg").write_bytes(str(n).encode())
        with self.assertRaises(LinkError):
            jobs.read({**token, "index": 509})
        cells = jobs.read({**token, "index": 510, "paused": True})["cells"]
        self.assertEqual([base64.b64decode(c) for c in cells], [b"510", b"511"])
        self.assertTrue((job.root / "pause").exists())
        jobs.read({**token, "index": 511, "paused": False})
        self.assertFalse((job.root / "pause").exists())

    def test_reconnect_rotates_the_worker_lease(self):
        jobs = self.jobs
        body = {"bytes": 20, "camera": {}, "resumeKey": "a" * 36}
        first = jobs.start(body)
        worker = jobs._active
        worker.process = types.SimpleNamespace(poll=lambda: 0)
        with self.assertRaisesRegex(LinkError, "PANORAMA_BUSY"):
            jobs.start({**body, "resumeKey": "b" * 36})
        second = jobs.start({**body, "first": 50})
        self.assertTrue(second["attached"])
        self.assertIs(worker, jobs._active)
        with self.assertRaises(LinkError):
            jobs.cancel(first)
        jobs.cancel(second)

    def test_lease_and_worker_exit(self):
        jobs = self.jobs
        token = jobs.start({"bytes": 20, "camera": {}})
        root = jobs._active.root
        jobs._active.touched -= 301
        jobs.expire()
        self.assertFalse(root.exists())
        with self.assertRaises(LinkError):
            jobs.read({**token, "index": 0})
        token = jobs.start({"bytes": 20, "camera": {}})
        jobs._active.process = types.SimpleNamespace(poll=lambda: 1)
        with self.assertRaisesRegex(LinkError, "PANORAMA_RENDER_FAILED"):
            jobs.read({**token, "index": 0})
        self.assertIsNone(jobs._active)


class InteriorPlanTest(unittest.TestCase):
    def test_panorama_16k_covers_the_sphere_in_reader_order(self):
        for i in range(512):
            west, east, south, north = plan.panorama_patch(i)
            self.assertAlmostEqual(east - west, math.pi / 16)
            self.assertAlmostEqual(north - south, math.pi / 16)
            if i % 32:
                self.assertEqual(west, plan.panorama_patch(i - 1)[1])
            if i >= 32:
                self.assertEqual(north, plan.panorama_patch(i - 32)[2])
        self.assertEqual(plan.panorama_patch(0)[0], -math.pi)
        self.assertEqual(plan.panorama_patch(0)[3], math.pi / 2)
        self.assertEqual(plan.panorama_patch(511)[1], math.pi)
        self.assertEqual(plan.panorama_patch(511)[2], -math.pi / 2)
        for i in (-1, 512):
            with self.assertRaises(ValueError):
                plan.panorama_patch(i)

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
