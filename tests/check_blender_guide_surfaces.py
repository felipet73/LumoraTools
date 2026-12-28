"""Run in Blender. Exercise native guide transitions, geometry, approval and linked drafts."""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import native_guide as guide, native_controls, rebar_panel as bars, rebar_preview, scene_edit

addon.register()
ctx = bpy.context
opt = guide.options(ctx)
op = bpy.ops.lumora
run = guide.RUN
session = guide.connect({})


def step(action="NEXT", ok=True):
    result = op.guide_step(action=action)
    assert result == ({"FINISHED"} if ok else {"CANCELLED"}), (action, result, run.get("error"))


def ask(mode, **plan):
    opt.mode = mode
    opt.prompt = "Muéstrame los controles"
    step("ASK")
    req = guide.poll(session)
    guide.reply(dict(session, requestId=req["requestId"], plan=dict(summary="Guía", **plan)))
    return req["guidance"]


def confirm(token, ok=True):
    assert op.guide_confirm(token=token) == ({"FINISHED"} if ok else {"CANCELLED"})


def host(kind, size):
    bpy.ops.mesh.primitive_cube_add()
    obj = ctx.active_object
    obj.name = kind
    obj["ifc_class"] = kind
    obj.dimensions = size
    obj.rotation_euler.z = .42
    ctx.view_layer.update()
    return obj


def check_result(obj):
    token = run["approval"]
    assert run["stage"] == "review" and run["details"] and rebar_preview.LIVE["geometry"]
    expected = run["count"]
    confirm(token)
    ctx.view_layer.update()
    assert sum(len(o.data.splines) for o in bars.children(obj)) == expected
    assert not rebar_preview.LIVE
    confirm(token, False)


header = bpy.types.VIEW3D_HT_header


def extra(*_):
    pass


header.append(extra)
before = list(header.draw._draw_funcs)
ctx.tool_settings.use_snap = False
ask("coach", checkpoints=[dict(target=key, instruction=key) for key in ("SNAP_ON", "DIMENSIONS", "LOCATION")])
assert native_controls.ACTIVE["target"] == "SNAP_ON" and "slot" in native_controls.ACTIVE
step(ok=False)
assert not ctx.tool_settings.use_snap
ctx.tool_settings.use_snap = True
step()
assert native_controls.header_field in header.draw._draw_funcs
step(ok=False)
opt.acknowledged = True
step()
assert native_controls.ACTIVE["target"] == "LOCATION" and "slot" in native_controls.ACTIVE
assert header.draw._draw_funcs == before
step("BACK")
assert not opt.acknowledged
step("CANCEL")
assert header.draw._draw_funcs == before and not native_controls.ACTIVE
header.remove(extra)
view = next(a for a in ctx.screen.areas if a.type == "VIEW_3D")
with ctx.temp_override(area=view):
    for target in native_controls.LABELS:
        opt.native_target = target
        step("SHOW")
        if target in native_controls.FIELDS:
            opt.acknowledged = True
        elif target != "OBJECT":
            owner, key = native_controls.prop(ctx, target)
            if target.startswith("XRAY"):
                ctx.space_data.shading.type = "SOLID"
            setattr(owner, key, target if target in native_controls.SHADING else target.endswith("_ON"))
        step()
        assert not native_controls.ACTIVE
print("PASS native fields, toggles and header cleanup")

slab = host("IfcSlab", (4, 3, .20))
req = ask("rebar", changes=[dict(key="mesh_x", value=14), dict(key="slab_upper", value=0)])
assert req["host"]["kind"] == "IfcSlab"
step()
assert opt.mesh_x == 14 and not opt.slab_upper
opt.slab_cover = 110
step(ok=False)
opt.slab_cover = 35
step()
opt.as_top_y = 250
step(ok=False)
opt.slab_upper = True
step()
assert len(run["details"]) == 4 and not slab.children
token = run["approval"]
step("BACK")
confirm(token, False)
opt.pitch_y = 120
step()
assert not slab.children
check_result(slab)
assert json.loads(slab[bars.KEY])["pitch_y"] == 120 and ctx.scene.lumora_steel.as_top_y == 0
print("PASS slab AI draft, invalid cover, upper mesh, changed pitch")

foot = host("IfcFooting", (2, 2.3, .55))
assert not scene_edit.capture({})["rebar"]
snap = scene_edit.capture({"includeSurfaceRebar": True})
message = {"snapshot": snap["snapshot"], "values": dict(snap["rebar"]["values"], foot_upper=1)}
result = scene_edit.preview_rebar(message)
assert result["native"] and len(result["details"]) == 4 and not foot.children, result
old = run["approval"]
message["values"]["foot_upper"] = 0
result = scene_edit.preview_rebar(message)
assert len(result.get("details", [])) == 2, result
confirm(old, False)
check_result(foot)
print("PASS footing linked preview, superseded proposal and native confirmation")

wall = host("IfcWall", (4, .30, 3))
step("START", False)
wall.lumora_frame.shear_wall = True
req = ask("rebar", changes=[dict(key="wall_main", value=20)])
assert req["host"]["kind"] == "IfcWall"
step()
assert opt.wall_main == 20
opt.wall_main = 17
step(ok=False)
opt.wall_main = 20
step()
opt.wall_spacing = 160
step(ok=False)
opt.wall_spacing = 150
step()
assert not wall.children
wall.lumora_frame.shear_wall = False
confirm(run["approval"], False)
assert not wall.children and bars.KEY not in wall
step("CANCEL")
wall.lumora_frame.shear_wall = True
for _ in range(2):
    step("START")
    step()
    opt.wall_main = 20
    step()
    step()
    check_result(wall)
    assert json.loads(wall[bars.KEY])["main"] == 20
wall[bars.KEY] = json.dumps({"fem": 1})
step("START", False)
assert bars.children(wall)
print("PASS shear wall designation, commercial diameters, pitch, stale confirmation, replace and FEM guard")
addon.unregister()
