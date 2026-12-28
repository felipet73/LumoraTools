"""Coordinate, identity and take-off checks independent of Blender."""
import importlib
import math
from pathlib import Path
import sys
from types import ModuleType
import unittest

package = ModuleType("site_test_addon")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "blender" / "lumora_blender")]
sys.modules[package.__name__] = package
geo = importlib.import_module("site_test_addon.site_geometry")
dxf = importlib.import_module("site_test_addon.site_dxf")
data = Path(__file__).parent / "coordination"


class Coordination(unittest.TestCase):
    def test_civil_export(self):
        parts, info = geo.landxml((data/"Terreno-R1.xml").read_bytes())
        self.assertEqual(info["unit"], "meter")
        self.assertTrue(info["drawing"])
        self.assertEqual([p.key for p in parts], ["TIN/A1", "TIN/B2"])
        self.assertEqual(parts[1].points[0], (785327.1, 9978117.65, 2810))
        self.assertAlmostEqual(parts[1].measure()["footprint"], 288)
        for part in parts:
            self.assertIsNone(part.measure()["volume"])

    def test_fill_both_sides_and_hole(self):
        for rev, net in ((1, 0), (2, 72)):
            parts, _ = geo.landxml((data/f"Terreno-R{rev}.xml").read_bytes())
            q = geo.earthwork(*parts)
            self.assertAlmostEqual(q["net"], net)
            if rev == 1:
                self.assertAlmostEqual(q["cut"], 70.2)
                self.assertAlmostEqual(q["fill"], 70.2)
            self.assertAlmostEqual(geo.earthwork(*parts[::-1])["cut"], q["fill"])
            parts[1].faces.pop()
            with self.assertRaisesRegex(ValueError, "SITE_DOMAIN"):
                geo.earthwork(*parts)

    def test_identity_and_orientation(self):
        groups, info = dxf.read((data/"Estructura-R1.dxf").read_bytes())
        self.assertEqual(info["unit"], "millimeter")
        self.assertEqual(len({g.key for g in groups}), 5)
        self.assertAlmostEqual(groups[1].points[0][0], 6)
        self.assertAlmostEqual(min(p[1] for p in groups[1].points), -.4)
        for part in groups[:-1]:
            self.assertAlmostEqual(part.measure()["volume"], .36)
        self.assertIsNone(groups[-1].measure()["volume"])
        groups[0].faces[0] = groups[0].faces[0][::-1]
        self.assertIsNone(groups[0].measure()["volume"])

    def test_unsupported_and_missing_units(self):
        raw = (data/"Estructura-R1.dxf").read_bytes()
        raw = raw.replace(b"$INSUNITS", b"$OTHER")
        with self.assertRaisesRegex(ValueError, "SITE_UNITS"):
            dxf.read(raw)
        self.assertTrue(dxf.read(raw, "millimeter")[1]["manualUnit"])
        with self.assertRaisesRegex(ValueError, "SITE_SOLID"):
            dxf.read(raw.replace(b"3DFACE",b"3DSOLID"), "meter")
        with self.assertRaisesRegex(ValueError, "SITE_BLOCK"):
            dxf.read(raw.replace(b"INSERT\n5",b"INSERT\n70\n3\n5"), "meter")

    def test_reject_malformed_or_incomplete_surfaces(self):
        raw = (data/"Terreno-R1.xml").read_bytes()
        for value in (b"<!DOCTYPE a>"+raw, raw.replace(b"meter", b"unknown"),
                      raw.replace(b'id="2"',b'id="1"'), raw.replace(b'2809.1',b'nan')):
            with self.assertRaises(ValueError):
                geo.landxml(value)

    def test_shared_does_not_apply_north_twice(self):
        angle = math.radians(26)
        c,s = math.cos(angle),math.sin(angle)
        frame = dict(origin=(813415,9876124,2813),x=(c,s),y=(-s,c))
        for x,y,z in ((0,0,0), (123,-500,.25), (30,40,-3)):
            q = geo.local(frame,(813415+c*x-s*y,9876124+s*x+c*y,2813+z))
            self.assertLess(math.dist(q,(x,y,z)),1e-8)

    def test_native_instance_paths_and_unloaded_reference(self):
        reader = importlib.import_module("site_test_addon.site_solids")
        parts, info = reader.read((data/"Pilares-R1.lmcad").read_bytes())
        self.assertEqual(info["ignored"],1)
        self.assertEqual([p.key for p in parts],["SOLID/AA","SOLID/10/BB","SOLID/20/BB"])
        self.assertEqual(info["references"][parts[1].key],info["references"][parts[2].key])
        for part in parts:
            self.assertAlmostEqual(part.measure()["volume"], .36)
        later, _ = reader.read((data/"Pilares-R2.lmcad").read_bytes())
        self.assertEqual([p.key for p in parts],[p.key for p in later])

    def test_reject_tampered_mesh(self):
        import json
        reader = importlib.import_module("site_test_addon.site_solids")
        old = json.loads((data/"Pilares-R1.lmcad").read_bytes())
        old["solids"][1]["path"]="aa"
        with self.assertRaisesRegex(ValueError, "SITE_ID"):
            reader.read(json.dumps(old).encode())
        old["solids"][1]["path"]="AB"
        old["solids"][0]["faces"][0][1]=-1
        with self.assertRaises(ValueError):
            reader.read(json.dumps(old).encode())
