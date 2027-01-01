"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_export.py"""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import scene


class EmptyBonsai:
    def by_type(self, kind):
        assert kind == "IfcElement"
        return []


scene._bonsai_file = lambda: (None, EmptyBonsai())
cube = bpy.context.active_object
cube.name = "Muro Norte"
cube["Codigo"] = 71
bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
bpy.context.active_object.name = "Mesa"
data = scene.ifc_bytes()
assert b"IFCWALL(" in data and b"IFCFURNITURE(" in data and b"Codigo" in data
bpy.context.active_object["Nivel"] = "Planta alta"
bpy.context.active_object["ifc_class"] = "IfcFurnishingElement"
glb = scene._glb_bytes()
assert len(glb) == int.from_bytes(glb[8:12], "little") and len(glb) % 4 == 0
assert "lumoraClass" not in cube
doc = json.loads(glb[20:20 + int.from_bytes(glb[12:16], "little")])
nodes = [node for node in doc["nodes"] if "mesh" in node]
assert len(nodes) == 2 and any(n.get("extras", {}).get("Codigo") == 71 for n in nodes)
by_name = {n["name"]: n["extras"] for n in nodes}
assert by_name["Muro Norte"]["lumoraClass"] == "IfcWall"
assert by_name["Muro Norte"]["lumoraLevel"] == cube.users_collection[0].name
assert by_name["Mesa"]["lumoraClass"] == "IfcFurnishingElement"
assert by_name["Mesa"]["lumoraLevel"] == "Planta alta"
legacy = scene.export({"format": "glb"})
assert "base64" in legacy and "binary" not in legacy
limit = scene.model_files.MAX_BYTES
try:
    scene.model_files.MAX_BYTES = 1
    payload = {"format": "glb", "transfer": "interior-glb-v1"}
    binary = scene.export(payload)
    assert binary["binary"].startswith(b"glTF") and "base64" not in binary
    for msg in ({"format": "glb"}, {**payload, "selected": True}):
        try:
            scene.export(msg)
        except scene.LinkError as exc:
            assert exc.code == "FILE_TOO_LARGE"
        else:
            raise AssertionError("Only Interiorismo may exceed the legacy limit")
finally:
    scene.model_files.MAX_BYTES = limit
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
try:
    scene.ifc_bytes()
except scene.LinkError as exc:
    assert exc.code == "NO_ELEMENTS"
else:
    raise AssertionError("Empty IFC exported")
print("PASS empty Bonsai, two Blender meshes, IFC and GLB properties")
