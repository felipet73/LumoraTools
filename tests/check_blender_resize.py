"""Run after check_blender_capacity.py. Exercise the real preview, rollback and export."""

import json
import os
import sys
from pathlib import Path
from zipfile import ZipFile

import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_link, frame_panel, rebar_panel, resize_panel, steel_checks

folder = Path(os.environ["FRAME_DEMO"])
ctx = bpy.context
addon.register()
bpy.ops.wm.open_mainfile(filepath=str(folder / "Portico-063.blend"))
scene = ctx.scene
opts = scene.lumora_steel
opts.expand_resize = True
opts.growth = 0
op = bpy.ops.lumora.steel_resize
initial = frame_link.inspect(dict(product="SAP2000"))["frame"]
assert initial["steelReview"]["biaxialEnds"] == 24
assert op(action="PREVIEW") == {"FINISHED"}
assert op(action="CANCEL") == {"FINISHED"} and not resize_panel.PLAN
assert op(action="PREVIEW") == {"FINISHED"}
assert initial == frame_link.inspect(dict(product="SAP2000"))["frame"]
# The user edits gravity loads after preview.
col = scene.objects["Columna 0-0"]
original = col.lumora_member.fixed
col.lumora_member.fixed = original + 10
assert op(action="APPLY") == {"CANCELLED"}
col.lumora_member.fixed = original
assert op(action="PREVIEW") == {"FINISHED"}
resize_panel.PLAN["after"]["outside"] = -1
assert op(action="APPLY") == {"CANCELLED"}
assert initial == frame_link.inspect(dict(product="SAP2000"))["frame"]
opts.growth = 100
assert op(action="PREVIEW") == {"FINISHED"}
target = resize_panel.PLAN["after"]
assert op(action="APPLY") == {"FINISHED"}
model = frame_panel.solved(ctx)
cages = rebar_panel.collect(scene, model)
review = steel_checks.audit(model, cages)
assert target == review["summary"]
assert target["outside"] < initial["steelReview"]["outside"]
assert target["biaxialOutside"] < initial["steelReview"]["biaxialOutside"]
assert target["pending"] <= initial["steelReview"]["pending"]
assert target["jointCases"] == 48 and target["biaxialEnds"] == 24
assert len(review["stability"]) == 8 and all(e["cases"] > 1 for e in review["biaxial"])
print(target)
latest = frame_link.inspect(dict(product="SAP2000"))["frame"]
assert latest["steelReview"] == target and latest["detailRevision"] != initial["detailRevision"]
for route in ("TRADITIONAL", "OPEN_BIM"):
    scene.lumora_dossier.delivery = route
    path = folder / (route + ".zip")
    assert bpy.ops.lumora.gad_export(filepath=str(path)) == {"FINISHED"}
    with ZipFile(path) as z:
        assert not z.testzip()
        exported = json.loads(z.read("verificacion-acero.json"))
        assert all(exported[k] == v for k, v in review.items())
        assert json.loads(z.read("expediente.json"))["steelReview"] == target
path = folder / "Portico-064.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(path))
assert rebar_panel.collect(ctx.scene, frame_panel.solved(ctx)) == cages
assert not resize_panel.PLAN
addon.unregister()
print("OK · preview, stale inputs, rollback, update, both deliveries and reopen")
