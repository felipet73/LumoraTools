"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_edit.py"""
import json
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender
from lumora_blender import bim, scene

lumora_blender.register()
scene._bonsai_file = lambda: (None, None)
a = bpy.context.active_object
a.name = "Viga"
a["Codigo"] = 7
bpy.ops.mesh.primitive_cube_add(location=(2, 0, 0))
b = bpy.context.active_object
b.name = "Mesa"
a.select_set(True)
assert bpy.ops.lumora.classify(category="IfcWall", level_mode="SET", level="Piso 2", batch=True) == {"FINISHED"}
assert bpy.ops.lumora.classify(category="IfcDoor") == {"FINISHED"}
assert bim.current(a) == ("IfcWall", "Piso 2")
assert bim.current(b) == ("IfcDoor", "Piso 2")
assert bpy.ops.lumora.bim_property(key="Estado", text="Pendiente", batch=True) == {"FINISHED"}
assert bpy.ops.lumora.bim_property(key="Estado", text="Verificado") == {"FINISHED"}
assert bpy.ops.lumora.bim_property(key="Codigo", kind="INT", integer=85, batch=True) == {"FINISHED"}
assert bpy.ops.lumora.bim_property(key="Precio", kind="REAL", number=4.5) == {"FINISHED"}
assert bpy.ops.lumora.bim_property(key="Aprobado", kind="BOOL", flag=True) == {"FINISHED"}
assert bpy.ops.lumora.bim_property(key="Temporal", text="Borrar") == {"FINISHED"}
assert bpy.ops.lumora.bim_property(key="Temporal", remove=True) == {"FINISHED"}
assert scene.info({})["bimElement"]["properties"]["Aprobado"] is True
assert a["Codigo"] == 7
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "datos.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    a, b = bpy.data.objects["Viga"], bpy.data.objects["Mesa"]
    assert bim.current(b) == ("IfcDoor", "Piso 2")
    assert bim.properties(a)["Estado"] == "Pendiente"
    assert bim.properties(b)["Estado"] == "Verificado"
    assert bim.properties(b)["Codigo"] == 85
    assert "Temporal" not in bim.properties(b)
    data = scene.ifc_bytes()
    assert b"IFCDOOR(" in data and b"IFCWALL(" in data and b"Piso 2" in data
    assert b"IFCBOOLEAN(.T.)" in data and b"IFCREAL(4.5)" in data and b"IFCINTEGER(85)" in data
    assert b"Temporal" not in data
    target = Path(tmp) / "modelo.glb"
    assert bpy.ops.lumora.export_glb(filepath=str(target)) == {"FINISHED"}
    raw = target.read_bytes()
    doc = json.loads(raw[20:20 + int.from_bytes(raw[12:16], "little")])
    extra = {n["name"]: n["extras"] for n in doc["nodes"] if "mesh" in n}
    assert extra["Mesa"]["lumoraClass"] == "IfcDoor"
    assert extra["Viga"]["lumoraLevel"] == "Piso 2"
    assert extra["Mesa"]["Lumora_Propiedades.Aprobado"] is True
    assert extra["Viga"]["Lumora_Propiedades.Codigo"] == 85
    assert "Codigo" not in extra["Viga"] and "_lumora_bim" not in extra["Mesa"]
    assert bpy.ops.lumora.classify(category="RESET", level_mode="RESET", batch=True) == {"FINISHED"}
    assert bim.current(a) == ("IfcBeam", a.users_collection[0].name)
    assert bim.current(b)[0] == "IfcFurniture"
    assert bpy.ops.lumora.bim_property(key="Codigo", remove=True, batch=True) == {"FINISHED"}
    assert bim.properties(a)["Codigo"] == 7
lumora_blender.unregister()
print("PASS BIM edit, batch, save/reopen, offline IFC, GLB, restore")
