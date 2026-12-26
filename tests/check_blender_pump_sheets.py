"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_pump_sheets.py"""

from pathlib import Path
import sys
import json
import tempfile
from xml.etree import ElementTree
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import cad_live, cad_plan, scene, revit_link, cad_clearance
from lumora_blender.link import LinkError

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
    points=[[0, 0, 0], [25, 0, 0]],
    width=0.08,
    height=0.08,
    offset=1,
)
batch = cad_plan.build(dict(items=[pipe]))
obj = ctx.scene.objects[0]
obj.select_set(True)
ctx.view_layer.objects.active = obj
assert bpy.ops.lumora.cad_water(mode="PRESSURE", bore=50) == {"FINISHED"}
bpy.ops.lumora.cad_boundary(start="ROOT", start_value=3, end="FLOW", end_value=2)
assert bpy.ops.lumora.cad_fabricate(kind="PUMP", length=400, k=0.1) == {"FINISHED"}
pump = ctx.active_object
assert pump["ifc_class"] == "IfcPump"
assert bpy.ops.lumora.cad_pump(rated=2, head=20, shut=25, efficiency=70) == {"FINISHED"}
assert pump["CAD.Hydraulic.GainM"] == 20 and pump["CAD.MEP.OpenEnds"] == 0
assert cad_live.refresh(batch)["hydraulics"]["warnings"] == 0
ctx.view_layer.objects.active = obj
assert bpy.ops.lumora.cad_surge(event="CLOSE", duration=0.25, ramp=0.02) == {"FINISHED"}
assert bpy.ops.lumora.cad_surge(event="TRIP", head=20, duration=0.25, ramp=0.02) == {"FINISHED"}
assert obj["CAD.Hydraulic.TransientMinBar"] < obj["CAD.Hydraulic.TransientMaxBar"]
assert sum(t.name.startswith("Transitorio") for t in bpy.data.texts) == 2
batch = cad_plan.build(dict(items=[dict(pipe, points=[[0, 2, 5], [0, 2, 0]])]))
stack = next(o for o in ctx.scene.objects if o[cad_live.BATCH] == batch["batch"])
bpy.ops.object.select_all(action="DESELECT")
stack.select_set(True)
ctx.view_layer.objects.active = stack
bpy.ops.lumora.cad_water(mode="GRAVITY", bore=75)
bpy.ops.lumora.cad_boundary(start="FLOW", start_value=3, end="ROOT")
assert stack["CAD.Hydraulic.StackODmm"] == 110
assert bpy.ops.lumora.cad_stack() == {"FINISHED"}
assert abs(cad_clearance.profile(stack, 0.1)[0] - 0.11) < 1e-6
assert stack["CAD.Hydraulic.Status"] == "OK"
assert bpy.ops.lumora.sheet(title="Planta & prueba", axis="Z", at=1) == {"FINISHED"}
assert bpy.ops.lumora.sheet(title="Sección", axis="X", at=12.5) == {"FINISHED"}
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "cut.svg"
    assert bpy.ops.lumora.sheet_svg(filepath=str(path), index=0) == {"FINISHED"}
    ElementTree.parse(path)
raw = scene._glb_bytes()
doc = json.loads(raw[20 : 20 + int.from_bytes(raw[12:16], "little")])
sheets = doc["asset"]["extras"]["lumoraSheets"]["sheets"]
assert len(sheets) == 2
assert doc["nodes"][sheets[1]["lines"][0]["node"]]["name"] == pump.name
assert len(sheets[0]["lines"]) == 4
assert "lumoraSheets" not in str(scene._glb_bytes(selected=True)[:5000])
msg = revit_link.send({"selected": True})
assert len(msg["elements"]) == 1
assert (
    abs(
        max(v[2] for v in msg["elements"][0]["vertices"])
        - min(v[2] for v in msg["elements"][0]["vertices"])
        - 5
    )
    < 1e-5
)
assert revit_link.receive(msg)["count"] == 1
assert ctx.active_object == stack  # preserve the Blender-authored source on return
assert revit_link.send({"selected": True})["elements"][0]["id"] == msg["elements"][0]["id"]
bpy.ops.object.duplicate()
# A second copy must not address the source object on a later pull.
assert revit_link.send({"selected": True})["elements"][0]["id"] != msg["elements"][0]["id"]
msg["elements"][0]["faces"][0][0] = -1
try:
    revit_link.receive(msg)
    raise AssertionError("Invalid face accepted")
except LinkError:
    assert len(ctx.scene.objects) == 5
addon.unregister()
print("PASS pump, surge, stack, interactive cuts, Revit interchange")
