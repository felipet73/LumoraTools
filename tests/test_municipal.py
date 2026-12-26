"""Numerical detailing and dossier contracts. No Blender, network or CSI required."""

import json
import math
import sys
import unittest
from importlib import import_module
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).parent))
from test_frame import bay, fe, geo

steel = import_module("analytical_addon.reinforcement")
docs = import_module("analytical_addon.municipal")
builder = import_module("analytical_addon.ifc_builder")


class SteelDetail(unittest.TestCase):
    def test_corners_once_and_nominal_mass(self):
        part = next(p for p in bay() if p["kind"] == "IfcColumn")
        c = steel.layout(part, dict(faces=4, side=2, vertical_d=20, tie=8))
        self.assertEqual(len(set(c["bars"])), 12)
        self.assertEqual(len(c["bars"]), 12)
        bars, ties = steel.schedule(c)
        self.assertAlmostEqual(bars[-1], 7850 * math.pi * 0.01**2 * 12 * 2.92)
        self.assertAlmostEqual(ties[3], 4 * 0.312)
        self.assertTrue(all(d == 20 for _, d, *_ in c["bars"]))

    def test_rib_axis_offset_and_opposite_exact_zones(self):
        part = dict(name="Nervio 5", lo=[0, 0, 0], hi=[0.22, 4, 0.32], kind=builder.classify("Nervio 5"))
        c = steel.layout(part, dict(tie=8, start_n=3, start_pitch=100, end_n=4, end_pitch=125, pitch=180))
        self.assertEqual((c["axis"], c["kind"]), (1, "Nervio"))
        pts = c["stations"]
        self.assertEqual(pts[:3], [50, 150, 250])
        self.assertEqual(pts[-4:], [3575, 3700, 3825, 3950])
        self.assertEqual(len(set(pts)), len(pts))
        self.assertLessEqual(max(b - a for a, b in zip(pts, pts[1:])), 180)
        first = next(steel.paths(c, [0, 1]))[2]
        self.assertAlmostEqual(first[0][0], -0.04)
        self.assertAlmostEqual(first[1][0], -3.96)
        self.assertAlmostEqual(first[0][2], 0.056)

    def test_reject_congestion_and_impossible_cover(self):
        part = next(p for p in bay() if p["kind"] == "IfcBeam")
        for args in [
            dict(offset=28),
            dict(start_n=80),
            dict(start_n=0),
            dict(top=40),
            dict(pitch=8),
            dict(tie=-1),
            dict(start_pitch=1),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                steel.layout(part, args)


class Dossier(unittest.TestCase):
    def setUp(self):
        parts = bay()
        m = geo.generate(parts)
        m.update(input={"parts": parts}, format="lumora-frame/1", basis=[1.0, 0.0])
        fe.solve(m)
        self.model = m
        self.part = next(p for p in m["parts"] if p["kind"] == "IfcBeam")
        self.template = dict(docs.EXAMPLE, common=["Común"], openBim=["Modelo"], traditional=["Papel"])

    def export(self, mode, d=14):
        steel_set = {self.part["name"]: steel.layout(self.part, dict(top_d=d))}
        raw = docs.package(
            self.model, steel_set, self.template, mode, "Ático (A) / prueba", notes={"Papel": "A-01"}
        )
        return ZipFile(BytesIO(raw))

    def test_profiles(self):
        for wrong in [
            dict(schema="unsupported"),
            dict(common=["modelo"]),
            dict(source=""),
            dict(extra=1),
            dict(openBim=[], common=[]),
        ]:
            with self.assertRaises(ValueError):
                docs.profile(dict(self.template, **wrong))

    def test_routes_and_revisions(self):
        with self.export("TRADITIONAL") as z:
            self.assertNotIn("estructura.ifc", z.namelist())
            self.assertNotIn("analisis.json", z.namelist())
            doc = json.loads(z.read("expediente.json"))
            self.assertEqual(doc["requirements"][-1], dict(title="Papel", reference="A-01"))
            self.assertEqual(doc["status"], "DRAFT")
            for path in ("planos.pdf", "memoria.pdf", "00-control.pdf"):
                data = z.read(path)
                self.assertTrue(data.startswith(b"%PDF-"))
                pos = int(data.split(b"startxref\n")[-1].splitlines()[0])
                self.assertEqual(data[pos : pos + 4], b"xref")
        with self.export("TRADITIONAL", 16) as z:
            doc2 = json.loads(z.read("expediente.json"))
            self.assertNotEqual(doc["revision"], doc2["revision"])
            self.assertEqual(doc["analysis"], doc2["analysis"])
        with self.export("OPEN_BIM") as z:
            import ifcopenshell
            import ifcopenshell.geom

            data = json.loads(z.read("expediente.json"))
            self.assertEqual([it["title"] for it in data["requirements"]], ["Común", "Modelo"])
            self.assertEqual(json.loads(z.read("analisis.json"))["revision"], doc["analysis"])
            model = ifcopenshell.file.from_string(z.read("estructura.ifc").decode())
            bars = model.by_type("IfcReinforcingBar")
            plan = json.loads(z.read("armado.json"))[self.part["name"]]
            self.assertEqual(len(bars), len(plan["bars"]) + len(plan["stations"]))
            self.assertEqual(len({bar.GlobalId for bar in bars}), len(bars))
            self.assertLess(len(model.by_type("IfcRepresentationMap")), len(bars))
            from ifcopenshell.util.placement import get_local_placement
            import numpy as np

            for bar, (_, _, points) in zip(bars, steel.paths(steel.layout(self.part, {}), [1, 0])):
                np.testing.assert_allclose(
                    get_local_placement(bar.ObjectPlacement)[:3, 3], points[0], atol=1e-7
                )
            for bar in (bars[0], bars[-1]):
                self.assertEqual(bar.Decomposes[0].RelatingObject.Name, self.part["name"])
                shape = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), bar)
                self.assertGreater(len(shape.geometry.verts), 0)
