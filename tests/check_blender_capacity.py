"""Run after check_blender_steel.py. Test migration, regeneration and actual deliveries."""

import csv
import io
import json
import os
import sys
from pathlib import Path
from zipfile import ZipFile

import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_link, frame_panel, rebar_panel, steel_checks

folder = Path(os.environ["FRAME_DEMO"])
addon.register()
ctx = bpy.context
bpy.ops.wm.open_mainfile(filepath=str(folder / "Portico-062.blend"))
scene = ctx.scene
model = frame_panel.solved(ctx)
initial = frame_link.inspect(dict(product="SAP2000"))["frame"]
assert initial["steelReview"]["splices"] == 0
opts = scene.lumora_steel


def choose(prefix):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in scene.objects:
        if obj.type == "MESH" and obj.name.startswith(prefix):
            obj.select_set(True)
            ctx.view_layer.objects.active = obj
    assert bpy.ops.lumora.steel(action="READ") == {"FINISHED"}


choose("Columna")
opts.physical = opts.starters = opts.cross = True
opts.embed = 385
# 70 mm would make the opposing sets intersect. No partial change on failure.
assert bpy.ops.lumora.steel(action="APPLY", batch=True) == {"CANCELLED"}
assert frame_link.inspect(dict(product="SAP2000"))["frame"] == initial
opts.pitch = opts.start_pitch = opts.end_pitch = 100
assert bpy.ops.lumora.steel(action="APPLY", batch=True) == {"FINISHED"}
ctx.view_layer.update()
choose("Viga X")
opts.physical = True
opts.lap = 850
opts.lap_at = 1500
opts.lap_next = 7500
assert bpy.ops.lumora.steel(action="APPLY", batch=True) == {"FINISHED"}
ctx.view_layer.update()
choose("Columna")
assert opts.physical and opts.starters and opts.cross
assert bpy.ops.lumora.steel(action="REBUILD", batch=True) == {"FINISHED"}
ctx.view_layer.update()
cages = rebar_panel.collect(scene, model)
report = steel_checks.audit(model, cages)
stats = report["summary"]
print(stats)
assert stats["splices"] == 72 and stats["starters"] == 48 and stats["crossTies"] == 720
assert stats["joints"] == 12 and stats["jointCases"] == 48 and stats["capacityOutside"] > 0
failures = [r for r in report["rows"] if r["state"] == "FUERA" and not r.get("category")]
assert not failures, failures[:2]
assert bpy.ops.lumora.steel_review() == {"FINISHED"}
latest = frame_link.inspect(dict(product="SAP2000"))["frame"]
assert latest["steelReview"] == stats and initial["detailRevision"] != latest["detailRevision"]
assert initial["revision"] == latest["revision"]
count = sum(sum(o["Cantidad"] for o in rebar_panel.children(scene.objects[host])) for host in cages)
for route in ("TRADITIONAL", "OPEN_BIM"):
    scene.lumora_dossier.delivery = route
    path = folder / (route + ".zip")
    assert bpy.ops.lumora.gad_export(filepath=str(path)) == {"FINISHED"}
    with ZipFile(path) as z:
        assert not z.testzip()
        data = json.loads(z.read("verificacion-acero.json"))
        assert data["summary"] == stats and data["joints"] == report["joints"]
        rows = list(csv.reader(io.StringIO(z.read("acero.csv").decode("utf-8-sig"))))[1:]
        assert count == sum(int(row[3]) for row in rows)
        if route == "OPEN_BIM":
            assert z.read("estructura.ifc").count(b"IFCREINFORCINGBAR(") == count
choose("Columna 0-0")
path = folder / "Portico-063.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(path))
assert rebar_panel.collect(ctx.scene, frame_panel.solved(ctx)) == cages
obj = next(o for o in ctx.scene.objects if o.get(rebar_panel.TAG, "").startswith("Amarre"))
obj.data.splines[0].points[0].co.x += 0.1
assert frame_link.inspect(dict(product="SAP2000"))["frame"]["steelError"]
addon.unregister()
print("OK · laps, starters, cross-ties, capacity, 48 joint checks and both deliveries", count)
