"""Blender integration. Set FRAME_DEMO to the folder with Portico-065.blend and Vano-inicial.blend."""

import os
import sys
import json
from pathlib import Path
from zipfile import ZipFile
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon
from lumora_blender import frame_panel, frame_link, steel_compare, resize_panel, rebar_panel
from lumora_blender.link import LinkError

folder = Path(os.environ["FRAME_DEMO"])
ctx = bpy.context
addon.register()
op = bpy.ops.lumora.steel_resize
read = frame_link.HANDLERS["steelBrief"]
send = frame_link.HANDLERS["steelLayoutIdeas"]
bpy.ops.wm.open_mainfile(filepath=str(folder / "Portico-065.blend"))
state = ctx.scene[frame_panel.KEY]
objects = set(ctx.scene.objects.keys())
data = read({})
assert "Columna" not in json.dumps(data) and "storey" not in json.dumps(data)
assert {v["kind"] for v in data["layouts"][:3]} == {"wall", "beam", "column"}
payload = dict(
    ticket=data["ticket"],
    proposals=[dict(slot=v["slot"], reason="Verificar cargas y anclajes.") for v in data["layouts"][:3]],
)
for bad, code in [
    ({"ticket": "old"}, "STEEL_STALE"),
    ({"proposals": None}, "STEEL_INVALID"),
    ({"proposals": payload["proposals"] * 2}, "STEEL_INVALID"),
]:
    try:
        send({**payload, **bad})
        raise AssertionError("unexpected acceptance")
    except LinkError as e:
        assert e.code == code
assert send(payload)["count"] == 3
assert op(action="COMPUTE") == {"FINISHED"}
session = steel_compare.session(ctx)
print("results", [(v.get("stats", {}).get("outside"), v["reason"]) for v in session["results"]], flush=True)
assert all("plan" in v for v in session["results"])
assert session["results"][2]["reason"]
assert op(action="PICK", index=2) == {"FINISHED"}
assert op(action="RECHECK") == {"CANCELLED"}
assert op(action="PICK", index=1) == {"FINISHED"}
assert op(action="RECHECK") == {"FINISHED"}
ctx.scene.lumora_steel.accept_layout = True
assert op(action="PICK", index=0) == {"FINISHED"}
assert not ctx.scene.lumora_steel.accept_layout
assert ctx.scene[frame_panel.KEY] == state and set(ctx.scene.objects.keys()) == objects
assert op(action="ACCEPT") == {"CANCELLED"}
assert op(action="RECHECK") == {"FINISHED"}
assert op(action="ACCEPT") == {"CANCELLED"}
ctx.scene.lumora_steel.accept_layout = True
names = steel_compare.selected(ctx)["additions"]
# An unrelated object in another scene must not be overwritten, even after validation.
taken = bpy.data.objects.new(names[-1], None)
assert op(action="ACCEPT") == {"CANCELLED"}
assert set(ctx.scene.objects.keys()) == objects and ctx.scene[frame_panel.KEY] == state
bpy.data.objects.remove(taken)
assert op(action="ACCEPT") == {"FINISHED"}
model = frame_panel.solved(ctx)
assert model["resize"]["after"]["missing"] == 4
assert len(model["nodes"]) == 30 and sum(b.get("wall", False) for b in model["bars"]) == 8
assert all(ctx.scene.objects[n].lumora_frame.shear_wall for n in names)
assert model["resize"]["comparison"]["baseMetrics"]["supports"] == 6
assert frame_link.inspect(dict(product="SAP2000"))["frame"]["resize"]["remainingHosts"] == 4
for route in ("OPEN_BIM", "TRADITIONAL"):
    ctx.scene.lumora_dossier.delivery = route
    path = folder / (route + ".zip")
    assert bpy.ops.lumora.gad_export(filepath=str(path)) == {"FINISHED"}
    with ZipFile(path) as z:
        assert not z.testzip()
        assert json.loads(z.read("verificacion-acero.json"))["resize"] == model["resize"]
        if route == "OPEN_BIM":
            assert z.read("estructura.ifc").upper().count(b"=IFCWALL(") == 4
path = folder / "Muros-068.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(path))
assert (
    op(action="REVIEW") == {"FINISHED"} and resize_panel.LAST["comparison"] == model["resize"]["comparison"]
)
ctx.scene.objects[names[0]].lumora_frame.shear_wall = False
assert names[0] in frame_panel.inputs(ctx)["ignored"]
bpy.ops.wm.open_mainfile(filepath=str(folder / "Portico-065.blend"))
assert op(action="LAYOUT") == {"FINISHED"}
assert op(action="COMPUTE") == {"FINISHED"}
assert op(action="PICK", index=1) == {"FINISHED"}
assert op(action="RECHECK") == {"FINISHED"}
ctx.scene.lumora_steel.accept_layout = True
assert op(action="ACCEPT") == {"FINISHED"}
model = frame_panel.solved(ctx)
assert len(rebar_panel.collect(ctx.scene, model)) == 28 and model["resize"]["after"]["outside"] == 16
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Columnas-068.blend"), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(folder / "Vano-inicial.blend"))
ctx.scene.lumora_steel.rounds = 1
assert op(action="PREVIEW") == {"FINISHED"}
original = ctx.scene[frame_panel.KEY]
assert resize_panel.PLAN["after"]["outside"] == 4
assert op(action="LAYOUT") == {"FINISHED"}
assert op(action="COMPUTE") == {"FINISHED"}
assert steel_compare.session(ctx)["preview"] and steel_compare.session(ctx)["before"]["outside"] == 4
assert ctx.scene[frame_panel.KEY] == original
assert op(action="CLOSE") == {"FINISHED"} and resize_panel.PLAN["after"]["outside"] == 4
data = read({})
proposals = [
    dict(slot=v["slot"], reason="Comprobar las uniones.") for v in data["layouts"] if v["kind"] == "beam"
]
assert send(dict(ticket=data["ticket"], proposals=proposals))["count"] == 2
assert op(action="COMPUTE") == {"FINISHED"}
assert op(action="RECHECK") == {"FINISHED"}
ctx.scene.lumora_steel.accept_layout = True
assert op(action="ACCEPT") == {"FINISHED"}
model = frame_panel.solved(ctx)
assert len(rebar_panel.collect(ctx.scene, model)) == 14
assert model["resize"]["before"]["outside"] == 32 and model["resize"]["after"]["outside"] == 0
assert model["resize"]["comparison"]["preview"]
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Vigas-068.blend"), compress=True)
print("OK · comparar, bloquear, recalcular, revertir, aplicar, reabrir y exportar")
addon.unregister()
