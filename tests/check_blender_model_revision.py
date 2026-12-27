"""Use only with blender -b --factory-startup --python-exit-code 1."""
import base64
import hashlib
from pathlib import Path
from unittest.mock import patch
import sys
import tempfile
import os
import bpy

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import bim_blend, bim_draft, scene
from lumora_blender.link import LinkError

def open_copy(name, raw, clean=True):
    # Blender background always reports a dirty UI. Simulate the saved UI
    # only for open, keeping the actual file operators and token checks.
    if clean:
        with patch.object(bim_blend, "_check_open", return_value="saved"):
            return open_copy(name, raw, False)
    return bim_blend.handle(dict(operation="openModel", name=name, confirmed=True,
        current=bim_blend._check_open(), size=len(raw), digest=hashlib.sha256(raw).hexdigest(),
        base64=base64.b64encode(raw).decode()))

def save(token):
    return bim_blend.handle(dict(operation="saveModel", confirmed=True, token=token))

def refused(fn):
    try:
        fn()
    except LinkError:
        return
    raise AssertionError("wrong session accepted")

bpy.app.handlers.load_pre.append(bim_draft.new_file)
with tempfile.TemporaryDirectory() as tmp:
    os.environ["LOCALAPPDATA"] = tmp
    os.environ["BLENDER_USER_DATAFILES"] = tmp
    original = Path(tmp, "site.blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(original), compress=False)
    raw = original.read_bytes()
    first = open_copy("site.blend", raw)
    bpy.data.objects["Cube"].name = "Beam"
    bpy.ops.mesh.primitive_cube_add()
    refused(lambda: open_copy("site.blend", raw, False))
    changed = save(first["token"])
    assert original.read_bytes() == raw
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(tmp,"other.blend")))
    second = open_copy("site.blend", base64.b64decode(changed["base64"]))
    assert "Beam" in bpy.data.objects
    refused(lambda: save(first["token"]))
    glb = scene._glb_bytes()
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(tmp,"test.blend")))
    third = open_copy("model.glb", glb)
    assert len([o for o in bpy.data.objects if o.type == "MESH"]) == 2
    assert base64.b64decode(save(third["token"])["base64"])[:4] == b"glTF"
    refused(lambda: save(second["token"]))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    refused(lambda: save(third["token"]))
print("PASS editable copies, isolation, stale/dirty guard, .blend and GLB")
