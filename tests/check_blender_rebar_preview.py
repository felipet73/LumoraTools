"""Run in Blender with --factory-startup --python-exit-code 1."""
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import bim, frame_panel, structural_panel, rebar_panel as ui, rebar_preview as pv, scene_edit

addon.register()
ctx = bpy.context
assert ctx.scene.lumora_steel.guide
obj = ctx.active_object
obj.name = "CAD 401"
obj.dimensions = (3, .45, .4)
obj.rotation_euler = (0, math.pi / 2, .3)
obj.location = (2, -1, 1.5)
ctx.view_layer.update()
matrix = obj.matrix_world.copy()
assert structural_panel.dimensions(obj, "IfcColumn", ctx.scene) == [.4, .45, 3]
assert bpy.ops.lumora.rebar_start() == {"FINISHED"}
assert ctx.scene.lumora_struct_view == "REBAR"
assert ui.recognize(obj, ctx)[0]["kind"] == "IfcColumn"
initial = pv.refresh(ctx, obj)
assert initial[0] == "TRIS" and len(initial[1]) == len(initial[2]) and initial[3].max() < len(initial[1])
assert np.isfinite(initial[1]).all()
assert len(obj.children) == 0 and not bim.edits(obj)
ctx.scene.lumora_steel.vertical_d = 20
changed = pv.refresh(ctx, obj)
assert not np.allclose(initial[1], changed[1])
ctx.scene.lumora_steel.pitch = 120
assert len(pv.refresh(ctx, obj)[1]) > len(changed[1])
ctx.scene.lumora_steel.cover = 250
assert pv.refresh(ctx, obj) is None and pv.LIVE.get("error")
ctx.scene.lumora_steel.cover = 40
assert bpy.ops.lumora.rebar_stop() == {"FINISHED"}
assert not pv.LIVE and not obj.children and not bim.edits(obj)
capture = scene_edit.capture({})
assert capture["rebar"]["kind"] == "IfcColumn"
assert capture["rebar"]["fields"]["tie"][1:3] == [4, 32]
assert any(t["label"] == "Armar elemento seleccionado" and t["tip"] for t in capture["tools"])
assert all(tool["tip"] for tool in capture["tools"]), [t for t in capture["tools"] if not t["tip"]]
assert 30 < len(capture["tools"]) <= 128
print("Tools", len(capture["tools"]), max(len(t["tip"]) for t in capture["tools"]))
values = dict(capture["rebar"]["values"], vertical_d=16)
def reject(payload):
    try:
        scene_edit.preview_rebar(payload)
    except scene_edit.LinkError:
        return
    raise AssertionError("Accepted an invalid draft")
message = dict(snapshot=capture["snapshot"], values=values)
reject(dict(message, values=dict(values, other=5)))
reject(dict(message, values=dict(values, tie=-1)))
assert scene_edit.preview_rebar(dict(message, values=dict(values, cover=250)))["issue"]
assert not pv.LIVE and not obj.children
assert scene_edit.preview_rebar(message)["ties"] > 0
assert pv.active(ctx, obj) and not obj.children
assert scene_edit.preview_rebar(dict(message, values=dict(values, vertical_d=18)))["ties"] > 0
assert ctx.scene.lumora_steel.vertical_d == 18
assert all(ui.SteelOptions.bl_rna.properties[k].description for k in [*ui.FIELDS, *ui.SWITCHES])
ctx.scene.lumora_steel.cover = 45
reject(message)
ctx.scene.lumora_steel.cover = 40
assert bpy.ops.lumora.steel(action="APPLY") == {"FINISHED"}
ctx.view_layer.update()
reject(message)
assert bim.current(obj)[0] == "IfcColumn" and not pv.LIVE
assert obj.matrix_world == matrix and len(ui.children(obj)) == 2
model = frame_panel.inputs(ctx)
assert len(ui.collect(ctx.scene, model)) == 1
assert bpy.ops.lumora.rebar_start() == {"FINISHED"}
assert bpy.ops.lumora.steel(action="APPLY") == {"FINISHED"}
assert len(ui.children(obj)) == 2
obj.rotation_euler.y -= .12
ctx.view_layer.update()
assert bpy.ops.lumora.rebar_start() == {"CANCELLED"}
assert len(ui.children(obj)) == 2 and not pv.LIVE
bpy.ops.mesh.primitive_cube_add()
beam=ctx.active_object
beam.dimensions=(.45,4,.55)
ctx.view_layer.update()
assert ui.recognize(beam,ctx)[0]["kind"]=="IfcBeam"
assert bpy.ops.lumora.rebar_start()=={"FINISHED"}
assert pv.refresh(ctx,beam) is not None
assert not pv.active(ctx,obj)
beam.dimensions=(5,5,.2)
ctx.view_layer.update()
assert ui.recognize(beam,ctx)[0]["kind"]=="IfcSlab"
assert pv.refresh(ctx,beam) is not None
beam.dimensions=(1,1,1)
ctx.view_layer.update()
assert bpy.ops.lumora.rebar_start()=={"CANCELLED"}
addon.unregister()
assert not pv.LIVE and pv.invalidate not in bpy.app.handlers.depsgraph_update_post
print("PASS · inferred prism, rotated local Z, live draft, safe guided form, cancel and rebuild")
