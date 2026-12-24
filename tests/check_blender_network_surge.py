"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_network_surge.py"""

from pathlib import Path
import sys
import json
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import cad_live, cad_plan, cad_water, revit_link

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
ctx = bpy.context
ctx.scene.unit_settings.scale_length = 0.1
pipe = dict(
    id="A",
    layer="Agua",
    category="IfcPipeSegment",
    kind="path",
    points=[[0, 0, 0], [30, 0, 0]],
    width=0.08,
    height=0.08,
    offset=1,
)
batch = cad_plan.build(dict(items=[pipe, dict(pipe, id="B", points=[[15, 0, 0], [15, 12, 0]])]))
bpy.ops.object.select_all(action="SELECT")
trunk, branch = sorted(ctx.scene.objects, key=lambda o: o["CAD.Handle"])
ctx.view_layer.objects.active = trunk
assert bpy.ops.lumora.cad_water(mode="PRESSURE", bore=50) == {"FINISHED"}
bpy.ops.lumora.cad_boundary(start="ROOT", start_value=5, end="FLOW", end_value=0.6)
ctx.view_layer.objects.active = branch
bpy.ops.lumora.cad_boundary(end="FLOW", end_value=0.4)
assert bpy.ops.lumora.cad_fabricate(kind="TEE", length=300, k=0.3) == {"FINISHED"}
tee = ctx.active_object


def insert(part, key):
    bpy.ops.object.select_all(action="DESELECT")
    obj = next(
        o
        for o in ctx.scene.objects
        if o["CAD.Handle"] == "A" and key in json.loads(o.get(cad_water.CONFIG, "{}"))
    )
    ctx.view_layer.objects.active = obj
    obj.select_set(True)
    assert bpy.ops.lumora.cad_fabricate(kind=part, length=400, k=0.15) == {"FINISHED"}
    return ctx.active_object


pump = insert("PUMP", "start")
assert bpy.ops.lumora.cad_pump(rated=1, head=10, shut=14, efficiency=70) == {"FINISHED"}
valve = insert("VALVE", "end")
pump.select_set(True)
assert bpy.ops.lumora.cad_network_surge(
    selected=True, valve_delay=0.03, valve_ramp=0.01, pump_delay=0.15, pump_ramp=0.05, duration=0.5
) == {"FINISHED"}
rows = cad_live.refresh(batch)["hydraulics"]["rows"]
assert len(rows) == 8 and all("surgeHighAt" in r for r in rows), rows
assert all(o["CAD.Hydraulic.TransientEvent"] == "NETWORK" for o in ctx.scene.objects)
text = bpy.data.texts[pump["CAD.Hydraulic.TransientCSV"]]
assert "qa_Ls" in text.as_string() and len(text.lines) > 50
payload = revit_link.send(dict(selected=False))
for part in payload["elements"]:
    if part["category"] in ("IfcPump", "IfcValve"):
        assert len(part["section"]["profile"]) >= 10
    if part["category"] == "IfcPipeSegment":
        assert abs(part["section"]["width"] - 0.08) < 0.0001
# Changing a distant loss invalidates the entire simulation.
tee["CAD.MEP.K"] = 0.5
assert all("surgeMin" not in r for r in cad_live.refresh(batch)["hydraulics"]["rows"])
assert not any("CAD.Hydraulic.TransientCSV" in o for o in ctx.scene.objects)
assert bpy.ops.lumora.cad_network_surge(duration=0.3) == {"FINISHED"}
assert branch["CAD.Hydraulic.TransientMaxBar"] > branch["CAD.Hydraulic.TransientMinBar"]
# Feed the same demand from the pump and the other branch at the same time.
ctx.view_layer.objects.active = branch
assert bpy.ops.lumora.cad_boundary(end="ROOT", end_value=1.74) == {"FINISHED"}
inlet = next(o for o in ctx.scene.objects if "start" in json.loads(o.get(cad_water.CONFIG, "{}")))
ctx.view_layer.objects.active = inlet
assert bpy.ops.lumora.cad_boundary(start="ROOT", start_value=0.45) == {"FINISHED"}
ctx.view_layer.objects.active = valve
assert bpy.ops.lumora.cad_network_surge(
    selected=True,
    atmosphere=72,
    vapor=2.339,
    valve_delay=0.03,
    valve_ramp=0.002,
    pump_delay=0.15,
    pump_ramp=0.05,
    duration=0.5,
) == {"FINISHED"}
rows = cad_live.refresh(batch)["hydraulics"]["rows"]
assert len(rows) == 8 and all(r["sourceCount"] == 2 and r["surgeMin"] > -0.69662 for r in rows)
assert valve["CAD.Hydraulic.PeakCavityL"] > 0 and valve["CAD.Hydraulic.CavityCollapses"] > 0
assert "vapor_L,colapsos_acum" in bpy.data.texts[valve["CAD.Hydraulic.TransientCSV"]].as_string()
assert abs(branch["CAD.Hydraulic.FlowLps"] + inlet["CAD.Hydraulic.FlowLps"] - 0.6) < 0.0001
# Design is a preview. Placing, replaying and removing affect only this network.
ctx.view_layer.objects.active = branch
assert bpy.ops.lumora.guard_size(air=False, relief=False, lower=-0.2, upper=8) == {"FINISHED"}
row = next(r for r in cad_live.refresh(batch)["hydraulics"]["rows"] if r.get("protection"))
assert not row["protection"]["placed"] and row["protection"]["devices"][0]["kind"] == "TANK"
assert bpy.ops.lumora.guard_place(accept=True) == {"FINISHED"}
parts = [
    p for p in revit_link.send(dict(selected=False))["elements"] if p["properties"].get("LM.Guard.Device")
]
assert len(parts) == 2
assert any(p["section"].get("branchOf") for p in parts)
assert any(p["section"].get("protection", {}).get("kind") == "TANK" for p in parts)
assert bpy.ops.lumora.guard_remove() == {"FINISHED"}
assert not any("LM.Guard.Device" in o or "CAD.Hydraulic.TransientCSV" in o for o in ctx.scene.objects)
ctx.view_layer.objects.active = valve
assert bpy.ops.lumora.cad_network_surge(duration=0.3) == {"FINISHED"}
tee["CAD.MEP.K"] = 0.4
cad_live.refresh(batch)
assert "CAD.Hydraulic.PeakCavityL" not in valve

# Ordered, sloping AutoCAD ports become the actual end faces of the family.
for category in ("IfcValve", "IfcPump"):
    item = dict(
        pipe,
        id="X",
        category=category,
        kind="block",
        points=[[1, 2, 0]],
        ports=[[1, 2, 0], [1.3, 2, 0.4]],
        useDynamic=True,
        distancesM={"Longitud": 0.5, "Diámetro": 0.06},
    )
    result = cad_plan.build(dict(items=[item]))
    obj = next(o for o in ctx.scene.objects if o.get(cad_live.BATCH) == result["batch"])
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    ctx.view_layer.objects.active = obj
    if category == "IfcPump":
        assert bpy.ops.lumora.cad_pump(reverse=True) == {"FINISHED"}
    ctx.view_layer.update()
    part = revit_link.send(dict(selected=True))["elements"][0]["section"]
    assert part["reverse"] == (category == "IfcPump")
    assert abs(part["width"] - 0.06) < 1e-6
    assert all(abs(x - y) < 1e-5 for x, y in zip(part["end"], [1.3, 2, 1.4]))

addon.unregister()
print("PASS network events, linked changes, CSV and native Revit sections")
