"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_batches.py"""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender
from lumora_blender import bim, bim_ai, scene
from lumora_blender.link import LinkError


def reject(fn, payload, code):
    try:
        fn(payload)
    except LinkError as e:
        assert e.code == code, e.code
    else:
        raise AssertionError(code)


lumora_blender.register()
scene._bonsai_file = lambda: (None, None)
cube = bpy.context.active_object
for i in range(1, 83):
    obj = cube.copy()
    obj.location = (i, 0, 3 * (i % 3))
    bpy.context.scene.collection.objects.link(obj)
bpy.ops.object.select_all(action="SELECT")
reject(bim_ai.capture, {}, "BIM_SELECTION_LIMIT")
assert len(bim_ai.capture({"batched": True})["objects"]) == 83
obj.hide_set(True)
assert len(bim_ai.capture({"batched": True, "visible": True})["objects"]) == 82
empty = bpy.data.objects.new("Empty mesh", bpy.data.meshes.new("Empty"))
bpy.context.scene.collection.objects.link(empty)
empty.hide_viewport = True
bpy.ops.object.select_all(action="DESELECT")
model = bim_ai.capture_model({})
rows = model["objects"]
assert model["skipped"] == {"noFaces": 1, "readOnly": 0}
assert len(rows) == 83 and len({row["id"] for row in rows}) == 83
hidden = next(row for row in rows if row["name"] == obj.name)
assert hidden["base"] == 2 and not bim.edits(obj)
changes = [{"id": row["id"], "category": "IfcWall", "level": "Piso " + str(row["base"]),
            "properties": {"Codigo": int(row["id"])}} for row in rows]
token = model["snapshot"]
reject(bim_ai.apply, {"snapshot": token, "changes": changes[:-1] + [changes[0]]}, "AI_INVALID_EDITS")
assert not bim.edits(cube)
obj.location.z += 2
reject(bim_ai.apply, {"snapshot": token, "changes": changes}, "AI_SELECTION_CHANGED")
assert not bim.edits(cube)
obj.location.z -= 2
bpy.ops.ed.undo_push(message="Before BIM")
payload = {"snapshot": bim_ai.capture_model({})["snapshot"], "changes": changes}
assert bim_ai.apply(payload) == bim_ai.apply(payload) == {"count": 83}
for row in rows:
    mesh = bpy.data.objects[row["name"]]
    assert bim.current(mesh) == ("IfcWall", "Piso " + str(row["base"]))
    assert bim.properties(mesh)["Codigo"] == int(row["id"])
assert not bim.edits(empty)
if bpy.ops.ed.undo.poll():
    assert "FINISHED" in bpy.ops.ed.undo()
    assert all(not bim.edits(mesh) for mesh in bpy.context.scene.objects)
    print("PASS single undo for all 83 meshes")
lumora_blender.unregister()
print("PASS whole model, hidden meshes, batch IDs, stale snapshot, atomic apply")
