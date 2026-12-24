"""An armed 6 m by 3.86 m bay requiring two accepted changes in Blender."""

import json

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
site.rx = 8
site.ry = 5
site.systemx = site.systemy = "RC"
folder = Path(os.environ["FRAME_DEMO"])
for p in bay():
    for face in ("lo", "hi"):
        if p[face][1] > 2:
            p[face][1] -= 0.14
    center = [(a + b) * 5 for a, b in zip(p["lo"], p["hi"])]
    dims = [(b - a) * 10 for a, b in zip(p["lo"], p["hi"])]
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    ob = ctx.active_object
    ob.name = p["name"]
    ob.dimensions = dims
    ob["ifc_class"] = p["kind"]
    ob.lumora_member.live = p.get("live", 0)
ctx.view_layer.update()
assert bpy.ops.lumora.frame_generate() == {"FINISHED"}
assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
recipes = {
    "IfcColumn": dict(vertical_d=20, tie=12, start_n=4, end_n=6, pitch=100, hooked=1, cross=1),
    "IfcBeam": dict(
        bottom_d=14,
        top=3,
        start_n=1,
        end_n=1,
        start_pitch=65,
        end_pitch=65,
        pitch=65,
        hooked=1,
        anchor_start=340,
        anchor_end=340,
    ),
    "IfcFooting": dict(mesh_x=16, mesh_y=16),
    "IfcSlab": dict(as_bot_y=371),
}
m = frame_panel.solved(ctx)
for p in m["parts"]:
    obj = scene.objects[p["name"]]
    cage = rebar_panel.steel.layout(p, recipes[p["kind"]])
    rebar_panel.place(obj, cage, m["basis"], scene.unit_settings.scale_length)
    obj[rebar_panel.KEY] = json.dumps(cage["options"])
ctx.view_layer.update()
s = scene.lumora_steel
s.expand_resize = True
scene.lumora_struct_view = "STEEL"
s.growth = 30
s.increment = 10
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Vano-inicial.blend"), compress=True)
op = bpy.ops.lumora.steel_resize
assert op(action="PREVIEW") == {"FINISHED"}
trace = resize_panel.PLAN
print(trace["before"], trace["history"])
assert [h["outside"] for h in trace["history"]] == [4, 0]
assert not trace["unresolved"] and trace["after"]["pending"] > 0
assert op(action="APPLY") == {"FINISHED"}
assert op(action="CANCEL") == {"FINISHED"}
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Vano-ajustado.blend"), compress=True)
assert op(action="PREVIEW") == {"FINISHED"}
assert resize_panel.PLAN["attempts"] == 0 and not resize_panel.PLAN["changed"]
assert op(action="APPLY") == {"CANCELLED"}
print("OK · two iterations, zero outside, pending checks retained")
addon.unregister()
