"""Round-trip two revisions while preserving the original scene and its unsaved edits."""
import base64
import json
from pathlib import Path
import sys
from uuid import uuid4

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import bim
from lumora_blender.lumora_scene import handle
from lumora_blender.link import LinkError


def send(state, op, **extra):
    return handle(dict(operation=op, confirmed=True, document=state["document"], **extra))


def gltf(file):
    raw = base64.b64decode(file["base64"])
    return json.loads(raw[20:20+int.from_bytes(raw[12:16], "little")])


source = bpy.context.scene
cube = source.objects["Cube"]
cube["lumoraClass"] = "IfcColumn"
cube["_lumora_bim"] = json.dumps({"props":{"FireRating":"90 min","Cost":25}})
cube.keyframe_insert("location",frame=1)
cube.location.z = 3
cube.keyframe_insert("location",frame=20)
status = handle({"operation":"status"})
ref = {"name":"Feria","sceneId":str(uuid4()),"version":1}
a = send(status, "publish")
doc = gltf(a)
assert doc["animations"] and doc["cameras"] and doc["extensions"]["KHR_lights_punctual"]
send(status,"mark",revision=ref)
cube["privateEdit"] = "Original scene only"
new = send(status,"open",revision=ref,**a)
assert new["document"] != status["document"] and new["revision"] == ref
assert len(bpy.data.scenes)==2 and source.objects["Cube"]["privateEdit"]
assert bpy.context.scene.camera
mesh = next(o for o in bpy.context.scene.objects if o.type=="MESH")
assert mesh["lumoraClass"]=="IfcColumn" and mesh.animation_data
assert bim.edits(mesh)["props"] == {"FireRating":"90 min","Cost":25}
mesh["Edited"] = 1
b = send(new,"publish")
assert b["digest"] != a["digest"]
doc = gltf(b)
assert "privateEdit" not in str(doc) and "_lumora_scene_revision" not in str(doc)
assert any(n.get("extras",{}).get("Edited")==1 for n in doc["nodes"])
try:
    send(status,"publish")
except LinkError as error:
    assert error.code == "BIM_DRAFT_CHANGED"
else:
    raise AssertionError
send(new,"mark",revision={**ref,"version":2})
assert handle(dict(operation="status"))["revision"]["version"]==2
print("PASS isolated scenes, GLB cameras, lights, BIM, animation and edit/re-export")

from lumora_blender import studio
from bpy_extras.object_utils import world_to_camera_view
bpy.utils.register_class(studio.LUMORA_OT_studio)
for style in ("PORTRAIT", "NEON"):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(location=(3, 1, .8))
    obj = bpy.context.object
    obj.scale = (.3, .45, 1.2)
    bpy.context.view_layer.update()
    assert bpy.ops.lumora.studio(style=style) == {'FINISHED'}
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    for vertex in obj.bound_box:
        from mathutils import Vector
        point = world_to_camera_view(scene, scene.camera, obj.matrix_world @ Vector(vertex))
        assert 0 < point.x < 1 and 0 < point.y < 1
    result = gltf(send(handle(dict(operation="status")), "publish"))
    assert len(result["cameras"]) == 1 and len(result["meshes"]) == 2
    assert len(result["extensions"]["KHR_lights_punctual"]["lights"]) == 3
print("PASS portrait and neon studios, framing and GLB lighting")
