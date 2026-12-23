"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_draft.py"""
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender
from lumora_blender import bim, bim_ai, bim_draft
from lumora_blender.link import LinkError


def call(operation, **message):
    return bim_draft.handle({"workspace": "test-user/project", "operation": operation, **message})


def reject(operation, expected, **message):
    try:
        call(operation, **message)
    except LinkError as e:
        assert e.code == expected, e.code
    else:
        raise AssertionError(expected)


lumora_blender.register()
with tempfile.TemporaryDirectory() as folder:
    config = bpy.utils.user_resource
    bpy.utils.user_resource = lambda *args, **kwargs: folder
    a = bpy.context.active_object
    a.name = "Z"
    a["Codigo"] = "Private"
    bpy.ops.mesh.primitive_cube_add(location=(3, 0, 2))
    b = bpy.context.active_object
    b.name = "A"
    a.select_set(True)
    path = str(Path(folder) / "example.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    data_key = bim_draft.model_key()
    assert call("status") == {"unsavedFile": False, "saved": None, "model": data_key, "blendFiles": True, "packResources": True, "relinkResources": True}
    data = bim_ai.capture({"syncSelection": True})
    token = data["snapshot"]
    x, y = [o["id"] for o in data["objects"]]
    rows = [{"proposal": {"id": x}, "decision": "approved"},
            {"proposal": {"id": y}, "decision": "pending"}]
    draft = {"rows": rows, "page": 0}
    reject("save", "BIM_DRAFT_INVALID", snapshot=token, draft={"rows": rows[:1]})
    saved = call("save", snapshot=token, draft=draft)
    assert saved["pending"] == 1 and saved["total"] == 2
    assert call("status", workspace="other")["saved"] is None
    reject("save", "BIM_DRAFT_CONFLICT", snapshot=token, draft=draft)
    reject("delete", "BIM_DRAFT_CONFLICT", revision="old")
    saved = call("save", revision=saved["revision"], snapshot=token, draft=draft)
    rev = saved["revision"]
    raw = next(Path(folder).glob("*.json")).read_text()
    assert "Private" not in raw and token not in raw
    assert not bim.edits(a) and not bim.edits(b)
    a.location.z += 1
    reject("save", "BIM_DRAFT_CHANGED", revision=rev, snapshot=token, draft=draft)
    assert call("status")["saved"] == saved
    a.location.z -= 1
    bim_ai.reset()
    bpy.ops.object.select_all(action="DESELECT")
    a.location.x += 1
    reject("resume", "BIM_DRAFT_CHANGED", revision=rev)
    a.location.x -= 1
    a["Codigo"] = "Other"
    reject("resume", "BIM_DRAFT_CHANGED", revision=rev)
    a["Codigo"] = "Private"
    bpy.data.objects.remove(b, do_unlink=True)
    bpy.ops.mesh.primitive_cube_add(location=(3, 0, 2))
    bpy.context.active_object.name = "A"
    reject("resume", "BIM_DRAFT_CHANGED", revision=rev)
    bpy.ops.wm.open_mainfile(filepath=path)
    bpy.ops.object.select_all(action="DESELECT")
    resumed = call("resume", revision=rev)
    fresh = resumed["capture"]
    assert fresh["objects"] == data["objects"] and fresh["snapshot"] != token
    assert resumed["draft"] == draft
    assert not bpy.context.selected_objects
    change = {"id": x, "level": "Nivel 2"}
    assert bim_ai.apply({"snapshot": fresh["snapshot"], "changes": [change]}) == {"count": 1}
    assert bim.current(bpy.data.objects["Z"])[1] == "Nivel 2"
    assert not bim.edits(bpy.data.objects["A"])
    call("delete", revision=rev)
    assert call("status")["saved"] is None
    bpy.utils.user_resource = config
lumora_blender.unregister()
print("PASS resume after file reload, selection changes, versioning, stale geometry and data")
