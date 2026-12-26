"""Keep Revit annotation sets intact across selection, disk and transfer."""
from pathlib import Path
import sys
import tempfile

import bpy

assert bpy.app.background and "--factory-startup" in sys.argv and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import revit_link as link, revit_history as history
from lumora_blender.link import LinkError

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
addon.register()
doc = "rvt-test"
refs = [dict(key=f"revit-{i}", stable=f"{i}:face") for i in range(2)]
branches = [dict(stable="1:face", visible=False), dict(stable="0:face", visible=True, elbow=[1,2,0])]
group = dict(mode="ShowSpecificLeaders", merged=False, branches=branches)
tag = dict(kind="tag", id="tag", references=refs, leader=True, group=group)
arc = dict(center=[0,0,0], radius=2, x=[1,0,0], y=[0,1,0], sweep=1.25)
notes = [tag, dict(kind="angular", id="ang", references=refs, arc=arc),
         dict(kind="alignment", id="align", references=refs, viewId="", context=dict(level="PB"))]


def item(index, document):
    source = f"revit-{index}"
    native = dict(document=document, id=source, revision="r1", kind="family", typeId="symbol", typeRevision="t1",
                  levelId="PB", parameters=[], ports=[], notes=notes+[
                      dict(id="rad", kind="radial", references=[refs[index]])])
    return dict(id=source, name=f"Piece {index}", category="IfcDoor", level="PB", revision="r1", native=native,
                vertices=[[0,0,0],[1,0,0],[0,1,0]], faces=[[0,1,2]], color=[55,66,77], properties={})


def reject(fn):
    try:
        fn()
        raise AssertionError("unsafe transfer accepted")
    except LinkError as exc:
        assert exc.code == "REVIT_STALE"


def export(action):
    return list(link._export(dict(type=action, selected=False), doc, streaming=True))


a, b = (item(i,doc) for i in range(2))
for bad in (dict(tag, group=dict(group, branches=branches[:1]*2)), dict(tag, references=refs[1:])):
    reject(lambda: history.native_digest(dict(a["native"],notes=[bad]),doc,a["id"],"r1"))
link._publish([a,b],doc)
link._publish([item(1,"another")],"another")
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "notes.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
ctx = bpy.context
bpy.ops.object.select_all(action="DESELECT")
pieces = {o[link.IDENTITY]:o for o in ctx.scene.objects if o.get(link.DOCUMENT)==doc}
ctx.view_layer.objects.active = pieces[a["id"]]
pieces[b["id"]].hide_set(True)
assert history.annotation_targets(ctx) == ([pieces[a["id"]]],1)
pieces[b["id"]].hide_set(False)
assert bpy.ops.lumora.annotation_targets() == {"FINISHED"}
assert set(ctx.selected_objects) == set(pieces.values())
rows = export(history.ACTION)
assert {r["id"]:r["native"] for r in rows} == {r["id"]:r["native"] for r in (a,b)}
reject(lambda: export(history.PREVIOUS))
addon.unregister()
print("PASS · Angular and radial dimensions, multi-tags, viewless locks, RVT-scoped selection and .blend")
