"""IFC builder tests (need IfcOpenShell: pip install ifcopenshell)."""

import os
import tempfile
import unittest

import importlib.util
import sys
from types import ModuleType

# ifc_builder.py has no Blender imports; load it without the add-on package (which needs bpy).
_package = ModuleType("ifc_test_addon")
_package.__path__ = [os.path.join(os.path.dirname(__file__), "..", "blender", "lumora_blender")]
sys.modules[_package.__name__] = _package
ib = importlib.import_module("ifc_test_addon.ifc_builder")
step = importlib.import_module("ifc_test_addon.ifc_step")


def cube(x0, y0, z0, sx, sy, sz):
    v = [
        (x0, y0, z0), (x0 + sx, y0, z0), (x0 + sx, y0 + sy, z0), (x0, y0 + sy, z0),
        (x0, y0, z0 + sz), (x0 + sx, y0, z0 + sz), (x0 + sx, y0 + sy, z0 + sz), (x0, y0 + sy, z0 + sz),
    ]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return v, f


class ClassifyTest(unittest.TestCase):
    def test_names_in_spanish_and_english(self):
        self.assertEqual(ib.classify("Muro_Norte.001"), "IfcWall")
        self.assertEqual(ib.classify("Losa N+3.00"), "IfcSlab")
        self.assertEqual(ib.classify("column-C1"), "IfcColumn")
        self.assertEqual(ib.classify("VIGA V-101"), "IfcBeam")
        self.assertEqual(ib.classify("Muro cortina fachada"), "IfcCurtainWall")
        self.assertEqual(ib.classify("Cube.004"), "IfcBuildingElementProxy")

    def test_explicit_class_wins(self):
        self.assertEqual(ib.classify("Cube", "IfcSlab"), "IfcSlab")
        self.assertEqual(ib.classify("Cube", "beam"), "IfcBeam")
        self.assertEqual(ib.classify("Muro", "IfcInventado"), "IfcWall")


class MetricsTest(unittest.TestCase):
    def test_closed_box(self):
        v, f = cube(0, 0, 0, 2, 3, 4)
        m = ib.mesh_metrics(v, f)
        self.assertAlmostEqual(m["area"], 2 * (6 + 8 + 12))
        self.assertAlmostEqual(m["volume"], 24)
        self.assertTrue(m["closed"])

    def test_open_mesh_has_no_volume(self):
        v, f = cube(0, 0, 0, 1, 1, 1)
        m = ib.mesh_metrics(v, f[:-1])
        self.assertFalse(m["closed"])
        self.assertIsNone(m["volume"])
        self.assertAlmostEqual(m["area"], 5)


def scene():
    wall_v, wall_f = cube(0, 0, 0, 5, 0.2, 2.8)
    slab_v, slab_f = cube(0, 0, 2.8, 5, 4, 0.2)
    col_v, col_f = cube(0, 0, 3.0, 0.3, 0.3, 2.7)
    return {
        "project": "Casa de prueba",
        "objects": [
            {"name": "Muro Norte", "vertices": wall_v, "faces": wall_f, "storey": "Planta baja", "material": "Bloque"},
            {"name": "Losa N+2.80", "vertices": slab_v, "faces": slab_f, "storey": "Planta baja", "material": "Hormigón"},
            {
                "name": "Columna C1",
                "vertices": col_v,
                "faces": col_f,
                "storey": "Planta alta",
                "material": "Hormigón",
                "properties": {"Resistencia": "f'c 240", "Codigo": 7},
            },
        ],
    }


class TakeoffTest(unittest.TestCase):
    def test_tables(self):
        summary, detail = ib.takeoff_tables(scene()["objects"])
        self.assertEqual(summary["columns"][0], "Clase IFC")
        rows = {r[0]: r for r in summary["rows"]}
        self.assertEqual(rows["IfcWall"][1], 1)
        self.assertAlmostEqual(rows["IfcWall"][3], 2.8)
        self.assertEqual(len(detail["rows"]), 3)
        self.assertEqual(detail["rows"][2][:4], ["Columna C1", "IfcColumn", "Planta alta", "Hormigón"])


try:
    import ifcopenshell  # noqa: F401
    import ifcopenshell.util.element as eu
except ImportError:  # pragma: no cover
    ifcopenshell = None


@unittest.skipIf(ifcopenshell is None, "IfcOpenShell is not installed")
class BuildIfcTest(unittest.TestCase):
    def test_stale_calculation_removes_only_previous_structural_properties(self):
        import ifcopenshell.util.element as elements
        source = ib.build_ifc(scene())
        guid = source.by_type("IfcColumn")[0].GlobalId
        original = {"LM.Struct.Status": "PRELIMINARY", "LM.Struct.PuKN": 10., "Code": 42}
        source = ib.merge_bonsai(source, [], {guid: {"props": original}})
        out = ib.merge_bonsai(source, [], {guid: {"props": {"LM.Struct.Status": "STALE"}}})
        p = elements.get_pset(out.by_guid(guid), "Lumora_Propiedades")
        self.assertEqual(p["Code"], 42)
        self.assertNotIn("LM.Struct.PuKN", p)
        self.assertEqual(p["LM.Struct.Status"], "STALE")
        self.assertEqual(elements.get_pset(source.by_guid(guid), "Lumora_Propiedades")["LM.Struct.PuKN"], 10.)

    def test_mixed_export_preserves_source_and_adds_only_loose_meshes(self):
        import ifcopenshell.geom
        source = ib.build_ifc(scene())
        original = source.by_type("IfcWall")[0].GlobalId
        extra = dict(scene()["objects"][2], name="Mueble", storey="Otra colección")
        out = ib.merge_bonsai(source, [extra])
        self.assertEqual(len(source.by_type("IfcElement")), 3)
        self.assertEqual(len(out.by_type("IfcElement")), 4)
        self.assertEqual(out.by_guid(original).Name, "Muro Norte")
        chair = out.by_type("IfcFurniture")[0]
        self.assertEqual(eu.get_psets(chair)["Lumora_Propiedades"]["Codigo"], 7)
        self.assertTrue(ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), chair).geometry.verts)


    def test_edit_bonsai_copy_without_changing_source(self):
        import ifcopenshell.geom
        source = ib.build_ifc(scene())
        guid = source.by_type("IfcColumn")[0].GlobalId
        out = ib.merge_bonsai(source, [], {guid: {
            "class": "IfcBeam", "level": "Nueva planta", "elevation": 3.,
            "props": {"Codigo": 15, "Aprobado": True},
        }})
        self.assertTrue(source.by_guid(guid).is_a("IfcColumn"))
        self.assertEqual(eu.get_container(source.by_guid(guid)).Name, "Planta alta")
        self.assertEqual(eu.get_psets(source.by_guid(guid))["Lumora_Propiedades"]["Codigo"], 7)
        beam = out.by_guid(guid)
        self.assertTrue(beam.is_a("IfcBeam"))
        self.assertEqual(eu.get_container(beam).Name, "Nueva planta")
        self.assertEqual(eu.get_psets(beam)["Lumora_Propiedades"]["Codigo"], 15)
        self.assertTrue(eu.get_psets(beam)["Lumora_Propiedades"]["Aprobado"])
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        shape = ifcopenshell.geom.create_shape(settings, beam)
        self.assertAlmostEqual(min(shape.geometry.verts[2::3]), 3.)

    def test_technical_manufacturer_psets_and_control_both_writers(self):
        import ifcopenshell.validate
        source=scene()
        props=[dict(group="Pset_ManufacturerTypeInformation",name="Manufacturer",value="Proveedor",type="TEXT"),
               dict(group="Pset_ManufacturerOccurrence",name="SerialNumber",value="00017",type="TEXT"),
               dict(group="Pset_ManufacturerOccurrence",name="AcquisitionDate",value="2026-01-20",type="TEXT")]
        sheet=dict(discipline="Estructuras",results={},spec=dict(code="E01",title="Columna",standard="PRIVADA",unit="u",
            sections=[dict(key="SCOPE",content="a"*400,properties=props)],quality=[dict(id="a",test="Recepción")]))
        source["objects"][2]["technical"]=sheet
        for f in (ib.build_ifc(source),ifcopenshell.file.from_string(step.export(source).decode("ascii"))):
            log=ifcopenshell.validate.json_logger()
            ifcopenshell.validate.validate(f,log)
            self.assertEqual(log.statements,[])
            p=eu.get_psets(f.by_type("IfcColumn")[0])
            self.assertEqual(p["Pset_ManufacturerTypeInformation"]["Manufacturer"],"Proveedor")
            self.assertEqual(p["Pset_ManufacturerOccurrence"]["SerialNumber"],"00017")
            self.assertEqual(p["Lumora_ControlCalidad"]["1. Estado"],"Pendiente")
            self.assertEqual(p["Lumora_Especificacion"]["1. SCOPE"],"a"*400)

    def test_dependency_free_ifc_preserves_world_geometry_and_properties(self):
        import ifcopenshell.geom
        import ifcopenshell.validate

        source = scene()
        source["project"] = "Edificio Ñ 'Norte'"
        f = ifcopenshell.file.from_string(step.export(source).decode("ascii"))
        log = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(f, log)
        self.assertEqual(log.statements, [])
        self.assertEqual(f.by_type("IfcProject")[0].Name, source["project"])
        column = f.by_type("IfcColumn")[0]
        self.assertEqual(eu.get_container(column).Elevation, 3.0)
        self.assertEqual(eu.get_material(column).Name, "Hormigón")
        self.assertEqual(eu.get_psets(column)["Lumora_Propiedades"]["Resistencia"], "f'c 240")
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        shape = ifcopenshell.geom.create_shape(settings, column)
        self.assertAlmostEqual(min(shape.geometry.verts[2::3]), 3.0)
        self.assertAlmostEqual(max(shape.geometry.verts[2::3]), 5.7)

    def test_add_missing_style_on_copy_and_preserve_authored_styles(self):
        original = ib.build_ifc(scene())
        guid = original.by_type("IfcSlab")[0].GlobalId
        red = ib.merge_bonsai(original, [], {guid: {"surface": ("Terracota", (1., 0., 0., 1.))}})
        self.assertFalse(original.by_type("IfcStyledItem"))
        changed = ib.merge_bonsai(red, [], {guid: {"surface": ("Otro", (0., 0., 1., 1.))}})
        self.assertEqual([s.Name for s in changed.by_type("IfcStyledItem")], ["Terracota"])

    def test_texture_is_self_contained_and_reuses_one_image_in_both_writers(self):
        import ifcopenshell.validate
        from ifc_test_addon.ifc_texture import Texture
        tex = Texture(2, 1, bytes([255, 0, 0, 0, 0, 255]), True)
        wall = dict(scene()["objects"][0], vertices=[(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)],
                    faces=[(0, 1, 2)], face_materials=[0], surfaces={0: ("Mosaico", (.5, .5, .5, 1.))},
                    uvs={0: (tex, ((0., 0.), (1., 0.), (0., 1.)))})
        data = dict(scene(), objects=[wall, dict(wall, name="Muro B")])
        for raw in (ib.build_ifc(data).to_string(), step.export(data).decode("ascii")):
            f = ifcopenshell.file.from_string(raw)
            log = ifcopenshell.validate.json_logger()
            ifcopenshell.validate.validate(f, log)
            self.assertFalse(log.statements, str(log.statements)[:300])
            self.assertEqual(len(f.by_type("IfcWall")), 2)
            self.assertEqual([t.URLReference for t in f.by_type("IfcImageTexture")], [tex.uri()])
            maps = f.by_type("IfcIndexedTriangleTextureMap")
            self.assertEqual(len(maps), 4)
            for mapping in maps:
                self.assertEqual(len(mapping.TexCoordIndex), len(mapping.MappedTo.CoordIndex))
                self.assertTrue(mapping.MappedTo.StyledByItem)
            self.assertEqual(len(wall["vertices"]), 3)

    def test_material_groups_and_light_sources_in_both_writers(self):
        import ifcopenshell.geom
        import ifcopenshell.validate
        data = scene()
        wall = data["objects"][0]
        wall["surfaces"] = {0: ("Rojo", (1., 0., 0., 0.75)), 1: ("Azul", (0., 0., 1., 1.))}
        wall["face_materials"] = [0, 1, 1, 1, 1, 1]
        data["lights"] = [
            dict(name=kind, type=kind, position=(2., 1., 3.), direction=(0., 0., -1.),
                 color=(1., .9, .8), energy=100., size=2., radius=5., spread=.5, blend=.25)
            for kind in ("SUN", "POINT", "SPOT", "AREA")
        ]
        for f in (ib.build_ifc(data), ifcopenshell.file.from_string(step.export(data).decode("ascii"))):
            log = ifcopenshell.validate.json_logger()
            ifcopenshell.validate.validate(f, log)
            self.assertEqual(log.statements, [])
            self.assertEqual(len(f.by_type("IfcLightSource")), 4)
            self.assertEqual(len(f.by_type("IfcLightFixture")), 4)
            self.assertEqual(len(f.by_type("IfcWall")), 1)
            result = f.by_type("IfcWall")[0]
            parts = result.Representation.Representations[0].Items
            self.assertEqual([len(p.Faces) for p in parts], [1, 5])
            red, blue = [p.StyledByItem[0].Styles[0].Styles[0] for p in parts]
            self.assertEqual(red.Transparency, .25)
            self.assertEqual(blue.SurfaceColour.Blue, 1.)
            shape = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), result)
            self.assertEqual(len(set(shape.geometry.material_ids)), 2)

    def test_build_and_reopen(self):
        f = ib.build_ifc(scene())
        self.assertEqual(f.schema, "IFC4")
        self.assertEqual(f.by_type("IfcProject")[0].Name, "Casa de prueba")
        storeys = sorted(f.by_type("IfcBuildingStorey"), key=lambda s: s.Elevation)
        self.assertEqual([s.Name for s in storeys], ["Planta baja", "Planta alta"])
        self.assertEqual([s.Elevation for s in storeys], [0.0, 3.0])
        self.assertEqual(len(f.by_type("IfcWall")), 1)
        self.assertEqual(len(f.by_type("IfcSlab")), 1)
        column = f.by_type("IfcColumn")[0]
        self.assertEqual(eu.get_container(column).Name, "Planta alta")
        self.assertEqual(eu.get_material(column).Name, "Hormigón")
        self.assertEqual(len(f.by_type("IfcMaterial")), 2)
        psets = eu.get_psets(column)
        self.assertEqual(psets["Lumora_Propiedades"]["Codigo"], 7)
        self.assertAlmostEqual(psets["Qto_LumoraCantidades"]["GrossVolume"], 0.243, places=3)
        self.assertEqual(psets["Lumora_Origen"]["NombreOriginal"], "Columna C1")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "casa.ifc")
            f.write(path)
            again = ifcopenshell.open(path)
            self.assertEqual(len(again.by_type("IfcBuildingElement")), 3)

    def test_geometry_is_placed_in_world(self):
        import ifcopenshell.geom

        f = ib.build_ifc(scene())
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        column = f.by_type("IfcColumn")[0]
        shape = ifcopenshell.geom.create_shape(settings, column)
        verts = shape.geometry.verts
        zs = verts[2::3]
        self.assertAlmostEqual(min(zs), 3.0, places=4)
        self.assertAlmostEqual(max(zs), 5.7, places=4)

    def test_empty_scene(self):
        with self.assertRaisesRegex(RuntimeError, "NO_ELEMENTS"):
            ib.build_ifc({"objects": []})


class RevisionIdentityTest(unittest.TestCase):
    def test_stable_ids_across_backends_and_geometry_edits(self):
        import ifcopenshell
        import ifcopenshell.util.element as eu
        data = scene()
        data["objects"][0]["properties"] = {
            "Revit.IfcGUID": "1mnD2VT3z2S9D7o0sWZ__9", "Revit.Category": "Muros",
            "Revit.Family": "Fachada O'Brien", "Revit.Type": "Exterior 200 mm",
            "Revit.Manufacturer": "Taller Sur", "Revit.Copyright": "© Pérez",
            "Revit.LicenseType": "Uso en proyecto",
        }
        def ids(model):
            return {o.is_a(): o.GlobalId for k in ("IfcElement", "IfcProject", "IfcSpatialStructureElement")
                    for o in model.by_type(k)}
        first = ib.build_ifc(data)
        data["objects"][0]["name"] = "Muro renombrado"
        data["objects"][0]["vertices"] = [(x+2,y,z) for x,y,z in data["objects"][0]["vertices"]]
        data["objects"].reverse()
        for model in (first,ib.build_ifc(data),ifcopenshell.file.from_string(step.export(data).decode("ascii"))):
            self.assertEqual(ids(first), ids(model))
            wall = model.by_type("IfcWall")[0]
            self.assertEqual(wall.GlobalId, "1mnD2VT3z2S9D7o0sWZ__9")
            props = eu.get_pset(wall, "Lumora_Revit")
            self.assertEqual([props[k] for k in ("Categoria","Familia","Tipo","Fabricante",
                                                 "Derecho de Autor","Tipo de Licencia")],
                             ["Muros","Fachada O'Brien","Exterior 200 mm","Taller Sur","© Pérez","Uso en proyecto"])
            self.assertFalse(eu.get_pset(model.by_type("IfcColumn")[0],"Lumora_Revit"))

    def test_revit_bar_and_coupler_identity_and_classes(self):
        import ifcopenshell
        import ifcopenshell.util.element as eu
        data = scene()
        expected = {"IfcReinforcingBar": ("Armaduras", "Barra", "T16"),
                    "IfcMechanicalFastener": ("Acopladores", "Manguito", "M16")}
        for obj, (kind, values) in zip(data["objects"], expected.items()):
            obj.update(ifc_class=kind, properties=dict(zip(("Revit.Category","Revit.Family","Revit.Type"),values)))
        for model in (ib.build_ifc(data), ifcopenshell.file.from_string(step.export(data).decode("ascii"))):
            for kind, values in expected.items():
                element, = model.by_type(kind)
                self.assertEqual(len(element), 11 if kind == "IfcMechanicalFastener" else 14)
                fields = eu.get_pset(element,"Lumora_Revit")
                self.assertEqual(tuple(fields[k] for k in ("Categoria","Familia","Tipo")), values)

    def test_duplicate_references_are_distinct_and_repeatable(self):
        from copy import deepcopy
        data = scene()
        first = ib.build_ifc(data).by_type("IfcWall")[0].GlobalId
        data["objects"].append(deepcopy(data["objects"][0]))
        walls = [e.GlobalId for e in ib.build_ifc(data).by_type("IfcWall")]
        self.assertIn(first,walls)
        self.assertEqual(len(set(walls)),2)
        self.assertEqual(walls, [e.GlobalId for e in ib.build_ifc(data).by_type("IfcWall")])


if __name__ == "__main__":
    unittest.main()
