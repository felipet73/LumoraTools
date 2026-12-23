"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_shared.py"""
import base64
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_blender_bim_compare import addon
from lumora_blender import bim_blend, bim_draft, bim_restore, bim_preview_3d, bim_compare
from lumora_blender.link import LinkError
from types import SimpleNamespace


def reject(message, error):
    try:
        bim_restore.handle(message)
    except LinkError as exc:
        assert exc.code == error, exc.code
        return
    raise AssertionError(error)


addon.register()
with tempfile.TemporaryDirectory() as root:
    path = Path(root) / "Edificio.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    original = path.read_bytes()
    image = bpy.data.images.new("Roble", width=16, height=16)
    image.generated_color = (.5, .3, .1, 1.)
    image.filepath_raw = "//Roble.png"
    image.file_format = "PNG"
    image.use_fake_user = True
    image.save()
    texture = Path(root) / "Roble.png"
    expected = texture.read_bytes()
    model = bim_draft.model_key()
    result = bim_restore.handle(dict(operation="begin",workspace="test",model=model,
        file=dict(name=path.name,scene=bpy.context.scene.name)))
    assert result["packGroup"]
    msg = dict(operation="packGroup",token=result["token"],key="plan",
               model=model,confirmed=True,version="view")
    reject(msg,"BLEND_ELEMENTS_CHANGED")
    session = bim_restore._current
    session.plan = ("plan",[],[])
    preview = object.__new__(bim_preview_3d.InteractivePreview)
    area = next(a for a in bpy.context.screen.areas if a.type == "VIEW_3D")
    bim_compare.Viewport.__init__(preview, area)
    area.spaces.active.show_object_viewport_mesh = False
    preview.selection = SimpleNamespace(version="view")
    session.preview = preview
    reject(dict(msg,version="stale"),"BLEND_GROUP_STALE")
    reject(dict(msg,confirmed=False),"BIM_DRAFT_CHANGED")
    reject(dict(msg,model="bad"),"BIM_DRAFT_CHANGED")
    with patch.object(bim_blend.bim_resources,"edited_images",return_value={"count":1}):
        reject(msg,"BLEND_UNSAVED_IMAGES")
    packed = bim_blend.finish(bim_restore.handle(msg))
    assert bim_restore._current is session and session.preview is preview
    assert not area.spaces.active.show_object_viewport_mesh
    assert packed["resources"]["packed"] == 1
    assert not packed["resources"]["external"]["count"]
    assert path.read_bytes() == original and not image.packed_file
    texture.unlink()
    missing = bim_blend.finish(bim_restore.handle(msg))
    assert missing["resources"]["missing"]["count"] == 1
    preview.restore_settings()
    session.preview = None
    bim_restore.reset()
    target = Path(root) / "Received.blend"
    target.write_bytes(base64.b64decode(packed["base64"]))
    bpy.ops.wm.open_mainfile(filepath=str(target), load_ui=False, use_scripts=False)
    assert bpy.data.images["Roble"].packed_file.data == expected
addon.unregister()
print("PASS confirmed group copy, external texture fidelity, unsaved pixels, missing resource, stale preview and unchanged source")
