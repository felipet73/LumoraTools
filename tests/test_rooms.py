import importlib.util
from pathlib import Path
import unittest

path=Path(__file__).resolve().parents[1]/"blender/lumora_blender/room_data.py"
spec=importlib.util.spec_from_file_location("rooms",path)
rooms=importlib.util.module_from_spec(spec)
spec.loader.exec_module(rooms)


def example():
    return dict(format=rooms.FORMAT,rooms=[
        dict(id="1D9iPeEI18nQVN$DBZ2v_1",number="101",name="Sala",level="N1",unit="A",
             point=[0,0,0],size=[4,5,2.8]),
        dict(id="1D9iPeEI18nQVN$DBZ2v_2",number="102",name="Cocina",level="N1",unit="A",point=[4,0,0])])


def project(schema):
    import ifcopenshell
    import ifcopenshell.api.root as root
    import ifcopenshell.api.unit as unit
    import ifcopenshell.api.aggregate as aggregate
    f=ifcopenshell.file(schema=schema)
    parent=root.create_entity(f,ifc_class="IfcProject",name="Proyecto")
    unit.assign_unit(f)
    for cls,name in [("IfcSite","Solar"),("IfcBuilding","Torre"),("IfcBuildingStorey","N1")]:
        item=root.create_entity(f,ifc_class=cls,name=name)
        aggregate.assign_object(f,products=[item],relating_object=parent)
        parent=item
    return f


class Apartments(unittest.TestCase):
    def test_bad_packet(self):
        for bad in [dict(number="102"),dict(point=[float("inf"),0,0]),dict(size=[-1,3,2]),dict(level="")]:
            data=example()
            data["rooms"][0].update(bad)
            with self.assertRaises(ValueError):
                rooms.clean(data)

    @unittest.skipUnless(importlib.util.find_spec("ifcopenshell"),"requires IFC")
    def test_zones(self):
        import ifcopenshell
        import ifcopenshell.api.group as group
        import ifcopenshell.api.root as root
        import ifcopenshell.validate as validate
        for schema in ("IFC4","IFC4X3"):
            f=project(schema)
            data=example()
            rooms.apply(f,rooms.prepare(f,data))
            self.assertFalse(rooms.prepare(f,data))
            a,b=f.by_type("IfcSpace")
            self.assertEqual(rooms.apartment(a),rooms.apartment(b))
            self.assertEqual(len(f.by_type("IfcZone")),1)
            other=root.create_entity(f,ifc_class="IfcZone",name="Clima")
            group.assign_group(f,products=[a],group=other)
            old=a.Representation
            data["rooms"][0].update(unit="B",name="Comedor")
            rooms.apply(f,rooms.prepare(f,data))
            self.assertEqual(a.Representation,old)
            self.assertIn(other,[r.RelatingGroup for r in a.HasAssignments])
            copy=ifcopenshell.file.from_string(f.to_string())
            self.assertFalse(rooms.prepare(copy,data))
            self.assertEqual(rooms.read(copy.by_guid(b.GlobalId))["point"],[4,0,0])
            self.assertEqual(rooms.read(copy.by_guid(a.GlobalId))["unit"],"B")
            log=validate.json_logger()
            validate.validate(copy,log)
            self.assertFalse(log.statements,log.statements[:1])
