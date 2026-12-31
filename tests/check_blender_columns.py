"""Blender headless check. FRAME_DEMO optionally retains the two revisions."""

import json
import os
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import test_steel_resize as frames
import lumora_blender as addon
from lumora_blender import frame_panel, frame_report, frame_link, resize_panel, rebar_panel, steel_checks

fixture = frames.IterativeSearch()
fixture.setUp()
addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene = ctx.scene
scene.lumora_struct_view = "FRAME"
opts = scene.lumora_frame
opts.earthquake = opts.rigid = opts.infer = True
opts.beam, opts.column = 0.5, 0.8
site = scene.lumora_site
site.zone, site.region, site.soil = "4", "ANDES", "D"
site.rx, site.ry = 8, 5
site.systemx = site.systemy = "RC"
for p in fixture.model["input"]["parts"]:
    bpy.ops.mesh.primitive_cube_add(size=1, location=tuple((x + y) / 2 for x, y in zip(p["lo"], p["hi"])))
    obj = ctx.active_object
    obj.name = p["name"]
    obj.dimensions = tuple(y - x for x, y in zip(p["lo"], p["hi"]))
    obj["ifc_class"] = p["kind"]
    obj["ifc_storey"] = "Planta baja"
    obj.lumora_member.live = p.get("live", 0)
    obj.display_type = "WIRE"
ctx.view_layer.update()
assert bpy.ops.lumora.frame_generate() == {"FINISHED"}
assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
model = frame_panel.solved(ctx)
for p in model["parts"]:
    obj = scene.objects[p["name"]]
    recipe = fixture.cages[obj.name]["options"]
    cage = rebar_panel.steel.layout(p, recipe)
    rebar_panel.place(obj, cage, model["basis"], scene.unit_settings.scale_length)
    obj[rebar_panel.KEY] = json.dumps(recipe)
ctx.view_layer.update()
bpy.ops.object.select_all(action="DESELECT")
ctx.view_layer.objects.active = scene.objects["C00"]
for area in ctx.screen.areas:
    if area.type == "VIEW_3D":
        space = area.spaces.active
        space.region_3d.view_distance = 11
        space.region_3d.view_location = (3, 1.93, 1.25)
        space.overlay.show_floor = False
        space.shading.color_type = "MATERIAL"
        space.show_region_ui = True

folder = Path(os.environ["FRAME_DEMO"]) if os.environ.get("FRAME_DEMO") else None
op = bpy.ops.lumora.steel_resize
scene.lumora_steel.increment = 50
scene.lumora_steel.growth = 150
scene.lumora_steel.rounds = 1
assert op(action="PREVIEW") == {"FINISHED"}
assert op(action="APPLY") == {"FINISHED"}
initial = frame_link.inspect({"product": "ETABS"})["frame"]
print("Initial", initial.get("steelReview"), flush=True)
assert initial["steelReview"]["biaxialOutside"] == 4
assert op(action="CANCEL") == {"FINISHED"}
scene.lumora_steel.rounds = 8
if folder:
    folder.mkdir(exist_ok=True, parents=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Antes.blend"), copy=True, compress=True)
assert op(action="COLUMNS") == {"FINISHED"}
preview = resize_panel.PLAN
print("Proposed", preview["stop"], preview["after"], flush=True)
assert initial == frame_link.inspect({"product": "ETABS"})["frame"]
assert preview["after"]["outside"] == preview["after"]["spectralOutside"] == 0
assert preview["after"]["biaxialOutside"] == 0
assert op(action="APPLY") == {"FINISHED"}
model = frame_panel.solved(ctx)
cages = rebar_panel.collect(scene, model)
report = steel_checks.audit(model, cages)
assert report["summary"]["maxBiaxial"] < 1
assert report["summary"]["pending"] > 0
assert report["summary"]["biaxialEnds"] == 8
after = frame_link.inspect({"product": "ETABS"})["frame"]
assert len(after["spectral"]["correction"]["columnStudies"][0]["columns"]) == 4
if folder:
    (folder / "memoria.html").write_text(frame_report.render(model), encoding="utf-8")
    (folder / "espectro.json").write_text(json.dumps(after["spectral"]), encoding="utf-8")
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Despues.blend"), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(folder / "Despues.blend"))
    assert op(action="REVIEW") == {"FINISHED"}
    assert frame_link.inspect({"product": "ETABS"})["frame"]["steelReview"] == report["summary"]
print("PASS · optimized physical column cages and rechecked full model")
