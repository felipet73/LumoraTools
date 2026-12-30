"""Packaged Blender, detached trial, confirmation, saved file and IFC round trip."""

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
from lumora_blender import frame_link, frame_panel, frame_ifc, rebar_panel, steel_checks, resize_panel
from lumora_blender.link import LinkError
from test_joint_design import PROJECT, CONTEXT, RULES, documents

ctx = bpy.context
action = frame_link.HANDLERS["jointCatalog"]
source = dict(projectId=PROJECT, contextId=CONTEXT)
before = action(dict(source, operation="read"))
files = documents()
if evidence := os.environ.get("FRAME_JOINT_FILES"):
    files = json.loads(Path(evidence).read_text(encoding="utf-8"))
payload = dict(source, revision=before["revision"], files=files, rules=RULES)
original = ctx.scene[frame_panel.KEY]
trial = action(dict(payload, operation="design"))
while "turn" in trial:
    print(trial["progress"], flush=True)
    request = dict(source, revision=before["revision"], operation="step", turn=trial["turn"])
    trial = action(request)
assert ctx.scene[frame_panel.KEY] == original and resize_panel.PLAN["changed"], trial.get("blocked")
assert trial["summary"]["pending"] == 27
commit = dict(payload, operation="confirmDesign", proof=trial["proof"])


def stale(request):
    try:
        action(request)
    except LinkError as exc:
        assert exc.code == "JOINT_STALE", exc.code
    else:
        raise AssertionError("stale proposal accepted")


stale(request)
stale(dict(commit, rules=dict(RULES, ciclos=45)))
stale(dict(commit, proof="bogus"))
assert action(commit) == trial
stale(commit)
if folder := os.environ.get("FRAME_DEMO"):
    example_file = Path(folder) / "Comercial.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(example_file), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(example_file))
    model = frame_panel.solved(ctx)
    cages = rebar_panel.collect(ctx.scene, model)
    report = steel_checks.audit(model, cages)
    assert report["summary"] == trial["summary"]
    (Path(folder) / "Comercial.ifc").write_bytes(frame_ifc.snapshot(model, cages))
    (Path(folder) / "Resultado.json").write_text(
        json.dumps(trial, ensure_ascii=False, indent=2), encoding="utf-8"
    )
updated = action(dict(source, operation="read"))
assert updated["linked"] and updated["count"] == before["count"] == 216
assert len(updated["sources"]) == 6 and updated["sources"][0]["extraction"]["reviewed"]
assert updated["review"] == trial["review"]
assert [g["length"] for g in updated["review"]["groups"]] == [90, 13, 16]
print("PASS · commercial joint design · 216 devices · 27 reviews · no new failures")
