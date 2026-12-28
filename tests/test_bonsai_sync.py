"""Run property reconciliation in CI without requiring Blender or the Bonsai UI."""
import importlib
from importlib.util import find_spec
from pathlib import Path
import sys
from types import ModuleType
import unittest

pkg = ModuleType("bonsai_sync_test")
pkg.__path__ = [str(Path(__file__).resolve().parents[1] / "blender/lumora_blender")]
sys.modules[pkg.__name__] = pkg
data = importlib.import_module("bonsai_sync_test.revit_ifc_data")


@unittest.skipUnless(find_spec("ifcopenshell"), "Requires IfcOpenShell")
class RevitRevisions(unittest.TestCase):
    def setUp(self):
        import ifcopenshell.api.project
        import ifcopenshell.api.root
        import ifcopenshell.api.unit
        import ifcopenshell.api.pset
        from ifcopenshell.util.element import get_pset
        self.get = get_pset
        api = self.api = ifcopenshell.api
        f = self.f = api.project.create_file(version="IFC4")
        api.root.create_entity(f, ifc_class="IfcProject")
        api.unit.assign_unit(f)
        self.wall = api.root.create_entity(f, ifc_class="IfcWall")
        self.base = {}
        self.a = dict(name="Marca", display="A")
        self.b = dict(name="Código", display="B")
        self.apply([self.a, self.b], {"Length": 2.5, "Area": 3.})

    def apply(self, fields, q, omitted=0):
        packet = dict(instance=fields, quantities=q, omitted=omitted)
        return data.fill(self.f, self.wall, dict(storey="PB", revit_data=packet), existing=True, baseline=self.base)

    def test_shared_occurrence_set_and_local_removal(self):
        other = self.api.root.create_entity(self.f, ifc_class="IfcWall")
        group = self.f.by_id(self.get(self.wall, "Revit_Instancia")["id"])
        self.api.pset.assign_pset(self.f, products=[other], pset=group)
        q = self.f.by_id(self.get(self.wall, "Qto_Revit")["id"])
        self.api.pset.edit_qto(self.f, qto=q, properties={"Area": None})
        _, conflicts = self.apply([dict(self.a, display="C"), self.b], {"Length": 3.5, "Area": 8.})
        self.assertEqual(conflicts, 2)
        self.assertEqual(self.get(other,"Revit_Instancia")["Marca"], "A")
        values = self.get(self.wall, "Qto_Revit")
        self.assertNotIn("Area", values)
        self.assertEqual(values["Length"], 3500.)

    def test_partial_packet_and_retired_fields(self):
        self.apply([self.b], {}, omitted=1)
        self.assertEqual(self.get(self.wall,"Revit_Instancia")["Marca"], "A")
        self.assertEqual(self.get(self.wall,"Qto_Revit")["Length"], 2500.)
        self.apply([self.b], {})
        self.assertNotIn("Marca", self.get(self.wall,"Revit_Instancia"))
        self.assertIsNone(self.get(self.wall,"Qto_Revit"))
        self.assertEqual(self.apply([self.b], {}), (0,0))

    def test_local_change_survives_multiple_revisions(self):
        group = self.f.by_id(self.get(self.wall, "Revit_Instancia")["id"])
        self.api.pset.edit_pset(self.f, pset=group, properties={"Marca": "Local"})
        for value in ("X", "Y", "Z"):
            self.apply([dict(self.a, display=value),dict(self.b, display=value)], {"Area": 6.})
            result = self.get(self.wall, "Revit_Instancia")
            self.assertEqual(result["Marca"], "Local")
            self.assertEqual(result["Código"], value)
        self.assertEqual(len(self.f.by_type("IfcWall")), 1)
