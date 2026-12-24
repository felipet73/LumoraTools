"""Run in a factory Blender with FRAME_DEMO set to an output directory."""

import base64
import os
import sys
from pathlib import Path
import bpy
import bmesh

folder = Path(os.environ["FRAME_DEMO"])
sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import metal_space_ui as ui, frame_link

addon.register()
ctx = bpy.context
scene = ctx.scene
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene.lumora_struct_view = "STEEL"
scene.lumora_space.expanded = True
op = bpy.ops.lumora.space_steel
assert op(action="EXAMPLE") == {"FINISHED"}
assert op(action="CALCULATE") == {"FINISHED"}
s = ui.inspect(scene)
assert s["bars"] == 8 and len(s["panels"]) == 4 and len(s["bases"]) == 4
assert len([b for b in s["bases"] if b.get("peak", 2) <= 1]) == 4
print(s["revision"], s["nodes"], s["cases"], s["pending"], s["bases"][0], flush=True)
assert op(action="PREVIEW") == {"FINISHED"}
view = ctx.scene
assert view != scene
assert len([ob for ob in view.objects if "radius_mm" in ob]) == 4
wire = view.lumora_space.overlay
assert wire and len(wire.data.vertices) == 8
view.lumora_space.step = 1
v = [list(a.co) for a in wire.data.vertices]
view.lumora_space.factor = 150
assert v != [list(a.co) for a in wire.data.vertices]
view.lumora_space.step = 10
view.lumora_space.factor = 50
for ob in view.objects:
    if ob.type == "MESH" and ob != wire:
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        assert all(e.is_manifold for e in bm.edges), ob.name
        bm.free()
ctx.window.scene = scene
pdf = folder / "Acero-3D.pdf"
assert bpy.ops.lumora.space_pdf(filepath=str(pdf)) == {"FINISHED"}
model = folder / "Acero-3D.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(model))
info = frame_link.inspect(dict(product="ETABS"))
assert info["space"]["revision"] == s["revision"]
message = dict(product="ETABS", format="space", revision=s["revision"])
assert base64.b64decode(frame_link.package(message)["base64"]) == pdf.read_bytes()
ctx.scene.lumora_space.windY += 1
assert frame_link.inspect(message)["spaceStale"]
try:
    frame_link.package(message)
except frame_link.LinkError:
    pass
else:
    raise AssertionError("Memoria antigua")
print("OK · acero espacial")
addon.unregister()
