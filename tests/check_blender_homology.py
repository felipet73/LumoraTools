"""Integration with Portico.blend from check_blender_frame.py. Output in FRAME_DEMO."""

import os
import sys
from pathlib import Path
import bpy

sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
import lumora_blender
from lumora_blender import frame_link

lumora_blender.register()
ctx = bpy.context
folder = Path(os.environ["FRAME_DEMO"])
ctx.scene.lumora_frame.rigid = False
for obj in ctx.scene.objects:
    if obj.name.startswith("Losa "):
        obj.lumora_frame.membrane = True
    if obj.name.startswith("Viga Y 6-"):
        obj.dimensions.y = 37
beam = bpy.data.objects["Viga X 4-6"]
beam.lumora_frame.eccentricity = (80, -120)
beam.lumora_frame.releases = (True, False, False, True)
wall = bpy.data.objects["Columna 6-0"]
wall["ifc_class"] = "IfcWall"
wall.name = "Muro X"
wall.dimensions = (20, 3, 60)
bpy.data.objects["Zapata 6-0"].dimensions.x = 30
wall.lumora_frame.shear_wall = True
bpy.ops.mesh.primitive_cube_add(size=1, location=(60, 0, 10))
cut = ctx.active_object
cut.dimensions = (8, 10, 22)
cut.hide_render = True
cut.hide_set(True)
cut.lumora_frame.exclude = True
boolean = wall.modifiers.new("Vano pasante", "BOOLEAN")
boolean.operation = "DIFFERENCE"
boolean.object = cut
ctx.view_layer.update()
assert bpy.ops.lumora.frame_generate() == {"FINISHED"}
assert bpy.ops.lumora.frame_generate(solve=True) == {"FINISHED"}
assert bpy.ops.lumora.wall_fem() == {"FINISHED"}
info = frame_link.inspect(dict(product="ETABS"))["frame"]
print("Interfaces", info["components"])
assert info["components"]["combinations"] > 0
assert info["components"] == dict(walls=1, panels=4, eccentric=2, released=2,
                                  shells=0, combinations=info["components"]["combinations"])
assert info["wallFEM"]["openings"] == 1
assert info["periodCount"] == 6
assert bpy.ops.lumora.frame_export(mode="zip", filepath=str(folder/"Superficies.zip")) == {"FINISHED"}
bpy.ops.wm.save_as_mainfile(filepath=str(folder/"Superficies.blend"), compress=True)
