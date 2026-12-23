"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_focus.py"""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender
from lumora_blender import bim, bim_ai
from lumora_blender.link import LinkError


def reject(action, payload, expected):
    try:
        action(payload)
    except LinkError as exc:
        assert exc.code == expected, exc.code
    else:
        raise AssertionError(expected)


lumora_blender.register()
ctx = bpy.context
ctx.preferences.view.smooth_view = 0
a = ctx.active_object
bpy.ops.mesh.primitive_cube_add(location=(9, -3, 4))
b = ctx.active_object
a.select_set(True)
review = bim_ai.capture({"syncSelection": True})
ids = {r["name"]: r["id"] for r in review["objects"]}
x, y = ids[a.name], ids[b.name]
message = {"snapshot": review["snapshot"], "objectId": y}
assert review["syncSelection"]
assert set(bim_ai.selection(message)["ids"]) == {x, y}
assert bim_ai.focus(message) == {"activeId": y, "ids": [y]}
assert ctx.active_object == b and not a.select_get()
area = next(area for area in ctx.screen.areas if area.type == "VIEW_3D")
assert (area.spaces.active.region_3d.view_location - b.location).length < 1e-4
assert not bim.edits(a) and not bim.edits(b)
a.select_set(True)
ctx.view_layer.objects.active = a
assert bim_ai.selection(message)["activeId"] == x
b.hide_set(True)
reject(bim_ai.focus, message, "BIM_NOT_SELECTABLE")
assert b.hide_get() and ctx.active_object == a
b.hide_set(False)
reject(bim_ai.focus, dict(message, objectId="99"), "AI_INVALID_EDITS")
reject(bim_ai.focus, dict(message, snapshot="bad"), "AI_SELECTION_CHANGED")
bpy.ops.mesh.primitive_cube_add(location=(-12, 1, 3))
outside = ctx.active_object
assert bim_ai.selection(message) == {"activeId": None, "ids": []}
changes = [{"id": x, "category": "IfcWall"}, {"id": y, "properties": {"Tipo": "Fijo"}}]
assert bim_ai.apply(dict(message, changes=changes)) == {"count": 2}
assert bim.current(a)[0] == "IfcWall" and bim.properties(b)["Tipo"] == "Fijo"
assert not bim.edits(outside)
reject(bim_ai.selection, message, "AI_SELECTION_CHANGED")
review = bim_ai.capture_model({"syncSelection": True})
target = next(r["id"] for r in review["objects"] if r["name"] == b.name)
message = {"snapshot": review["snapshot"], "objectId": target}
bim_ai.focus(message)
a.location.x += 5
reject(bim_ai.apply, dict(message, changes=[{"id": target, "level": "Otro"}]), "AI_SELECTION_CHANGED")
name = b.name
bpy.data.objects.remove(b, do_unlink=True)
outside.name = name
reject(bim_ai.focus, message, "AI_SELECTION_CHANGED")
lumora_blender.unregister()
print("PASS viewport framing, bidirectional selection, pinned objects and stale capture")
