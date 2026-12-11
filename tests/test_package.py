"""The packages vendor Lumora Link and import without the repository on the path."""

import os
import subprocess
import sys
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
