"""Integration with Portico.blend from check_blender_frame.py. Output in FRAME_DEMO."""

import os
import sys
from pathlib import Path
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender
from lumora_blender import frame_link, frame_panel

lumora_blender.register()
ctx = bpy.context
folder = Path(os.environ["FRAME_DEMO"])
ctx.scene.lumora_frame.rigid = False
for obj in ctx.scene.objects:
    if obj.name.startswith("Losa "):
        obj.lumora_frame.shell = True
        obj.lumora_frame.divisions = 2
    if obj.name.startswith("Viga Y 6-"):
        obj.dimensions.y = 37

wall = bpy.data.objects["Columna 6-0"]
wall["ifc_class"] = "IfcWall"
wall.name = "Muro X"
wall.dimensions = (20, 3, 60)
bpy.data.objects["Zapata 6-0"].dimensions.x = 30
wall.lumora_frame.shear_wall = True
wall.lumora_frame.shell = True
wall.lumora_frame.divisions = 2


def opening(host, pos, size):
    bpy.ops.mesh.primitive_cube_add(size=1, location=pos)
    cut = ctx.active_object
    cut.dimensions = size
    cut.hide_render = True
    cut.hide_set(True)
    cut.lumora_frame.exclude = True
    boolean = host.modifiers.new("Vano pasante", "BOOLEAN")
    boolean.operation = "DIFFERENCE"
    boolean.object = cut


opening(wall, (60, 0, 10), (8, 10, 22))
opening(wall, (60, 0, 45), (8, 10, 12))
slab = bpy.data.objects["Losa 6"]
opening(slab, (110, 35, 59), (40, 30, 10))
opening(slab, (20, 15, 59), (20, 10, 10))
ctx.view_layer.objects.active = wall
wall.select_set(True)
ctx.view_layer.update()
assert bpy.ops.lumora.frame_generate() == {"FINISHED"}
assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
model = frame_panel.solved(ctx)
print("Malla", len(model["nodes"]), len(model["shells"]), len(model["bars"]))
print("Gravedad", model["result"]["totals"], model["slabs"])
print("Avisos", model["warnings"])
assert abs(model["slabs"]["Losa 6"]["area"] - 40.0) < 0.0001
assert len(model["result"]["floors"]) == 2
assert not any(b["name"] == wall.name for b in model["bars"])
steel = model["result"]["surfaceSteel"]
assert len(steel) == 3
print([(s["name"], s["pending"], len(s["groups"])) for s in steel])
assert all(len(s["groups"]) == 4 for s in steel)
assert len(frame_panel.overlay_geometry(model, 0.1, host=wall.name)) == 8
assert bpy.ops.lumora.frame_export(mode="zip", filepath=str(folder / "Superficies.zip")) == {"FINISHED"}
ctx.scene.lumora_frame.preview_steel = True
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Superficies.blend"), compress=True)
