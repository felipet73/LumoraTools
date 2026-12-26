"""After check_blender_resize.py, compare three simulated suggestions on the two-storey frame."""

import json
import os
import sys
from pathlib import Path
from zipfile import ZipFile

import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import (
    frame_link,
    frame_panel,
    rebar_panel,
    resize_panel,
    steel_compare as compare,
    steel_checks,
)
from lumora_blender.link import LinkError

folder = Path(os.environ["FRAME_DEMO"])
ctx = bpy.context
addon.register()
bpy.ops.wm.open_mainfile(filepath=str(folder / "Portico-065.blend"))
scene = ctx.scene
opts = scene.lumora_steel
op = bpy.ops.lumora.steel_resize
request = frame_link.HANDLERS["steelBrief"]
submit = frame_link.HANDLERS["steelIdeas"]
before = frame_link.inspect(dict(product="SAP2000"))
data = request({})
assert "Columna" not in json.dumps(data) and data["brief"]["columns"] == 4
proposals = [
    dict(strategy="depth", mm=30, boost=0, reason="Verificar cuantía mínima antes de aumentar el peralte."),
    dict(strategy="depth", mm=20, boost=0, reason="Revisar empalmes y rigidez con una variación menor."),
    dict(strategy="width", mm=20, boost=0, reason="Conservar la altura libre y revisar los anclajes."),
]
payload = dict(ticket=data["ticket"], proposals=proposals)
opts.extra_growth = 40
try:
    submit(payload)
    raise AssertionError("stale scope accepted")
except LinkError as exc:
    assert exc.code == "STEEL_STALE"
opts.extra_growth = 50
assert submit(payload) == {"count": 3}
assert op(action="COMPUTE") == {"FINISHED"}
state = compare.SESSION
for v in state["results"]:
    print("Alt", v.get("stats", {}).get("maxBiaxial"), v.get("amounts"), v["reason"])
assert state["index"] == 1 and "As" in state["results"][0]["reason"]
assert op(action="ACCEPT") == {"CANCELLED"}
assert op(action="RECHECK") == {"FINISHED"}
assert op(action="PICK", index=0) == {"FINISHED"}
assert op(action="RECHECK") == {"CANCELLED"}
assert op(action="ACCEPT") == {"CANCELLED"}
assert op(action="PICK", index=2) == {"FINISHED"}
assert op(action="RECHECK") == {"FINISHED"}
assert op(action="PICK", index=1) == {"FINISHED"}
assert not state["verified"] and before == frame_link.inspect(dict(product="SAP2000"))
assert op(action="RECHECK") == {"FINISHED"}
col = scene.objects["Columna 0-0"]
col.lumora_member.fixed += 2
assert op(action="ACCEPT") == {"CANCELLED"}
col.lumora_member.fixed -= 2
assert op(action="RECHECK") == {"FINISHED"}
assert op(action="ACCEPT") == {"FINISHED"}
assert not compare.SESSION
model = frame_panel.solved(ctx)
cages = rebar_panel.collect(scene, model)
review = steel_checks.audit(model, cages)
trace = review["resize"]
assert trace["comparison"]["index"] == 1
assert 1.72 < trace["after"]["maxBiaxial"] < 1.73
assert trace["after"]["outside"] == 16 and trace["after"]["pending"] == 102
assert cages["Viga X 0-3"]["depth"] == 520
for route in ("TRADITIONAL", "OPEN_BIM"):
    scene.lumora_dossier.delivery = route
    path = folder / (route + ".zip")
    assert bpy.ops.lumora.gad_export(filepath=str(path)) == {"FINISHED"}
    with ZipFile(path) as z:
        assert not z.testzip()
        assert json.loads(z.read("verificacion-acero.json"))["resize"] == trace
path = folder / "Portico-066.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(path))
assert op(action="REVIEW") == {"FINISHED"}
assert resize_panel.LAST["comparison"] == trace["comparison"]
assert op(action="LOCAL") == {"FINISHED"}
assert op(action="CLOSE") == {"FINISHED"} and resize_panel.LAST

print("OK · three proposals, blocked variant, recalculate, stale, apply, export and reopen")
# Test comparison on top of a preview without applying the automatic changes first.
bpy.ops.wm.open_mainfile(filepath=str(folder / "Vano-inicial.blend"))
ctx.scene.lumora_steel.rounds = 1
assert op(action="PREVIEW") == {"FINISHED"}
data = request({})
assert data["preview"] and data["brief"]["errors"] == 4
choices = [dict(strategy="width", mm=10, boost=0, reason="Ensayar la ampliación."), proposals[1]]
assert submit(dict(ticket=data["ticket"], proposals=choices)) == {"count": 2}
assert op(action="COMPUTE") == {"FINISHED"}
assert op(action="PICK", index=0) == {"FINISHED"}
assert compare.selected(ctx)["after"]["outside"] == 0
assert op(action="CLOSE") == {"FINISHED"} and resize_panel.PLAN["after"]["outside"] == 4
assert submit(dict(ticket=data["ticket"], proposals=choices)) == {"count": 2}
assert op(action="COMPUTE") == {"FINISHED"}
assert op(action="RECHECK") == {"FINISHED"}
assert op(action="ACCEPT") == {"FINISHED"}
assert resize_panel.LAST["before"]["outside"] == 32 and resize_panel.LAST["after"]["outside"] == 0
assert len(resize_panel.LAST["history"]) == 2
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Vano-066.blend"), compress=True)
addon.unregister()
print("OK · preserve base preview, close and apply a combined proposal")
