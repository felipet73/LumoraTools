"""blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_cad_revision.py"""
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import cad_plan, cad_revision
from lumora_blender.link import LinkError, LinkServer


def refuse(fn):
    try:
        fn()
    except LinkError:
        return
    raise AssertionError("Unsafe revision accepted")


def plan(revision, *items):
    return dict(drawingId="drawing-1", name="Plan", revision=revision, items=list(items))


def preview(message):
    result = cad_plan.revision(dict(message, action="preview"))
    return {r["id"]: r["state"] for r in result["rows"]}


def command(message, *handles):
    token = cad_plan.revision(dict(message, action="preview"))["token"]
    return dict(message, action="apply", selected=list(handles), token=token)


def obj(handle):
    return next(o for o in bpy.context.scene.objects if o.get("CAD.Handle") == handle)


a = dict(id="A", layer="W", category="IfcWall", kind="path", width=.15, height=3.,
         offset=0., points=[[0, 0, 0], [6, 0, 0]])
b = dict(a, id="B", points=[[0, 4, 0], [6, 4, 0]])
c = dict(a, id="C", kind="block", category="IfcDoor", block="Door", points=[[2, 0, 0]],
         centered=True, width=.9, height=2.1)
d = dict(a, id="D", points=[[0, 8, 0], [6, 8, 0]])
first = plan(1, a, b, c)
assert set(preview(first).values()) == {"create"}
refuse(lambda: cad_plan.revision(command(first, "C")))
server = LinkServer("blender", "test", {"cadRevision":cad_plan.revision})
rpc = dict(first, type="lumora.blender.cadRevision")
check = server.handle(dict(rpc, id="req-1", action="preview"))
assert check["ok"], check
apply_first = dict(rpc, action="apply", token=check["result"]["token"], selected=["A","B","C"])
assert server.handle(dict(apply_first, id="req-2", level="other"))["error"] == "CAD_STALE"
created = server.handle(dict(apply_first, id="req-3"))
assert created["ok"] and created["result"]["created"] == 3, created
refuse(lambda: cad_plan.build(first))
assert set(preview(first).values()) == {"same"}, preview(first)
obj("A").name = "Edited"
obj("A")["custom"] = 53
obj("A").data.materials[0] = bpy.data.materials.new("Local finish")
ident = obj("A").as_pointer()
obj("B").location.y += 1
second = plan(2, d, dict(c,points=[[4,0,0]]), dict(b,height=4),a)
expected={"A":"update","C":"update","B":"conflict","D":"create"}
assert preview(second)==expected, preview(second)
refuse(lambda: cad_plan.revision(command(second,"B")))
old = command(second,"A","C")
obj("A").location.y += .3
refuse(lambda: cad_plan.revision(old))
obj("A").location.y = 0
assert preview(second)==expected, preview(second)
# Roll back an interrupted swap before retrying.
apply = command(second,"A","C","D")
original = cad_revision._replace
def fail_once(o, props):
    if props["CAD.Revision"] == 2 and o["CAD.Handle"] == "A":
        raise ValueError("test")
    original(o,props)
with patch.object(cad_revision,"_replace",fail_once):
    refuse(lambda:cad_plan.revision(apply))
assert preview(second)==expected, preview(second)
result=cad_plan.revision(apply)
assert result["created"]==1 and result["updated"]==2
assert obj("A").as_pointer()==ident and obj("A").name=="Edited" and obj("A")["custom"]==53
assert obj("A").data.materials[0].name=="Local finish"
assert obj("C").location.x==4 and obj("B").location.y==5
assert preview(second)==dict(A="same",B="conflict",C="same",D="same"),preview(second)
refuse(lambda:cad_plan.revision(apply))
assert all(x=="older" for x in preview(first).values() if x!="absent")
with tempfile.TemporaryDirectory() as tmp:
    path=str(Path(tmp)/"test.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path,load_ui=False)
    assert preview(second)["A"]=="same"
bpy.data.objects.remove(obj("D"),do_unlink=True)
assert preview(second)["D"]=="deleted"
dupe=obj("A").copy()
bpy.context.scene.collection.objects.link(dupe)
assert preview(second)["A"]=="duplicate"
print("PASS CAD revisions, linked openings, stale guards, rollback, persistence and local conflicts")

# Existing imports must opt into a baseline. No geometry is replaced.
legacy = dict(plan(1,dict(b,id="E")),drawingId="older-dwg")
cad_plan.build(legacy)
assert preview(legacy)=={"E":"adopt"},preview(legacy)
old_mesh = obj("E").data
obj("E").location.y += 1
assert preview(legacy)=={"E":"unverified"}
obj("E").location.y -= 1
cad_plan.revision(command(legacy,"E"))
assert obj("E").data == old_mesh and preview(legacy)=={"E":"same"}

replacement = dict(legacy, revision=2, items=[dict(b,id="EE")])
assert preview(replacement) == {"E":"absent","EE":"identity"},preview(replacement)
from uuid import uuid4
def imported(handle):
    return dict(b,id=str(uuid4()),sourceHandles=[handle],packageId=str(uuid4()),revision=1,storey="Level")
p,q=imported("A0"),imported("A1")
package=dict(plan(1,p,q),drawingId="pack")
assert set(preview(package).values())=={"create"}
cad_plan.revision(command(package,p["id"].upper(),q["id"].upper()))
assert set(preview(package).values())=={"same"}
alias=dict(package,revision=2,items=[dict(b,id="A0")])
assert preview(alias)["A0"]=="identity"
print("PASS legacy adoption and shared DWG handles across CAD-BIM formats")

# Same source handles in two insertions. Their walls coincide intentionally.
# The repeated reference must not steal the other opening or its history.
def instance(scope, wall, door, x):
    ref = dict(instance=scope, name="ARQ")
    return [dict(a, id=wall, xref=dict(ref, handle="A"), xrefHandles=["A","B"]),
            dict(c, id=door, xref=dict(ref, handle="C"), points=[[x,0,0]], dynamic=True,
                 parameters={"Visibilidad":"Puerta"})]


def repeated(rev, x):
    return dict(plan(rev, *instance("1A/1B", "FA", "FB", x),
                     *instance("2A/1B", "FC", "FD", 4)), drawingId="xref-test")


multi = repeated(1, 2)
assert set(preview(multi).values()) == {"create"}, preview(multi)
cad_plan.revision(command(multi, "FA", "FB", "FC", "FD"))
assert obj("FA")["CAD.Xref.Handles"] == "A, B"
assert obj("FB")["CAD.Xref.Instance"] == "1A/1B"
pointers = {k:obj(k).as_pointer() for k in ("FA", "FB", "FC", "FD")}
obj("FD").location.x += .25
updated = repeated(2, 3)
assert preview(updated) == {"FA":"update","FB":"update","FC":"same","FD":"local"}, preview(updated)
cad_plan.revision(command(updated, "FA", "FB"))
assert obj("FB").location.x == 3 and obj("FD").location.x == 4.25
assert all(obj(k).as_pointer() == ptr for k,ptr in pointers.items())
assert set(preview(updated).values()) == {"same", "local"}
assert preview(dict(updated, items=updated["items"][:2]))["FC"] == "absent"
refuse(lambda: preview(repeated(3, 3) | {"items":instance("../X", "FA", "FB", 3)}))
print("PASS repeated xref, separate hosts, local edits, unloaded reference and stable instances")

# Move the external plant as a unit, then edit the pipe locally before a new reload.
def floor(rev, delta):
    wall, door = instance("AB", "B1", "B2", 2)
    rows = [wall, door,
            dict(a, id="B3", category="IfcSpace", kind="contour", cadLabel="Sala",
                 points=[[0,0,0], [6,0,0], [6,4,0], [0,4,0]]),
            dict(a, id="B4", category="IfcGridAxis", cadLabel="A", width=.01, height=.01),
            dict(a, id="B5", category="IfcPipeSegment", width=.05, height=.05,
                 points=[[0,2,1],[6,2,1]])]
    for row in rows:
        row["points"] = [[x+delta, y, z+3] for x,y,z in row["points"]]
        row["storey"] = "Planta alta"
        row.setdefault("xref", dict(instance="AB", name="ARQ", handle=row["id"]))
    return dict(plan(rev, *rows), drawingId="levels")


keys = ("B1","B2","B3","B4","B5")
cad_plan.revision(command(floor(1,0), *keys))
assert obj("B3")["CAD.AreaM2"] == 24 and obj("B4")["CAD.Label"] == "A"
assert obj("B3").hide_render and obj("B4").display_type == "WIRE"
ids = [obj(k).as_pointer() for k in keys]
cad_plan.revision(command(floor(2,5), *keys))
assert all(obj(k)["ifc_storey"] == "Planta alta" for k in keys)
assert set(preview(floor(2,5)).values()) == {"same"}
assert obj("B5").location.x == 5 and obj("B2").location.x == 7
obj("B5").location.y += .5
assert preview(floor(3,7))["B5"] == "conflict"
cad_plan.revision(command(floor(3,7), *keys[:-1]))
assert obj("B5").location.y == 2.5 and [obj(k).as_pointer() for k in keys] == ids
print("PASS Xref floor translation with room, grid, hosted door and protected pipe")
