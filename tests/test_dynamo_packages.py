"""Packaging checks use synthetic DLL markers: host execution is a separate Windows check."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("package_dynamo", ROOT / "scripts/package_dynamo.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class DynamoPackagesTests(unittest.TestCase):
    def prepare(self, root, name):
        out = root / "dynamo/src" / name / "bin/Release/net10.0-windows"
        out.mkdir(parents=True)
        for file in [name + ".dll", name + ".xml", "Lumora.Dynamo.Core.dll", "Lumora.Dynamo.Core.xml", "RevitAPI.dll", "DynamoServices.dll", "AcMgd.dll"]:
            (out / file).write_bytes(b"synthetic")
        config = root / "dynamo/packages" / name
        config.mkdir(parents=True)
        (config / "pkg.json").write_text((ROOT / "dynamo/packages" / name / "pkg.json").read_text())
        (root / "dynamo/examples").mkdir(exist_ok=True)
        (root / "dynamo/examples" / (name + ".ds")).write_text("run = false;")
        (root / "dynamo/README.md").write_text("Test")
        return out

    def test_packages_include_only_our_libraries_and_correct_host_metadata(self):
        for name, host in [("LumoraDynRvt", "Revit"), ("LumoraDynCivil", "Civil 3D")]:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                self.prepare(root, name)
                archive = module.package(name, root / "dist", root=root)
                with zipfile.ZipFile(archive) as z:
                    names = z.namelist()
                    self.assertEqual(len([n for n in names if n.endswith(".dll")]), 2)
                    self.assertIn(name + "/bin/" + name + ".dll", names)
                    self.assertFalse(any("RevitAPI" in n or "DynamoServices" in n or "AcMgd" in n for n in names))
                    manifest = json.loads(z.read(name + "/pkg.json"))
                    self.assertEqual(manifest["host_dependencies"], [host])
                    self.assertEqual(manifest["node_libraries"], [name + ", Version=0.1.0.0, Culture=neutral, PublicKeyToken=null"])

    def test_missing_build_does_not_produce_an_installable_looking_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            out = self.prepare(root, "LumoraDynRvt")
            (out / "LumoraDynRvt.dll").unlink()
            with self.assertRaises(FileNotFoundError):
                module.package("LumoraDynRvt", root / "dist", root=root)
            self.assertFalse((root / "dist").exists())

    def test_examples_do_not_enable_sending_or_embed_credentials(self):
        for name in module.PACKAGES:
            text = (ROOT / "dynamo/examples" / (name + ".ds")).read_text()
            self.assertIn(', false);', text)
            self.assertNotIn('lmn_', text)
            self.assertIn('Session.FromEnvironment', text)


if __name__ == "__main__":
    unittest.main()
