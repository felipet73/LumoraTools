"""Run with a demo produced by check_blender_frame.py (FRAME_DEMO directory)."""

import base64
import json
import math
import os
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import (
    frame_link,
    frame_panel,
    municipal,
    municipal_panel,
    rebar_panel,
)
from lumora_blender.link import LinkError

folder = Path(os.environ["FRAME_DEMO"])
addon.register()
ctx = bpy.context
bpy.ops.wm.open_mainfile(filepath=str(folder / "Portico.blend"))
scene = ctx.scene
model = frame_panel.solved(ctx)
entry = frame_link.inspect(dict(product="SAP2000"))["frame"]
bpy.ops.object.select_all(action="DESELECT")
for obj in scene.objects:
    if obj.get("ifc_class") in ("IfcBeam", "IfcColumn"):
        obj.select_set(True)
        ctx.view_layer.objects.active = obj
opts = scene.lumora_steel
opts.start_n = 4
opts.end_n = 6
opts.end_pitch = 85
opts.top_d = 12
assert bpy.ops.lumora.steel(action="APPLY", batch=True) == {"FINISHED"}
ctx.view_layer.update()
steel = rebar_panel.collect(scene, frame_panel.solved(ctx))
assert len(steel) == 16
assert frame_panel.solved(ctx)["result"]["totals"] == model["result"]["totals"]
opts.start_n = 100
assert bpy.ops.lumora.steel(action="APPLY", batch=True) == {"CANCELLED"}
assert rebar_panel.collect(scene, model) == steel
assert bpy.ops.lumora.steel(action="REBUILD", batch=True) == {"FINISHED"}
ctx.view_layer.update()
assert rebar_panel.collect(scene, model) == steel
obj = scene.objects["Viga Y 0-3"]
ctx.view_layer.objects.active = rebar_panel.children(obj)[0]
assert bpy.ops.lumora.steel(action="FOCUS") == {"FINISHED"} and ctx.active_object == obj
assert bpy.ops.lumora.steel(action="READ") == {"FINISHED"} and opts.start_n == 4
assert bpy.ops.lumora.steel(action="REMOVE") == {"FINISHED"} and len(rebar_panel.collect(scene, model)) == 15
assert bpy.ops.lumora.steel(action="APPLY") == {"FINISHED"}
ctx.view_layer.update()
g = scene.lumora_dossier
g.project = "Edificio piloto · Dos plantas"
assert bpy.ops.lumora.gad_edit(action="NEW") == {"FINISHED"}
p = municipal_panel.active(g)
p.municipality = "GAD de prueba"
p.items[0].reference = "Referencia privada del ejemplo"
profile_path = folder / "perfil.json"
assert bpy.ops.lumora.gad_export(profile_only=True, filepath=str(profile_path)) == {"FINISHED"}
assert "privada" not in profile_path.read_text(encoding="utf8")
assert bpy.ops.lumora.gad_load(filepath=str(profile_path)) == {"FINISHED"}
assert g.selected == "1"
assert not municipal_panel.active(g).items[0].reference
assert bpy.ops.lumora.gad_edit(action="DELETE") == {"FINISHED"}
assert g.selected == "0"
test = dict(
    product="SAP2000",
    profile=municipal_panel.template(municipal_panel.active(g)),
    project=g.project,
    revision=entry["revision"],
    format="municipal",
    delivery="TRADITIONAL",
    detailRevision=entry["detailRevision"],
)
try:
    frame_link.package(test)
    raise AssertionError("Obsolete steel revision accepted")
except LinkError as e:
    assert "CSI_STALE" in str(e)
status = frame_link.inspect(test)["frame"]
assert status["hosts"] == 16
test["detailRevision"] = status["detailRevision"]
for route in municipal.ROUTES:
    g.delivery = route
    save = folder / (route + ".zip")
    assert bpy.ops.lumora.gad_export(filepath=str(save)) == {"FINISHED"}
    with ZipFile(save) as z:
        assert not z.testzip()
        assert "privada" in z.read("expediente.json").decode()
        assert ("estructura.ifc" in z.namelist()) == (route == "OPEN_BIM")
    response = frame_link.package(dict(test, delivery=route))
    with ZipFile(BytesIO(base64.b64decode(response["base64"]))) as z:
        assert "privada" not in z.read("expediente.json").decode()
        assert json.loads(z.read("expediente.json"))["delivery"] == route
        assert z.read("planos.pdf").startswith(b"%PDF")
g.delivery = "OPEN_BIM"
scene.lumora_struct_view = "STEEL"
dest = folder / "Portico-armado.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(dest), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(dest))
scene = ctx.scene
assert municipal_panel.active(scene.lumora_dossier).municipality == "GAD de prueba"
assert rebar_panel.collect(scene, frame_panel.solved(ctx)) == steel
obj = scene.objects["Columna 0-0"]
obj.scale.x *= 1.2
ctx.view_layer.update()
assert bpy.ops.lumora.gad_export(filepath=str(folder / "invalid.zip")) == {"CANCELLED"}
obj.scale.x /= 1.2
ctx.view_layer.update()
item = rebar_panel.children(obj)[0]
item.data.splines[0].points[0].co.x += 1
assert bpy.ops.lumora.gad_export(filepath=str(folder / "invalid.zip")) == {"CANCELLED"}
assert not (folder / "invalid.zip").exists()
assert frame_link.inspect(test)["frame"]["steelError"]
# A rotated rectangular unnamed IFC inference, with non-unit scale.
bpy.ops.mesh.primitive_cube_add(size=1)
rib = ctx.active_object
rib.name = "Nervio 12"
rib.dimensions = (30, 1.8, 3)
rib.rotation_euler.z = math.radians(23)
ctx.view_layer.update()
scene.lumora_steel.bottom = 2
# A 180 mm rib cannot accommodate this closure. Preserve the legacy ring for rotation testing.
assert bpy.ops.lumora.steel(action="APPLY") == {"CANCELLED"}
scene.lumora_steel.hooked = False
assert bpy.ops.lumora.steel(action="APPLY") == {"FINISHED"}
assert len(rebar_panel.children(rib)) == 3
assert bpy.ops.lumora.steel(action="REMOVE") == {"FINISHED"}
addon.unregister()
print("OK · steel, drawings, profiles, local link, stale checks and persistence")
