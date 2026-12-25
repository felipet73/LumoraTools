"""blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_layout.py"""

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import cycle_link as bridge, metal_layout_ui as ui

addon.register()
scene = bpy.context.scene
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scene.lumora_struct_view = "STEEL"
scene.lumora_space.expanded = True
scene.lumora_space.cycleProject = "Muestra 096"
bpy.ops.lumora.space_steel(action="EXAMPLE")
objects = list(scene.objects)
assert bpy.ops.lumora.support_layout(action="NEW") == {"FINISHED"}
base = dict(projectId="10000000-0000-4000-8000-000000000001")
a = bridge.review(dict(base, operation="layoutRead"))
name = next(iter(a["ref"]))
assert bpy.ops.lumora.edit_support_layout(
    support=name,
    size=(1300, 1100),
    offset=(140, -85),
    plate=(760, 600),
    keys="-135 15 120 115 180 / 136 -28 147 110 205",
    anchors="-289 -225 / -305 225 / 305 -225 / 305 225 / 24 230",
) == {"FINISHED"}
b = bridge.review(dict(base, operation="layoutRead"))
assert a["revision"] != b["revision"]
b["layout"]["piles"][0][0] += 200
b["layout"]["piles"].append([175, -80])
b["layout"]["cap"][:2] = [35, -72]
msg = dict(base, layout=b["layout"], revision=b["revision"])
r = bridge.review(dict(msg, operation="layoutStudy"))["result"]
assert r["steel"]["summary"]["bars"] > 0 and "bars" not in r["steel"]
assert r["metrics"]["anchors"] == 17 and r["metrics"]["keys"] == 5
save = dict(msg, operation="layoutSave", confirm=True, source=r["source"])
updated = bridge.review(save)
assert updated["revision"] != b["revision"]
for payload, code in (
    (save, "LAYOUT_STALE"),
    (dict(operation="layoutRead", projectId="10000000-0000-4000-8000-000000000002"), "CYCLE_PROJECT"),
):
    try:
        bridge.review(payload)
        raise AssertionError(code)
    except ui.LinkError as exc:
        assert exc.code == code
scene.lumora_space.windY += 1
try:
    bridge.review(dict(save, revision=updated["revision"]))
    raise AssertionError("stale")
except ui.LinkError as exc:
    assert exc.code == "LAYOUT_STALE"
scene.lumora_space.windY -= 1
assert bpy.ops.lumora.support_layout(action="STUDY") == {"FINISHED"}
with TemporaryDirectory() as d:
    path = Path(d) / "study.json"
    bpy.ops.lumora.export_support_layout(filepath=str(path))
    report = json.loads(path.read_text())
    assert report["metrics"] == r["metrics"]
    assert len(report["steel"]["bars"]) == r["steel"]["summary"]["bars"]
assert bpy.ops.lumora.support_layout(action="REBAR") == {"FINISHED"}
cage = bpy.context.scene
assert cage != scene and list(scene.objects) == objects
physical = [ob for ob in cage.objects if ob.get("ifc_class") == "IfcReinforcingBar"]
assert len(physical) == r["steel"]["summary"]["bars"]
assert abs(sum(ob["Acero_kg"] for ob in physical) - r["steel"]["summary"]["kg"]) < 0.001
assert len({ob["layout_id"] for ob in physical}) == len(physical)
assert any(ob.get("Llave") == 2 and ob["Apoyo"] == name for ob in physical)
assert any(ob.get("Perno") == 5 and ob["Apoyo"] == name for ob in physical)
assert not cage.lumora_space.showSTM
cage.lumora_space.hideRebar = True
assert all(ob.hide_viewport for ob in physical)
cage.lumora_space.hideRebar = False
assert all(not ob.hide_viewport for ob in physical)
bpy.context.window.scene = scene
assert bpy.ops.lumora.support_layout(action="VIEW") == {"FINISHED"}
s = bpy.context.scene
assert s != scene and list(scene.objects) == objects and s.camera
assert sum(o.get("ifc_class") == "IfcPile" for o in s.objects) == 5
assert sum(o.name.startswith("Llave ") for o in s.objects) == 5
ped = next(ob for ob in s.objects if ob.get("ifc_class") == "IfcColumn" and ob.get("Apoyo") == name)
assert abs(ped.location.x - (a["ref"][name]["xy"][0] + 140) / 1000) < 1e-5
assert ped.hide_viewport
s.lumora_space.exposeCage = False
assert not ped.hide_viewport
s.lumora_space.exposeCage = True
assert any(o.get("lumora_stm") and not o.hide_viewport for o in s.objects)
s.lumora_space.showSTM = False
assert all(o.hide_viewport for o in s.objects if o.get("lumora_stm"))
s.lumora_space.showSTM = True
print("OK · Blender", bpy.app.version_string, r["metrics"])
if os.environ.get("LAYOUT_SAMPLE"):
    bpy.ops.wm.save_as_mainfile(filepath=os.environ["LAYOUT_SAMPLE"], compress=True)
with TemporaryDirectory() as d:
    file = str(Path(d) / "reopen.blend")
    origin = scene.name
    bpy.ops.wm.save_as_mainfile(filepath=file, compress=True, copy=True)
    bpy.ops.wm.open_mainfile(filepath=file)
    # The source is inactive while the separate field of forces is visible.
    assert bpy.context.scene.name != origin
    _, bars, options, geometry, _, saved = ui.inputs(bpy.data.scenes[origin])
    reopened = ui.calculate(bars, options, geometry)
    assert reopened["source"] == saved["source"]
    assert reopened["metrics"] == r["metrics"]
    assert reopened["steel"]["summary"] == saved["reinforcement"]
    bpy.context.window.scene = bpy.data.scenes[origin]
    # Force an access collision and verify isolation/restoration in the native scene.
    names, bars, options, geometry, _, saved = ui.inputs(bpy.context.scene)
    geometry["supports"][name]["offset"] = [260, -85]
    study = ui.calculate(bars, options, geometry)
    assert study["steel"]["conflicts"]
    ui.preview(bpy.context, study, True)
    affected = bpy.context.scene
    visible = {ob.name for ob in affected.objects if not ob.hide_viewport}
    assert bpy.ops.lumora.layout_pair(action="NEXT") == {"FINISHED"}
    pair = study["steel"]["conflicts"][0]
    assert {ob["layout_id"] for ob in bpy.context.selected_objects} == {pair["a"], pair["b"]}
    bpy.ops.lumora.layout_pair(action="ALL")
    assert visible == {ob.name for ob in affected.objects if not ob.hide_viewport}
addon.unregister()
