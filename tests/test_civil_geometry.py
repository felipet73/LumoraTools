"""Cross-reader checks using the two .NET LandXML fixtures and ordinary LandXML curves."""

import importlib
import math
from pathlib import Path
import sys
from types import ModuleType
import unittest
import xml.etree.ElementTree as ET

package = ModuleType("linear_test_addon")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "blender" / "lumora_blender")]
sys.modules[package.__name__] = package
geo = importlib.import_module("linear_test_addon.site_geometry")
civil = importlib.import_module("linear_test_addon.site_civil")
root = Path(__file__).parent / "coordination"


class Civil(unittest.TestCase):
    def test_drawing_identity_and_sections(self):
        revisions = []
        for i in (1, 2):
            parts, info = geo.landxml((root / f"Avenida-R{i}.xml").read_bytes())
            self.assertTrue(info["drawing"])
            self.assertEqual(info["ignored"], 0)
            self.assertEqual(len(parts), 9)
            revisions.append({p.key: p for p in parts})
        before, after = revisions
        self.assertEqual(before.keys(), after.keys())
        self.assertEqual(
            {k for k in before if before[k] != after[k]},
            {"PROFILE/B1", "CORRIDOR/C1", "NETWORK/E1", "NETWORK/D2"},
        )
        self.assertEqual(before["PROFILE/B1"].civil["parent"], "AXIS/A1")
        self.assertEqual(civil.summary(after["PROFILE/B1"])["civil"]["profile"][30], [1030, 2810.85])
        self.assertEqual(after["NETWORK/E1"].civil["end"], "D2")
        self.assertEqual(after["NETWORK/E1"].civil["diameter"], 0.4)
        self.assertNotIn((60, 61), after["CORRIDOR/C1"].edges)
        self.assertEqual(len(civil.outline(before["CORRIDOR/C1"], 12)), 2)

    def test_curve_in_feet_and_partial_grade(self):
        xml = b"""<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">
        <Units><Imperial linearUnit="foot"/></Units>
        <Alignments><Alignment name="Road" staStart="100"><CoordGeom>
        <Curve rot="ccw"><Start>0 10</Start><Center>0 0</Center><End>10 0</End></Curve>
        </CoordGeom><Profile name="L">
        <ProfAlign name="G"><PVI>102 10</PVI><PVI>110 12</PVI></ProfAlign>
        <ProfAlign name="Outside"><PVI>99 0</PVI><PVI>104 1</PVI></ProfAlign>
        </Profile></Alignment></Alignments></LandXML>"""
        (axis, grade), info = geo.landxml(xml)
        self.assertEqual(info["ignored"], 1)
        self.assertEqual(grade.civil["kind"], "grade")
        self.assertAlmostEqual(grade.civil["stations"][0], 102 * 0.3048)
        self.assertAlmostEqual(grade.points[0][2], 3.048)
        self.assertAlmostEqual(grade.points[-1][2], 3.6576)
        self.assertLess(
            math.dist(axis.points[len(axis.points) // 2], (3.048 / math.sqrt(2), 3.048 / math.sqrt(2), 0)),
            0.04,
        )
        self.assertAlmostEqual(axis.civil["stations"][-1], (100 + 5 * math.pi) * 0.3048)

    def test_renamed_and_duplicate_handles(self):
        raw = (root / "Avenida-R1.xml").read_bytes()
        parts, _ = geo.landxml(raw.replace(b"Avenida", b"Via"))
        self.assertEqual(parts[0].key, "AXIS/A1")
        self.assertEqual(parts[0].name, "Via")
        with self.assertRaisesRegex(ValueError, "SITE_ID"):
            geo.landxml(raw.replace(b'oID="B2"', b'oID="B1"'))

    def test_network_without_alignment_or_tin(self):
        data = ET.parse(root / "Avenida-R1.xml").getroot()
        data.remove(data.find(geo.NS + "Alignments"))
        data.find(geo.NS + "Units/*").set("linearUnit", "millimeter")
        parts, _ = geo.landxml(ET.tostring(data))
        self.assertEqual(len(parts), 6)
        self.assertAlmostEqual(parts[1].civil["diameter"], 0.0004)
        self.assertEqual(len(civil.geometry(parts[1])[2]), 16)
        self.assertEqual(len(civil.geometry(parts[-1])[1]), 3)
        with self.assertRaises(ValueError):
            civil._network(dict(kind="pipe", id="Q", name="P", paths=[[[1, 1, 1], [1, 2, math.nan]]]), 1)

    def test_no_bridge_over_missing_station(self):
        data = ET.parse(root / "Avenida-R1.xml").getroot()
        line = data.find(".//" + geo.NS + "Line")
        line.set("length", "25")
        parts, info = geo.landxml(ET.tostring(data))
        self.assertEqual(info["ignored"], 1)
        self.assertTrue(all(not p.key.startswith(("AXIS", "PROFILE")) for p in parts))
