"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_bim_cloud.py"""
import json
from pathlib import Path
import sys
import tempfile
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender
from lumora_blender import bim, bim_ai, bim_draft
from lumora_blender.link import LinkError

lumora_blender.register()
with tempfile.TemporaryDirectory() as root:
    config = bpy.utils.user_resource
    bpy.utils.user_resource = lambda *a, **kw: root
    first = bpy.context.active_object
    first.name = "Private object name"
    first["Local"] = "Do not upload"
    bpy.ops.mesh.primitive_cube_add(location=(4, 0, 0))
    last = bpy.context.active_object
    last.name = "A"
    first.select_set(True)
    a = str(Path(root) / "Office.blend")
    second = Path(root) / "other-device"
    second.mkdir()
    b = str(second / "Office.blend")
    bpy.ops.wm.save_as_mainfile(filepath=a)
    capture = bim_ai.capture({"syncSelection": True})
    source = capture["source"]
    assert source["model"] == bim_draft.model_key()
    for private in [a, first.name, capture["snapshot"], first["Local"]]:
        assert private not in json.dumps(source)
    x, y = [o["id"] for o in capture["objects"]]
    token = capture["snapshot"]
    bim_ai.review_view({"snapshot": token, "operation": "isolate", "ids": [y]})
    draft = {"rows": [{"proposal": {"id": x}, "decision": "approved"},
                      {"proposal": {"id": y}, "decision": "pending"}]}
    def action(operation, **kwargs):
        return bim_draft.handle({"workspace": "scope", "operation": operation, **kwargs})
    local = action("checkpoint", snapshot=token, draft=draft)
    assert first.hide_get() and not bim.edits(first)
    payload = {"snapshot": token, "continueReview": True, "changes": [
        {"id": x, "level": "Low", "category": "IfcWall", "properties": {"A": 5}}]}
    result = bim_ai.apply(payload)
    assert result == bim_ai.apply(payload)
    assert not first.hide_get() and not bim.edits(last)
    assert bim.current(first) == ("IfcWall", "Low")
    fresh = result["capture"]
    assert fresh["source"]["fingerprint"] != source["fingerprint"]
    assert fresh["snapshot"] != token
    assert fresh["objects"][0]["manualLevel"] and fresh["objects"][0]["properties"]["A"] == 5
    bim_ai.focus({"snapshot": fresh["snapshot"], "objectId": y})
    draft["rows"][0]["decision"] = "applied"
    local = action("checkpoint", draft=draft, snapshot=fresh["snapshot"], revision=local["revision"], parent=local["revision"])
    action("confirm", revision=local["revision"])
    assert action("status")["saved"]["synced"]
    bpy.ops.wm.save_as_mainfile(filepath=b)
    bpy.ops.wm.open_mainfile(filepath=b)
    assert action("status")["saved"] is None
    try:
        action("resumeCloud", source=source)
    except LinkError as exc:
        assert exc.code == "BIM_DRAFT_CHANGED"
    else:
        raise AssertionError("accepted stale model")
    capture = action("resumeCloud", source=fresh["source"])["capture"]
    assert capture["source"] == fresh["source"]
    assert bim_ai.apply({"snapshot": capture["snapshot"], "changes": [{"id": y, "level": "Top"}]}) == {"count": 1}
    assert bim.current(bpy.data.objects["A"])[1] == "Top"
    assert bim.current(bpy.data.objects["Private object name"])[1] == "Low"
    bpy.utils.user_resource = config
lumora_blender.unregister()
print("PASS cloud restore after partial apply, private local data and stale model rejection")
