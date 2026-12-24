"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_ifc_colors.py"""
import bpy
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import scene

cube = bpy.context.active_object
cube.name = "Muro"
cube.data.materials.clear()
red = bpy.data.materials.new("Rojo")
red.use_nodes = True
shader = red.node_tree.nodes.get("Principled BSDF")
shader.inputs["Base Color"].default_value = (1, .01, .02, 1)
shader.inputs["Alpha"].default_value = .75
blue = bpy.data.materials.new("Azul")
blue.diffuse_color = (.01, .03, 1, 1)
cube.data.materials.append(red)
cube.data.materials.append(blue)
for face in cube.data.polygons:
    face.material_index = 1 if face.normal.z > .5 else 0
cube.scale.x = -1
bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
green = bpy.context.active_object
green.data.materials.clear()
green.color = (.01, .4, .03, 1)
for kind in ("SUN", "SPOT", "AREA"):
    bpy.ops.object.light_add(type=kind, location=(0, 0, 5))
bpy.context.view_layer.update()
data = scene.collect()
wall = next(o for o in data["objects"] if o["name"] == "Muro")
assert wall["face_materials"].count(1) == 2 and wall["surfaces"][1][1][2] == 1
assert wall["surfaces"][0][1][0] == 1 and wall["surfaces"][0][1][3] == .75
raw = scene.ifc_bytes()
assert raw.count(b"IFCSTYLEDITEM(") == 3 and raw.count(b"IFCLIGHTFIXTURE(") == 4
if os.environ.get("LUMORA_IFC_TEST"):
    Path(os.environ["LUMORA_IFC_TEST"]).write_bytes(raw)
print("PASS Blender evaluated colors, transparent Principled, multi-material, lights")
