"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_blend.py"""
import base64
import struct
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch, Mock
from types import SimpleNamespace
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import bim_ai, bim_blend, bim_draft
from lumora_blender.link import LinkError


def reject(code, **message):
    try:
        bim_blend.handle(message)
    except LinkError as exc:
        assert exc.code == code, (exc.code, code)
    else:
        raise AssertionError(code)


addon.register()
with tempfile.TemporaryDirectory() as root, patch.object(bpy.utils, "user_resource", return_value=None) as folder:
    folder.return_value = root
    path = Path(root) / "Edificio Ñ.blend"
    obj = bpy.context.active_object
    obj.name = "Muro"
    bpy.context.scene.name = "Planta baja"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    original = path.read_bytes()
    obj.location.x = 4
    capture = bim_ai.capture_model({"syncSelection": True})
    source = capture["source"]
    message = dict(operation="copy", snapshot=capture["snapshot"], model=source["model"])
    reject("AI_SELECTION_CHANGED", **{**message, "snapshot": "stale"})
    with patch.object(bim_blend.model_files, "MAX_BYTES", 10):
        reject("FILE_TOO_LARGE", **message)
    copy = bim_blend.handle({**message, "withPreview": True})
    png = base64.b64decode(copy["preview"], validate=True)
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and len(copy["preview"]) <= 160000
    assert all(0 < size <= 256 for size in struct.unpack(">II", png[16:24]))
    image_path = Path(root) / "preview.png"
    image_path.write_bytes(png)
    image = bpy.data.images.load(str(image_path))
    assert max(image.pixels[:]) > 0
    bpy.data.images.remove(image)
    assert "preview" not in bim_blend.handle(message)
    assert path.read_bytes() == original and bpy.data.filepath == str(path)
    assert base64.b64decode(copy["base64"]).startswith(b"BLENDER")
    assert copy["name"] == path.name and copy["scene"] == bpy.context.scene.name
    obj.location.x = 9
    reject("BIM_DRAFT_CHANGED", **message)
    request = dict(**copy, operation="open", current="clean", confirmed=True, model=source["model"])
    reject("BLEND_DIRTY", **{**request, "confirmed": False})
    # Background Blender always sets is_dirty, even immediately after saving.
    if bpy.data.is_dirty:
        reject("BLEND_DIRTY", **request)
    with patch.object(bim_blend, "_check_open", return_value="clean"):
        reject("BLEND_DIRTY", **{**request, "current": "old"})
        reject("BLEND_INTEGRITY", **{**request, "digest": "0"*64})
        reject("BIM_DRAFT_CHANGED", **{**request, "scene": "Otra"})
        for name in ["../other.blend", "CON.blend", "bad.txt", "C:\\bad.blend"]:
            reject("BLEND_NAME", **{**request, "name": name})
        assert bpy.data.filepath == str(path) and obj.location.x == 9
        op = Mock(wraps=bpy.ops.wm.open_mainfile)
        api = SimpleNamespace(context=bpy.context, utils=bpy.utils, data=bpy.data,
                              ops=SimpleNamespace(wm=SimpleNamespace(open_mainfile=op)))
        with patch.object(bim_blend, "bpy", api):
            bim_blend.handle(request)
        assert op.call_args.kwargs["use_scripts"] is False and op.call_args.kwargs["load_ui"] is False
    saved = Path(bpy.data.filepath)
    assert saved != path and saved.name == path.name and saved.read_bytes() == base64.b64decode(copy["base64"])
    assert bpy.data.objects["Muro"].location.x == 4
    restored = bim_draft.handle({"workspace":"review","operation":"resumeCloud","source":source})
    assert restored["capture"]["source"] == source
    assert restored["capture"]["snapshot"] != capture["snapshot"]
addon.unregister()
print("PASS private .blend copy, verified safe open and resume")
