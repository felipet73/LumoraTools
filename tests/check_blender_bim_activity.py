"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_activity.py"""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender
from lumora_blender import bim_blend, bim_draft
from lumora_blender.bim_preview_groups import _key
from lumora_blender.link import LinkError


def key(obj):
    return _key({"type": obj.type, "uid": obj.get("GlobalId"), "name": obj.name})


def reject(message, code):
    try:
        bim_blend.handle(message)
    except LinkError as exc:
        assert exc.code == code, exc.code
    else:
        raise AssertionError(code)


lumora_blender.register()
ctx = bpy.context
ctx.preferences.view.smooth_view = 0
a = ctx.active_object
a["GlobalId"] = "stable-wall"
bpy.ops.mesh.primitive_cube_add(location=(10, 2, 4))
b = ctx.active_object
bpy.ops.mesh.primitive_cube_add(location=(20, 0, 4))
c = ctx.active_object
keys = [key(a), key(b)]
a.name = "Renamed after the group was saved"
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "Building.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    source = bim_blend._encoded(path, path.name, ctx.scene.name)
    model = bim_draft.model_key()
    status = bim_blend.handle(dict(operation="activityStatus"))
    original = dict(source, operation="open", model=model, confirmed=True,
                    current="clean", activityDocument=status["document"])
    c.location.x += 1
    ctx.view_layer.update()
    bpy.ops.mesh.primitive_cube_add()
    reject(original, "BLEND_DIRTY")
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    reject(original, "BIM_DRAFT_CHANGED")
    # Background Blender always reports dirty, even after a fresh load.
    with patch.object(bim_blend, "_check_open", return_value="clean"):
        opened = bim_blend.handle(dict(original,
            activityDocument=bim_blend.handle(dict(operation="activityStatus"))["document"]))
    assert opened["document"] != status["document"] and opened["model"] == model
    msg = dict(operation="activityFocus", document=opened["document"], model=model, members=keys)
    reject(dict(msg, model="0"*64), "BLEND_GROUP_STALE")
    reject(dict(msg, document=status["document"]), "BIM_DRAFT_CHANGED")
    reject(dict(msg, members=[keys[0]]*2), "BLEND_GROUP_STALE")
    assert bim_blend.handle(msg)["selected"] == 2
    assert {key(o) for o in ctx.selected_objects} == set(keys)
    rv = next(area for area in ctx.screen.areas if area.type == "VIEW_3D").spaces.active.region_3d
    assert (rv.view_location - Vector((5, 1, 2))).length < 1e-4, rv.view_location
    a, b = [next(obj for obj in ctx.scene.objects if key(obj) == k) for k in keys]
    b.hide_set(True)
    result = bim_blend.handle(msg)
    assert result["blocked"] == 1 and result["selected"] == 1 and b.hide_get()
    other = next(obj for obj in ctx.scene.objects if obj.type == 'MESH' and obj not in (a, b))
    other["GlobalId"] = "stable-wall"
    result = bim_blend.handle(dict(msg, members=keys+["f"*64]))
    assert result == dict(selected=0, total=3, blocked=1, ambiguous=1, missing=1)
    assert ctx.active_object == a and a.select_get() and b.hide_get()
lumora_blender.unregister()
print("PASS activity open, document guard, stable IDs, group framing and hidden or missing pieces")
