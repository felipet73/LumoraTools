"""Native regression. FRAME_DEMO contains Muros-068.blend from check_blender_topology."""

import os, sys, json
from pathlib import Path
from zipfile import ZipFile
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_panel, frame_link, resize_panel, rebar_panel

folder = Path(os.environ["FRAME_DEMO"])
addon.register()
ctx = bpy.context
op = bpy.ops.lumora.wall_design
bpy.ops.wm.open_mainfile(filepath=str(folder / "Muros-068.blend"))
s = ctx.scene
state = s[frame_panel.KEY]
objs = set(s.objects.keys())
opts = s.lumora_steel
opts.expand_walls = True
opts.soil_kpa = 150
assert op(action="PREVIEW") == {"FINISHED"}
plan = resize_panel.WALL_PLAN
print(plan["preview"][0], flush=True)
assert len(plan["additions"]) == 4 and s[frame_panel.KEY] == state and objs == set(s.objects.keys())
names = plan["changed"]
opts.soil_kpa = 175
assert op(action="APPLY") == {"CANCELLED"}
opts.soil_kpa = 150
assert op(action="PREVIEW") == {"FINISHED"}
plan["signature"] = "incorrecta"
assert op(action="APPLY") == {"CANCELLED"}
assert s[frame_panel.KEY] == state and objs == set(s.objects.keys())
assert all(rebar_panel.KEY not in s.objects[n] for n in names)
assert op(action="PREVIEW") == {"FINISHED"}
assert op(action="APPLY") == {"FINISHED"}
model = frame_panel.solved(ctx)
assert model["resize"]["after"]["wallOutside"] == 0
assert model["resize"]["after"]["wallFoundations"] == 4
assert len(rebar_panel.collect(s, model)) == 32
path = folder / "Muros-069.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(path))
assert frame_link.inspect(dict(product="ETABS"))["frame"]["steelReview"]["reinforcedWalls"] == 4
for route in ("OPEN_BIM", "TRADITIONAL"):
    ctx.scene.lumora_dossier.delivery = route
    path = folder / (route + ".zip")
    assert bpy.ops.lumora.gad_export(filepath=str(path)) == {"FINISHED"}
    with ZipFile(path) as z:
        assert not z.testzip()
        report = json.loads(z.read("verificacion-acero.json"))
        assert len(report["walls"]) == 4 and "resize" in report
        if route == "OPEN_BIM":
            assert z.read("estructura.ifc").upper().count(b"=IFCFOOTING(") == 10
assert op(action="PREVIEW") == {"FINISHED"}
assert not plan["additions"]
assert op(action="CANCEL") == {"FINISHED"}
print("OK · muros y zapatas, caducidad, reversión, guardado y expedientes")
addon.unregister()
