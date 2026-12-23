"""Real native scene archives. Run in a factory Blender with --python-exit-code 1."""
from pathlib import Path
import base64
import json
import sys
import tempfile
from unittest.mock import patch
from uuid import uuid4

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import bim_blend, lumora_scene
from lumora_blender.link import LinkError


def send(op, **extra):
    return bim_blend.finish(lumora_scene.handle(dict(operation=op, confirmed=True,
                                                     document=doc, **extra)))


def reject(code, op, **extra):
    try:
        send(op, **extra)
    except LinkError as exc:
        assert exc.code == code, exc.code
    else:
        raise AssertionError(code)


scene = bpy.context.scene
scene.name = "Personaje"
doc = lumora_scene.handle({"operation": "status"})["document"]
obj = scene.objects["Cube"]
obj.modifiers.new("Bisel", 'BEVEL').width = .17
obj.keyframe_insert("location", frame=1)
obj.location.x = 2
obj.keyframe_insert("location", frame=32)
snap = send("snapshot")
obj.modifiers["Bisel"].width = .42
reject("BIM_DRAFT_CHANGED", "blend", ticket="wrong")
copy = send("blend", ticket=snap["ticket"])
assert copy["name"] == "LumoraScene.blend" and not bpy.data.filepath
assert base64.b64decode(copy["base64"]).startswith(b"BLENDER")
reject("BIM_DRAFT_CHANGED", "blend", ticket=snap["ticket"])
raw = base64.b64decode(snap["base64"])
assert json.loads(raw[20:20+int.from_bytes(raw[12:16], "little")])["animations"]

with tempfile.TemporaryDirectory() as root:
    path = Path(root)/"Prueba.blend"
    image = bpy.data.images.new("Rostro", width=16, height=16)
    image.filepath_raw = str(Path(root)/"Retrato.png")
    image.file_format = "PNG"
    image.save()
    image.use_fake_user = True
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    original = path.read_bytes()
    doc = lumora_scene.handle({"operation":"status"})["document"]
    obj.modifiers["Bisel"].width = .29
    ticket = send("snapshot")["ticket"]
    obj.modifiers["Bisel"].width = .54
    copy = send("blend", ticket=ticket)
    assert copy["resources"]["packed"] >= 1
    assert path.read_bytes() == original and not image.packed_file
    (Path(root) / "Retrato.png").unlink()
    rev = {"sceneId":str(uuid4()), "version":4, "name":"Personaje"}
    request = dict(copy, current="clean", revision=rev)
    if bpy.data.is_dirty:
        reject("BLEND_DIRTY", "openBlend", **request)
    with patch.object(bpy.utils, "user_resource", return_value=root), \
         patch.object(bim_blend, "_check_open", return_value="clean"):
        reject("BLEND_INTEGRITY", "openBlend", **{**request, "digest":"0"*64})
        assert obj.modifiers["Bisel"].width > .5
        opened = send("openBlend", **request)
    assert opened["revision"] == rev and opened["document"] != doc
    assert Path(bpy.data.filepath) != path and path.read_bytes() == original
    assert bpy.data.images["Rostro"].packed_file
    obj = bpy.context.scene.objects["Cube"]
    assert abs(obj.modifiers["Bisel"].width-.29) < .001 and obj.animation_data.action
    bpy.context.scene.frame_set(32)
    assert abs(obj.location.x-2) < .001
print("PASS native scene snapshot, frozen pair, modifiers, motion, packed images, safe reopen")
