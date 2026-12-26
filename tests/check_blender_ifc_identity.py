"""Run with Blender in background mode. Uses real IFC and GLB export paths."""
import json
import re
import sys
import tempfile
from pathlib import Path

import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import scene, revit_link as link

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
expected = "1mnD2VT3z2S9D7o0sWZ__9"
piece = dict(id="revit-door", name="Mi puerta", category="IfcDoor", level="Planta baja",
             revision="v1", color=[100,100,100], properties={
                 "Revit.Category":"Puertas","Revit.Family":"Puerta propia","Revit.Type":"Ancho 900",
                 "Revit.Manufacturer":"Taller","Revit.Copyright":"Autor","Revit.LicenseType":"Uso interno",
                 "Revit.IfcGUID":expected},
             vertices=[[0,0,0],[1,0,0],[1,0,2],[0,0,2]], faces=[[0,1,2],[0,2,3]])
link.receive(dict(format=link.FORMAT, units="m", document="demo", elements=[piece]))


def export():
    raw = scene.ifc_bytes().decode()
    assert "Lumora_Revit" in raw and "Puerta propia" in raw
    return re.findall(r"IFCDOOR[(]'([^']+)'",raw)


def model(selected=False):
    raw = scene._glb_bytes(selected=selected)
    glb = json.loads(raw[20:20+int.from_bytes(raw[12:16],"little")])
    return [item.get("extras",{}) for item in glb["nodes"] if "mesh" in item]


obj = bpy.context.active_object
assert export() == [expected]
assert obj[link.LOCAL] == link._local_state(obj)
obj.name = "Otra etiqueta"
obj.location.x += 1
clone = obj.copy()
bpy.context.collection.objects.link(clone)
bpy.context.view_layer.update()
both = export()
assert len(set(both)) == 2 and expected in both and obj["_lumora_ifc_global_id"] == expected
obj.hide_set(True)
assert set(export()) == set(both) - {expected}
obj.hide_set(False)
assert export() == both
extras = model()
assert set(both) == {e["GlobalId"] for e in extras}
assert all(e["Lumora_Revit.Familia"] == "Puerta propia" for e in extras)
assert not any(k.startswith("_lumora_revit_") for e in extras for k in e)
assert not any("Revit" in k or "GlobalId" in k for e in model(True) for k in e)
with tempfile.TemporaryDirectory() as directory:
    path = str(Path(directory)/"prueba.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    assert set(export()) == set(both)
link.receive(dict(format=link.FORMAT, units="m", document="demo", elements=[
    dict(piece, id="revit-joint", name="Manguito", category="IfcMechanicalFastener",
         properties={"Revit.Category":"Acopladores", "Revit.Family":"Manguito", "Revit.Type":"M16"}),
    dict(piece, id="revit-bar", name="Barra", category="IfcReinforcingBar",
         properties={"Revit.Category":"Armaduras", "Revit.Family":"Barra", "Revit.Type":"T16"})]))
raw = scene.ifc_bytes().decode()
assert "IFCMECHANICALFASTENER(" in raw and "IFCREINFORCINGBAR(" in raw
assert all(value in raw for value in ("Acopladores", "Manguito", "M16", "Armaduras", "T16"))
addon.unregister()
print("PASS · native Revit identity in IFC and GLB, duplicate, hidden source, reload and private selection")
