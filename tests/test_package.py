"""The packages vendor Lumora Link and import without the repository on the path."""

import os
from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import package  # noqa: E402


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paths = {os.path.basename(p): p for p in package.build()}

    def test_contents(self):
        with zipfile.ZipFile(self.paths["lumora_blender.zip"]) as zf:
            names = zf.namelist()
        self.assertIn("lumora_blender/__init__.py", names)
        self.assertIn("lumora_blender/blender_manifest.toml", names)
        self.assertIn("lumora_blender/web_pane.py", names)
        self.assertIn("lumora_blender/bim.py", names)
        self.assertIn("lumora_blender/model_revision.py", names)
        for module in ("municipal", "municipal_panel", "reinforcement", "steel_checks", "steel_capacity", "frame_stability", "steel_biaxial", "steel_resize", "resize_panel", "steel_detail", "steel_shapes", "rebar_panel", "structural_sheets", "sheet_pdf"):
            self.assertIn(f"lumora_blender/{module}.py", names)
        self.assertIn("lumora_blender/connector_resume.py", names)
        self.assertIn("lumora_blender/revit_exchange.py", names)
        self.assertIn("lumora_blender/revit_history.py", names)
        self.assertIn("lumora_blender/revit_rfa.py", names)
        self.assertIn("lumora_blender/cad_live.py", names)
        self.assertIn("lumora_blender/cad_live_geometry.py", names)
        self.assertIn("lumora_blender/cad_stretch.py", names)
        for module in ("cad_route", "cad_routing", "cad_clearance", "cad_fabrication", "cad_water", "cad_hydraulics"):
            self.assertIn(f"lumora_blender/{module}.py", names)
        self.assertIn("lumora_blender/bim_resources.py", names)
        self.assertIn("lumora_blender/bim_relink.py", names)
        self.assertIn("lumora_blender/bim_preview_area.py", names)
        self.assertIn("lumora_blender/bim_preview_groups.py", names)
        self.assertIn("lumora_blender/bim_group_sync.py", names)
        self.assertIn("lumora_blender/lumora_link/bridge.py", names)
        self.assertFalse(any("__pycache__" in n for n in names))
        with zipfile.ZipFile(self.paths["lumora_sketchup.rbz"]) as zf:
            self.assertEqual(
                sorted(zf.namelist()),
                [
                    "lumora_sketchup.rb",
                    "lumora_sketchup/bridge.rb",
                    "lumora_sketchup/icons/lumora.svg",
                    "lumora_sketchup/main.rb",
                ],
            )

    def test_archicad_runs_from_the_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(self.paths["lumora_archicad.zip"]) as zf:
                zf.extractall(tmp)
            code = "from lumora_archicad.link import LinkServer; import lumora_archicad.link as l; print(l.__name__, LinkServer.__module__)"
            out = subprocess.run(
                [sys.executable, "-E", "-s", "-c", code], cwd=tmp, capture_output=True, text=True, check=True
            ).stdout
            self.assertIn("lumora_archicad.lumora_link.bridge", out)
            help_out = subprocess.run(
                [sys.executable, "-E", "-s", "-m", "lumora_archicad", "--help"], cwd=tmp, capture_output=True, text=True, check=True
            ).stdout
            self.assertIn("--publisher-set", help_out)

    def test_web_pane_bounds_match_scaled_client_area(self):
        spec = spec_from_file_location("web_pane", os.path.join(ROOT, "blender", "lumora_blender", "web_pane.py"))
        web_pane = module_from_spec(spec)
        spec.loader.exec_module(web_pane)
        self.assertEqual(web_pane.viewport_bounds((1600, 900), (2000, 1125), (80, 120, 880, 650)),
                         [100, 162, 1100, 813])
        self.assertEqual(web_pane.viewport_bounds((1000, 800), (1000, 800), (0, 20, 300, 700)),
                         [0, 80, 300, 700])
        self.assertIsNone(web_pane.viewport_bounds((1000, 800), (0, 0), (0, 20, 400, 700)))

    def test_windows_command_packages_the_embedded_pane_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            host = Path(tmp) / "publish"
            host.mkdir()
            for name in ("Lumora.Blender.WebView.exe", "Lumora.Blender.WebView.dll",
                         "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll", "coreclr.dll"):
                (host / name).touch()
            dist = Path(tmp) / "dist"
            with (patch.object(package, "DIST", dist),
                  patch.object(package.sys, "platform", "win32"),
                  patch.object(package.platform, "machine", return_value="AMD64"),
                  patch.object(package, "publish_webview", return_value=host) as publish,
                  redirect_stdout(StringIO()) as output):
                package.main([])
            publish.assert_called_once()
            self.assertIn("lumora_blender_windows_x64.zip", output.getvalue())
            self.assertFalse((dist / "lumora_blender.zip").exists())
            with zipfile.ZipFile(dist / "lumora_blender_windows_x64.zip") as zf:
                self.assertIn("lumora_blender/webview/Lumora.Blender.WebView.exe", zf.namelist())


if __name__ == "__main__":
    unittest.main()
