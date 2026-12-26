"""Native steel insertions, scale, editable details, cameras and animation."""

import os, sys
from pathlib import Path
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender as addon

addon.register()
ctx = bpy.context
op = bpy.ops.lumora.metal
first = ctx.scene
o = first.lumora_steel
first.unit_settings.scale_length = 0.01
first.cursor.location = (10, 0, 0)
for shape in ("BEAM", "COLUMN", "SPLICE", "HANGER"):
    o.metal_type = shape
    assert op() == {"FINISHED"}
    ctx.view_layer.update()
    obj = ctx.active_object
    assert obj.lumora_frame.exclude
    if shape == "BEAM":
        assert abs(obj.dimensions.x - 300) < 0.01 and obj.location.x == 160
    elif shape == "COLUMN":
        assert (
            obj["ifc_class"] == "IfcColumn"
            and abs((obj.matrix_world.to_3x3() @ obj.dimensions).z - 300) < 0.01
        )
    elif shape == "SPLICE":
        assert sum(x.name.startswith("Perno") for x in ctx.selected_objects) == 8
o.metal_type = "BRIDGE"
assert op() == {"FINISHED"}
s = ctx.scene
assert s != first
assert sum(x.name.startswith("Pasador") for x in s.objects) == 18
pin = next(x for x in s.objects if x.name.startswith("Pasador"))
assert pin["Diametro_mm"] == 46
s.frame_set(1)
assert pin.hide_render
s.frame_set(140)
assert not pin.hide_render
for i in (2, 3, 1):
    assert op(view=i) == {"FINISHED"} and s.camera["lumora_bridge_camera"] == i
if "FRAME_DEMO" in os.environ:
    bpy.data.scenes.remove(first)
    bpy.ops.wm.save_as_mainfile(
        filepath=os.path.join(os.environ["FRAME_DEMO"], "Puente-071.blend"), compress=True
    )
print("OK · montaje", len(s.objects), "objetos")
addon.unregister()
