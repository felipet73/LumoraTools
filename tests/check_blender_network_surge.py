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
addon.unregister()
print("PASS network events, linked changes, CSV and native Revit sections")
