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
assert export(history.V6)
# Two sets share one native multi-reference annotation. A third piece
# hosts both sets and carries spot and face-specific material annotations.
host = dict(item(0,doc), id="revit-host", name="Column")
face = dict(key=host["id"], stable="host:1", geometry="a"*64)
spot = dict(id="spot",kind="elevation",references=[face],elevation=dict(point=[4,2,1.8],upper=5.9055))
finish = dict(id="paint",kind="tag",references=[face],finish=dict(material=dict(id="oak",revision="v2"),painted=True))
host["native"] = dict(host["native"],id=host["id"], notes=[spot,finish])
mra = dict(kind="rebarAnnotation", id="mra", references=refs, composite=dict(bars=2,style="Linear"))
bars = dict(count=3,layout="FixedNumber",path=[dict(a=[0,0,0],b=[1,0,0])],centerlines="b"*64,shape=dict(id="S"))
for part in (a,b):
    part["native"] = dict(part["native"],kind="rebar",hostId=host["id"],hostType="symbol",bars=bars,notes=[mra])
for bad in (dict(a["native"],hostId=a["id"]),dict(a["native"],notes=[dict(mra,composite=dict(bars=3))]),
            dict(a["native"],bars=dict(bars,count=0)),dict(a["native"],notes=[spot])):
    reject(lambda: history.native_digest(bad,doc,a["id"],"r1"))
# Fresh scene avoids importing into an older revision of the same logical pieces.
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
history.save(ctx.scene,doc,{})
link._publish([a,b,host],doc)
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "special.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
ctx = bpy.context
pieces = {o[link.IDENTITY]:o for o in ctx.scene.objects if o.get(link.DOCUMENT)==doc}
bpy.ops.object.select_all(action="DESELECT")
ctx.view_layer.objects.active = pieces[a["id"]]
assert bpy.ops.lumora.annotation_targets() == {"FINISHED"}
assert len(ctx.selected_objects)==3 and set(ctx.selected_objects)==set(pieces.values())
assert {r["id"]:r["native"] for r in export(history.ACTION)} == {r["id"]:r["native"] for r in (a,b,host)}
for old in (history.V6,history.PREVIOUS,"lumora.blender.revitTransfer4"):
    reject(lambda: export(old))
print("PASS · Rebar annotation and host selection, elevation, material and legacy protection")
assert len(export(history.V7)) == 3
# Traverse a lap followed by a coupler without using an annotation.
c = dict(a,id="revit-c",name="Variable")
path = bars["path"]
free = dict(bars,layout="FreeForm",path=[],shape=None,free=dict(style="Standard",varying=True,
            rows=[path,[dict(a=[0,0,1],b=[2,0,1])],[dict(a=[0,0,2],b=[3,0,2])]]))
custom = dict(bars,layout="CustomSpacing",formula="1 2",excluded=[1],moves=[dict(index=2)])
cut = dict(leftEnd=1,rightEnd=0,position="Middle")
chain = dict(keys=[a["id"],b["id"]],cuts=[cut],parent=custom)
joint = dict(id="revit-j",sockets=[dict(key=b["id"],end=1),dict(key=c["id"],end=0)])
c["native"] = dict(a["native"],id=c["id"],bars=free,couplers=[joint],notes=[])
a["native"] = dict(a["native"],bars=custom,splice=chain,notes=[])
b["native"] = dict(b["native"],bars=custom,splice=chain,couplers=[joint],notes=[])
for bad in (dict(b["native"],splice=dict(chain,cuts=[dict(cut,rightEnd=1)])),
            dict(b["native"],bars=dict(custom,excluded=[2])),dict(b["native"],couplers=[joint,joint]),
            dict(b["native"],bars=dict(free,count=4)),dict(b["native"],splice=dict(chain,keys=["dup","dup"]))):
    reject(lambda: history.native_digest(bad,doc,b["id"],"r1"))
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
history.save(ctx.scene,doc,{})
link._publish([a,b,c,host],doc)
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "joins.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
ctx = bpy.context
pieces = {o[link.IDENTITY]:o for o in ctx.scene.objects if o.get(link.DOCUMENT)==doc}
bpy.ops.object.select_all(action="DESELECT")
ctx.view_layer.objects.active = pieces[c["id"]]
assert bpy.ops.lumora.annotation_targets() == {"FINISHED"}
assert len(ctx.selected_objects)==4 and set(ctx.selected_objects)==set(pieces.values())
assert {r["id"]:r["native"] for r in export(history.ACTION)} == {r["id"]:r["native"] for r in (a,b,c,host)}
reject(lambda: export(history.V7))
print("PASS · Splice and coupler chain, excluded bars, free rows, variable lengths and legacy protection")
addon.unregister()
print("PASS · Angular and radial dimensions, multi-tags, viewless locks, RVT-scoped selection and .blend")
