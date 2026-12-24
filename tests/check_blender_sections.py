"""Blender integration test for resizing column meshes and their attached beams."""

import os
import sys
from pathlib import Path

import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_panel, rebar_panel, resize_panel

sys.path.insert(0, str(Path(__file__).parent))
from test_frame import bay

addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene = ctx.scene
scene.unit_settings.scale_length = 0.1
opts = scene.lumora_frame
opts.beam = 0.5
opts.column = 0.8
opts.rigid = opts.earthquake = True
site = scene.lumora_site
site.zone = "4"
site.soil = "D"
site.region = "ANDES"
site.rx = site.ry = 8
for p in bay():
    center = [(a + b) * 5 for a, b in zip(p["lo"], p["hi"])]
    dims = [(b - a) * 10 for a, b in zip(p["lo"], p["hi"])]
    if p["kind"] == "IfcColumn":
        dims[0] = dims[1] = 3.0
    elif p["kind"] == "IfcBeam":
        dims[dims.index(max(dims))] += 1
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    ob = ctx.active_object
    ob.name = p["name"]
    ob.dimensions = dims
    ob["ifc_class"] = p["kind"]
    ob.lumora_member.live = p.get("live", 0)
ctx.view_layer.update()
assert bpy.ops.lumora.frame_generate() == {"FINISHED"}
assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
bpy.ops.object.select_all(action="SELECT")
s = scene.lumora_steel
s.faces = 2
s.side = 0
s.vertical_d = s.top_d = 16
s.top = 3
s.start_pitch = s.end_pitch = s.pitch = 65
s.start_n = s.end_n = 1
s.growth = 100
s.selected_only = True
assert bpy.ops.lumora.steel(action="APPLY", batch=True) == {"FINISHED"}
bpy.ops.object.select_all(action="DESELECT")
for obj in scene.objects:
    if obj.name.startswith("C") and obj.type == "MESH":
        obj.select_set(True)
ctx.view_layer.update()
initial = frame_panel.solved(ctx)
original = scene.objects["C00"].data
before = rebar_panel.collect(scene, initial)
op = bpy.ops.lumora.steel_resize
assert op(action="PREVIEW") == {"FINISHED"}
assert resize_panel.PLAN["data"] != initial["input"]
resize_panel.PLAN["after"]["outside"] = -1
assert op(action="APPLY") == {"CANCELLED"}
assert scene.objects["C00"].data == original
assert rebar_panel.collect(scene, frame_panel.solved(ctx)) == before
assert op(action="PREVIEW") == {"FINISHED"}
assert op(action="APPLY") == {"FINISHED"}
final = frame_panel.solved(ctx)
cages = rebar_panel.collect(scene, final)
growth = cages["C00"]["width"] - 300
assert growth in (50, 100)
assert cages["B0"]["length"] == before["B0"]["length"] - growth
assert initial["result"]["totals"][0] < final["result"]["totals"][0]
print("OK · mesh rollback, changed self weight, column growth (mm)", growth)
addon.unregister()
