"""Blender headless test for read-only preview and project-scoped attachment."""

import json
import os
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, os.environ.get("FRAME_ADDON", str(Path(__file__).resolve().parents[1] / "blender")))
if filename := os.environ.get("FRAME_JOINTS"):
    import lumora_blender

    lumora_blender.register()
    bpy.ops.wm.open_mainfile(filepath=filename)
else:
    import check_blender_joints
from lumora_blender import frame_link, frame_panel, frame_ifc, rebar_panel, steel_checks
from lumora_blender.link import LinkError
from test_joint_catalog import PROJECT, CONTEXT, RULES, example

ctx = bpy.context
action = frame_link.HANDLERS["jointCatalog"]
source = dict(projectId=PROJECT, contextId=CONTEXT)
before = action(dict(source, operation="read"))
assert before["count"] == 216
payload = dict(source, revision=before["revision"], files=example(), rules=RULES)
preview = action(dict(payload, operation="preview"))
print("preview", preview["summary"], flush=True)
assert preview["summary"]["pending"] == 27
assert "jointLibrary" not in frame_panel.solved(ctx)


def rejects(message, code):
    try:
        action(message)
    except LinkError as exc:
        assert exc.code == code
    else:
        raise AssertionError(code)


commit = dict(payload, operation="apply", proof=preview["proof"])
rejects(dict(commit, rules=dict(RULES, ciclos=60)), "JOINT_STALE")
actual = action(commit)
assert preview == actual
rejects(commit, "JOINT_STALE")
rejects(dict(source, projectId=CONTEXT, operation="read"), "JOINT_PROJECT")
if folder := os.environ.get("FRAME_DEMO"):
    example_file = Path(folder) / "Catalogo.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(example_file), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(example_file))
    model = frame_panel.solved(ctx)
    cages = rebar_panel.collect(ctx.scene, model)
    report = steel_checks.audit(model, cages)
    assert report["summary"] == actual["summary"]
    (Path(folder) / "Catalogo.ifc").write_bytes(frame_ifc.snapshot(model, cages))
    (Path(folder) / "Resultado.json").write_text(
        json.dumps(actual, ensure_ascii=False, indent=2), encoding="utf-8"
    )
updated = action(dict(source, operation="read"))
assert updated["linked"] and len(updated["sources"]) == 2 and updated["review"] == actual["review"]
assert action(dict(source, operation="remove", revision=updated["revision"]))["removed"]
assert "jointLibrary" not in frame_panel.solved(ctx)
assert action(dict(source, operation="read"))["count"] == 216
print("PASS · joint catalog, confirmed snapshot, isolated projects, unlink without changing geometry")
