"""Keep Revit annotation sets intact across selection, disk and transfer."""
from pathlib import Path
import base64
from hashlib import sha256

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
assert len(export(history.V8)) == 4
# A variable bar uses the faces of a second host and the edge of a
# neighbour. The graph also contains two different splice options.
other = dict(host, id="revit-extra", name="Second host")
other["native"] = dict(host["native"], id=other["id"], notes=[])
d = dict(a,id="revit-d", name="Third segment")
mixed = dict(chain,keys=[d["id"],a["id"],b["id"]],cuts=[
    dict(cut,type=dict(id="lap1",revision="v1")),
    dict(cut,type=dict(id="lap2",revision="v1"),position="End2")])
assert history.mixed_chain(mixed)
d["native"] = dict(a["native"],id=d["id"],splice=mixed)
for row in (a,b):
    row["native"] = dict(row["native"],splice=mixed,couplers=[])
cover = dict(tag=1, kind="ToCover", offset=.025, edges=[],
             targets=[dict(face, key=other["id"], stable="extra:1")])
edge = dict(tag=2, kind="ToOtherRebar", targets=[], offset=None,
            edges=[dict(key=b["id"], index=2, distance=.04, positive=True)])
generator = dict(kind="Morphed", server="3e93bc3d-cc54-4af4-8296-4f201531a34b", cycle=2,
                 rules=[cover,edge], spacing=0, layout="CustomSpacing", formula="1 2",
                 workshop="Bent", parameters=["param"])
def generated(g):
    return dict(c["native"],bars=dict(free,free=dict(free["free"],generator=g)),couplers=[])
c["native"] = generated(generator)
for change in (dict(server="missing"),dict(rules=[cover,cover]),dict(formula=""),dict(cycle=-1),
               dict(rules=[dict(cover,targets=[])]),dict(rules=[dict(edge,edges=[])])):
    reject(lambda: history.native_digest(generated(dict(generator,**change)),doc,c["id"],"r1"))
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
history.save(ctx.scene,doc,{})
model = [a,b,c,d,host,other]
link._publish(model,doc)
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "rules.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
ctx = bpy.context
pieces = {o[link.IDENTITY]:o for o in ctx.scene.objects if o.get(link.DOCUMENT)==doc}
bpy.ops.object.select_all(action="DESELECT")
ctx.view_layer.objects.active = pieces[c["id"]]
assert bpy.ops.lumora.annotation_targets() == {"FINISHED"}
assert len(ctx.selected_objects)==6 and set(ctx.selected_objects)==set(pieces.values())
assert {r["id"]:r["native"] for r in export(history.ACTION)} == {r["id"]:r["native"] for r in model}
reject(lambda: export(history.V8))
print("PASS · Server rules, host faces, rebar targets, mixed laps, disk and legacy gate")
# A dimension on a different surviving segment reaches a witness outside
# the splice. Updated notes and couplers come back in the commit receipt.
other = dict(other, id="revit-outside", native=dict(other["native"], id="revit-outside"))
lock = dict(id="dim", kind="dimension", references=[refs[1], dict(key=other["id"],stable="x")],
            segments=[dict(locked=True,prefix="L")])
new_tag = dict(tag, origin=[3,2,1])
new_joint = dict(joint, mark="A-7")
link._publish([other],doc)
updates = []
for row in (a,b,c):
    data = dict(row["native"], revision="r2")
    if row is not c:
        data["notes"] = [new_tag] + ([lock] if row is b else [])
    if row is not a:
        data["couplers"] = [new_joint]
    updates.append(dict(id=row["id"], revision="r2", before="r1", stamp="a"*64, native=data))
batch = dict(op="commit", document=doc, scope=link.scene_scope(ctx.scene), rows=updates)
assert history.control(dict(format=link.FORMAT,batch=batch)) == {"count":3}
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "partial.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
ctx = bpy.context
entries = history.read(ctx.scene,doc)
assert history.chain_summary(entries,doc,mixed) == (1,1,1,1)
assert history.chain_summary({k:r for k,r in entries.items() if k!=b["id"]},doc,mixed) is None
pieces = {o[link.IDENTITY]:o for o in ctx.scene.objects if o.get(link.DOCUMENT)==doc}
ctx.view_layer.objects.active = pieces[a["id"]]
targets, missing = history.annotation_targets(ctx)
assert not missing and pieces[other["id"]] in targets
returned = {r["id"]:r["native"] for r in export(history.ACTION)}
assert all(returned[r["id"]] == r["native"] for r in updates)
print("PASS · Partial splice, transitive witness, shared tag, lock and current coupler after receipt and reopen")
# A coupler can have no mesh in Blender. Its own references still belong
# to its connected bars and must not be mistaken for another missing piece.
assert len(export(history.V9)) == len(returned)
socket = dict(new_joint, type=dict(id="sleeve",revision="t1"))
target = dict(key=socket["id"], stable="sleeve:1", couplerType="sleeve")
sleeve_tag = dict(kind="tag",id="sleeve-label",references=[target],origin=[6,1,2])
sleeve_dim = dict(lock,id="sleeve-length", references=[target,lock["references"][1]],globalId="gap")
alignment = dict(kind="alignment",id="sleeve-axis",references=[target,face],context=dict(level="PB"),viewId="")
receipt = []
for row in (b,c):
    native = returned[row["id"]]
    data = dict(native,revision="r3",couplers=[socket],
                notes=native.get("notes", []) + [sleeve_tag,sleeve_dim,alignment])
    bad = dict(data,notes=[dict(sleeve_tag,references=[dict(target,couplerType="wrong")])])
    reject(lambda: history.native_digest(bad,doc,row["id"],"r3"))
    reject(lambda: history.native_digest(dict(data,couplers=[]),doc,row["id"],"r3"))
    receipt.append(dict(id=row["id"],revision="r3",before="r2",stamp="a"*64,native=data))
assert history.control(dict(format=link.FORMAT,batch=dict(batch,scope=link.scene_scope(ctx.scene),rows=receipt))) == {"count":2}
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "coupler.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
ctx = bpy.context
pieces = {o[link.IDENTITY]:o for o in ctx.scene.objects if o.get(link.DOCUMENT)==doc}
ctx.view_layer.objects.active = pieces[b["id"]]
targets, missing = history.annotation_targets(ctx)
assert not missing and {pieces[c["id"]],pieces[other["id"]],pieces[host["id"]]} <= set(targets)
returned = {r["id"]:r["native"] for r in export(history.ACTION)}
assert all(returned[r["id"]] == r["native"] for r in receipt)
assert history.note_counts(history.coupler_notes(returned[b["id"]])) == (2,1,2)
assert history.chain_summary(history.read(ctx.scene,doc),doc,mixed) == (3,2,3,1)
reject(lambda: export(history.V9))
print("PASS · Coupler-only tag, global dimension and viewless lock without a mesh, old client rejected")
# Two types share the same RFA. On the second position the physical
# start and end are reversed by Revit's Bent workshop instructions.
from lumora_blender import revit_rfa as rfa
assert len(export(history.V10)) == len(returned)
raw = rfa.MAGIC + b"TEST"*200
digest = sha256(raw).hexdigest()
encoded = base64.b64encode(raw).decode()
meta = dict(hash=digest, category=-2009060, family="Sleeves", name="M16", typeId="sleeve", typeRevision="t1")
mapping = dict(count=3, excluded=[], reversed=[1], workshop="Bent")
left = dict(socket, rfa=meta, sockets=[socket["sockets"][0],dict(socket["sockets"][1],positions=mapping)])
right = dict(id="revit-terminal", type=dict(id="terminal",revision="t2"),
             rfa=dict(meta,typeId="terminal",typeRevision="t2",name="Terminal"),
             sockets=[dict(key=c["id"],end=1,positions=mapping)])
updates = []
for row in (b,c):
    data=dict(returned[row["id"]],revision="r4",couplers=[left] if row is b else [left,right])
    updates.append(dict(id=row["id"],revision="r4",before="r3",stamp="a"*64,native=data))
updates[0]["rfas"]={digest:encoded}
for change in (dict(reversed=[1,1]),dict(excluded=[1]),dict(reversed=[3]),dict(workshop="Straight"),
               dict(count=4),dict(reversed=[])):
    altered = dict(right,sockets=[dict(right["sockets"][0],positions=dict(mapping,**change))])
    reject(lambda: history.native_digest(dict(data,couplers=[left,altered]),doc,c["id"],"r4"))
for bad in (dict(meta,category=0),dict(meta,typeRevision="wrong"),dict(meta,typeId="wrong")):
    try:
        rfa.keys(dict(data,couplers=[dict(left,rfa=bad)]))
        raise AssertionError("wrong family accepted")
    except LinkError as exc:
        assert exc.code=="REVIT_RESTORE_RFA"
assert history.control(dict(format=link.FORMAT,batch=dict(batch,scope=link.scene_scope(ctx.scene),rows=updates)))=={"count":2}
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "types.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
rows=export(history.ACTION)
assert sum(1 for r in rows if r.get("rfas")=={digest:encoded})==1
assert next(r["native"] for r in rows if r["id"]==c["id"])==data
assert rfa.comparable(data)==rfa.comparable(dict(data,couplers=[dict(left,rfa=dict(meta,hash="0"*64)),right]))
reject(lambda: export(history.V10))
print("PASS · Two coupler types, mixed end positions, RFA deduplication, scoped receipt, reopen and legacy protection")
addon.unregister()
print("PASS · Angular and radial dimensions, multi-tags, viewless locks, RVT-scoped selection and .blend")
