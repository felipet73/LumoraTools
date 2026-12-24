"""Run after check_blender_municipal.py with the same FRAME_DEMO directory."""

import base64
import json
import os
import sys
from pathlib import Path
from zipfile import ZipFile

import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_link, frame_panel, rebar_panel, steel_checks
from lumora_blender.link import LinkError

folder = Path(os.environ["FRAME_DEMO"])
addon.register()
ctx = bpy.context
bpy.ops.wm.open_mainfile(filepath=str(folder / "Portico-armado.blend"))
scene = ctx.scene
opts = scene.lumora_steel
m = frame_panel.solved(ctx)
base = m["result"]["totals"]
link = dict(product="ETABS")
before = frame_link.inspect(link)["frame"]
assert before["steelReview"]["missing"] == 8


def select(kind):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in scene.objects:
        if obj.get("ifc_class") == kind:
            obj.select_set(True)
            ctx.view_layer.objects.active = obj


def apply():
    assert bpy.ops.lumora.steel(action="APPLY", batch=True) == {"FINISHED"}
    ctx.view_layer.update()


select("IfcColumn")
opts.tie = 12
opts.vertical_d = 20
opts.start_pitch = opts.end_pitch = opts.pitch = 70
opts.lap = 850
opts.lap_at = 825
opts.lap_next = 3825
apply()
select("IfcBeam")
opts.lap = opts.lap_at = opts.lap_next = 0
opts.bottom = opts.top = 3
opts.bottom_d = opts.top_d = 16
opts.anchor_start = opts.anchor_end = 340
opts.tie = 10
opts.start_pitch = opts.end_pitch = opts.pitch = 90
apply()
select("IfcSlab")
assert bpy.ops.lumora.steel(action="DEMAND") == {"FINISHED"}
assert opts.as_bot_y > 0
apply()
select("IfcFooting")
# No soil data, so transferring loads must fail without touching the draft.
assert bpy.ops.lumora.steel(action="DEMAND") == {"CANCELLED"}
assert opts.as_bot_y > 0
opts.as_bot_y = opts.as_bot_x = 0
opts.mesh_x = opts.mesh_y = 16
apply()
assert bpy.ops.lumora.steel_review() == {"FINISHED"}
model = frame_panel.solved(ctx)
assert model["result"]["totals"] == base
cages = rebar_panel.collect(scene, model)
assert len(cages) == 24
audit = steel_checks.audit(model, cages)
print(audit["summary"])
failures = [r for r in audit["rows"] if r["state"] == "FUERA"]
assert any(r["item"].startswith("Ash base · nudo") for r in failures)
assert any(r["item"] == "Primer estribo 2A" for r in failures)
assert scene.lumora_dossier.delivery == "OPEN_BIM"
before_path = folder / "Antes.zip"
assert bpy.ops.lumora.gad_export(filepath=str(before_path)) == {"FINISHED"}
# Compare a deliberate change in geometry, without changing the analytical frame.
for kind in ("IfcColumn", "IfcBeam"):
    select(kind)
    assert bpy.ops.lumora.steel(action="READ") == {"FINISHED"}
    if kind == "IfcColumn":
        opts.tie = 14
    else:
        opts.start_n = opts.end_n = 1
        opts.pitch = 80
    apply()
cages = rebar_panel.collect(scene, model)
audit = steel_checks.audit(model, cages)
print(audit["summary"])
assert audit["summary"]["outside"] == audit["summary"]["capacityOutside"] and audit["summary"]["pending"] > 0
assert audit["summary"]["missing"] == 0
status = frame_link.inspect(link)["frame"]
assert status["steelReview"] == audit["summary"]
assert before["detailRevision"] != status["detailRevision"]
assert status["revision"] == before["revision"]
request = dict(link, format="steel", revision=status["revision"], detailRevision=status["detailRevision"])
pdf = frame_link.package(request)
assert pdf["mime"] == "application/pdf" and base64.b64decode(pdf["base64"]).startswith(b"%PDF-")
try:
    frame_link.package(dict(request, detailRevision=before["detailRevision"]))
    raise AssertionError("Accepted a stale reinforcement revision")
except LinkError as error:
    assert "CSI_STALE" in str(error)
for route in ("OPEN_BIM", "TRADITIONAL"):
    g = scene.lumora_dossier
    g.delivery = route
    path = folder / (route + ".zip")
    assert bpy.ops.lumora.gad_export(filepath=str(path)) == {"FINISHED"}
    with ZipFile(path) as z:
        assert z.testzip() is None
        data = json.loads(z.read("verificacion-acero.json"))
        assert data["rows"] == audit["rows"]
        assert data["revision"] == json.loads(z.read("expediente.json"))["revision"]
        assert z.read("verificacion-acero.pdf").startswith(b"%PDF")
g.delivery = "OPEN_BIM"
select("IfcSlab")
assert bpy.ops.lumora.steel(action="READ") == {"FINISHED"}
assert opts.mesh_x == 12
path = folder / "Portico-062.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(path))
scene = ctx.scene
assert rebar_panel.collect(scene, frame_panel.solved(ctx)) == cages
assert frame_link.inspect(link)["frame"] == status
select("IfcFooting")
obj = ctx.active_object
obj.lumora_member.fixed = 180
obj.lumora_member.allowable = 250
assert bpy.ops.lumora.steel(action="DEMAND") == {"FINISHED"}
assert scene.lumora_steel.as_bot_x >= 900
addon.unregister()
print("OK Blender checks, joints, anchored ends, local demands, mats and both municipal routes")
