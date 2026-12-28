"""Real Blender and IfcOpenShell. Only the Bonsai UI registry is substituted."""
import sys
import io
import json
from pathlib import Path
from types import SimpleNamespace
import bpy
import ifcopenshell
from ifcopenshell.util.element import get_pset, get_container

assert bpy.app.background and "--factory-startup" in sys.argv
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import scene, revit_link as link, bonsai_project as bridge, ifc_identity

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
row = dict(id="41", name="Sección", raw="1", display="304,8 mm", spec="length", unit="mm", readOnly=True)
data = dict(quantities={"Volume":1.25,"Area":4.5,"Length":2.11}, elevationM=3, level="Planta alta",
            instance=[row, dict(row,id="42")], type=[dict(row,display="Tipo A")], omitted=0)
piece = dict(id="revit-slab", name="Losa", category="IfcSlab", level="PB", revision="v1", color=[100]*3,
             properties={"Revit.Category":"Pisos","Revit.Family":"Losa propia","Revit.Type":"L-20"},
             vertices=[[0,0,3],[1,0,3],[1,1,3],[0,1,3]], faces=[[0,1,2],[0,2,3]], revitData=data)
link.receive(dict(format=link.FORMAT, units="m", document="demo",
                  elements=[piece, dict(piece,id="revit-two",name="Losa B")]))
objects = bridge.candidates(bpy.context.scene.objects)
assert len(objects)==2
export = ifcopenshell.file.from_string(scene.ifc_bytes().decode())
assert all(get_pset(e, "Qto_Revit")["Volume"]==1.25 for e in export.by_type("IfcSlab"))
api = bridge.ifc_builder._api().api
f = api.project.create_file(version="IFC4")
root = api.root.create_entity(f, ifc_class="IfcProject")
api.unit.assign_unit(f)
model = api.context.add_context(f,context_type="Model")
body = api.context.add_context(f,context_type="Model",context_identifier="Body",target_view="MODEL_VIEW",parent=model)
building = api.root.create_entity(f, ifc_class="IfcBuilding")
api.aggregate.assign_object(f,products=[building],relating_object=root)
registry = {}
Ifc = SimpleNamespace(get=lambda:f, link=lambda e,o:registry.update({o:e}),get_entity=registry.get,
                      get_object=lambda e:next((o for o,v in registry.items() if v==e),None))
tool = SimpleNamespace(Ifc=Ifc, Geometry=SimpleNamespace(record_object_position=lambda o:None))
floors = {}
def make_collection(empty):
    collection = bpy.data.collections.new(empty.name)
    bpy.context.scene.collection.children.link(collection)
    floors[empty] = collection
tool.Blender = SimpleNamespace(get_object_bim_props=lambda empty:SimpleNamespace(collection=floors.get(empty)))
tool.Collector = SimpleNamespace(assign=make_collection)
scene._bonsai_file = lambda:(tool, f)
manual = api.root.create_entity(f,ifc_class="IfcSlab")
Ifc.link(manual,objects[1])
p = api.pset.add_pset(f,product=manual,name="Revit_Instancia")
api.pset.edit_pset(f,pset=p,properties={"Sección":"Local"})
for repeat in range(2):
    job=bridge.Conversion(bpy.context,tool,f,objects)
    for obj in objects:
        job.step(bpy.context)
    print(job.report("OK"))
    assert job.created == 1-repeat and len(f.by_type("IfcSlab"))==2
    assert len(f.by_type("IfcBuildingStorey")) == 1
    a=Ifc.get_entity(objects[0])
    assert a.Representation and get_container(a).Name == "Planta alta"
    assert abs(get_container(a).Elevation-3000)<1e-5
    assert abs(get_pset(a,"Qto_Revit")["Length"]-2110)<1e-6
    assert get_pset(a, "Revit_Tipo")["Sección"] == "Tipo A"
    assert get_pset(manual,"Revit_Instancia")["Sección"]=="Local"
    assert get_pset(manual,"Revit_Instancia")["Sección · 42"]=="304,8 mm"
    assert get_container(manual)==get_container(a)
    original = floors[Ifc.get_object(get_container(manual))]
    assert all(o.name in original.objects for o in objects)
    assert get_pset(manual,"Lumora_Revit")["Familia"]=="Losa propia"
    assert objects[0][ifc_identity.KEY] == a.GlobalId
reopened=ifcopenshell.file.from_string(f.to_string())
assert get_pset(reopened.by_guid(manual.GlobalId),"Qto_Revit")["Area"] == 4.5
# A resend may have a changed mesh. Data-only import must never replace the local mesh.
from lumora_blender import revit_review, revit_ifc_data
old_mesh = objects[1].data
old_guid = manual.GlobalId
old_position = objects[1].location.copy()
objects[1].location.x += .75
new_data = dict(data, level="Segundo piso", elevationM=6,
                instance=data["instance"]+[dict(row,id="555",name="Marca adicional",display="Revisión")])
incoming = dict(piece,id="revit-two",revision="v2",revitData=new_data,
                vertices=[[3,0,3],[4,0,3],[4,1,3],[3,1,3]])
del objects[1][revit_ifc_data.KEY]
revit_review.stage(io.BytesIO((json.dumps(incoming)+"\n").encode()),1,"demo")
try:
    job = bridge.Conversion(bpy.context,tool,f,[objects[1]], True)
    job.step(bpy.context)
    assert job.created==0 and job.existing==1, job.issues
    assert objects[1].data==old_mesh and objects[1].location.x==old_position.x+.75
    assert get_container(manual).Name=="Segundo piso" and manual.GlobalId==old_guid
    assert objects[1].name not in original.objects
    assert objects[1].name in floors[Ifc.get_object(get_container(manual))].objects
    assert any(c.get(link.DOCUMENT)=="demo" for c in objects[1].users_collection)
    assert get_pset(manual,"Revit_Instancia")["Marca adicional"]=="Revisión"
    assert get_pset(manual,"Revit_Instancia")["Sección"]=="Local"
finally:
    revit_review.cancel()
assert len(f.by_type("IfcSlab"))==2
addon.unregister()
print("PASS · IFC4 · cantidades nativas, nivel, asignación manual y repetición")
