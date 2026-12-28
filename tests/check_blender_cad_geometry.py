"""blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_cad_geometry.py"""
import json
from pathlib import Path
import sys

import bmesh
import bpy

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "blender"))
from lumora_blender import cad_plan
from lumora_blender.link import LinkError

plan = json.loads((root / "docs/geometria-capa-0.lumora-plan.json").read_text())
raw = {row["id"]:row for row in plan["entities"]}
members = [f"{n:X}" for n in range(16, 32)]
stair = dict(raw["10"], points=[[2.55,.4,0],[2.55,4.6,0]], category="IfcStair",
             risers=16, cadHandles=members, width=1.1, height=2.72, offset=0)
column = dict(raw["3"], points=[[0,5,0]], kind="block", category="IfcColumn",
              width=.3, height=3, sectionDepth=.45, offset=0, cadHandles=["3","4","5","6"])
beam = dict(raw["8"], category="IfcBeam", width=.25, height=.4, offset=2.6)
pipes = [dict(raw[str(n)],category="IfcPipeSegment",width=.05,height=.05,offset=0) for n in range(30,34)]
request = dict(drawingId=plan["drawingId"], name=plan["name"], items=[column,beam,stair,*pipes],revision=1)


def preview(message):
    return cad_plan.revision(dict(message, action="preview"))


def apply(message):
    review = preview(message)
    return cad_plan.revision(dict(message, action="apply", token=review["token"],
                                  selected=[r["id"] for r in review["rows"] if r["state"] in ("create","update")]))


def get(handle):
    return next(obj for obj in bpy.context.scene.objects if obj.get("CAD.Handle")==handle)


result = apply(request)
assert result["count"]==7 and result["connections"]>0
assert all(row["state"]=="same" for row in preview(request)["rows"])
flight = get("10")
assert flight["ifc_class"]=="IfcStair" and flight["CAD.Risers"]==16
assert flight["CAD.SourceHandles"].split(", ") == members
assert abs(flight["CAD.RiseM"]-.17)<1e-6 and abs(flight["CAD.TreadM"]-.28)<1e-6
assert abs(get("3").dimensions.y-.45)<1e-6
assert abs(get("8").dimensions.x-5)<1e-6
bm=bmesh.new()
bm.from_mesh(flight.data)
assert all(edge.is_manifold for edge in bm.edges) and bm.calc_volume(signed=True)>0
bm.free()

get("8").location.y+=.3
next_plan=dict(request,revision=2,items=[column,dict(beam,height=.45),dict(stair,points=stair["points"][::-1]),*pipes])
assert apply(next_plan)["updated"]==1
assert get("10")==flight and abs(flight.location.y-4.6)<1e-5
assert abs(get("8").location.y-.3)<1e-5
assert next(r["state"] for r in preview(next_plan)["rows"] if r["id"]=="8")=="conflict"
for invalid in [dict(stair,risers=0),dict(stair,risers=15),dict(stair,cadHandles=["10","10"]),dict(stair,points=[[0,0,0],[0,30,0]])]:
    try:
        preview(dict(request,items=[invalid]))
    except LinkError:
        continue
    raise AssertionError("Invalid stair accepted")
print("PASS anonymous CAD, solid stair, MEP connections, reversed ascent and local beam conflict")

# Changes to approved reinforcement require a fresh review.
import lumora_blender as addon
from lumora_blender import native_guide as guide, floor_guide, rebar_panel
addon.register()
ctx = bpy.context
obj = get("3")
bpy.ops.object.select_all(action="DESELECT")
obj.select_set(True)
ctx.view_layer.objects.active = obj
guide.options(ctx).floor_selected = True
rev = dict(request, items=[dict(column, sectionDepth=.55, height=4, points=[[1,6,3]]),beam,stair,*pipes],revision=3)
before = preview(rev)
assert next(r for r in before["rows"] if r["id"]=="3")["state"]=="update", before
assert bpy.ops.lumora.floor_step(action="SCAN")=={"FINISHED"},guide.RUN
floor=guide.RUN["floor"]
assert floor["total"]==1 and floor_guide.group(floor)[0]["kind"]=="IfcColumn"
assert bpy.ops.lumora.floor_apply(token=floor["version"])=={"FINISHED"}
assert rebar_panel.children(obj)
from lumora_blender import cad_rebar
from unittest.mock import patch

def row(message):
    return next(r for r in preview(message)["rows"] if r["id"]=="3")

def rejected(token):
    try:
        cad_plan.revision(dict(rev,action="apply",token=token,selected=["3"]))
    except LinkError:
        return
    raise AssertionError("Unsafe revision accepted")

review = row(rev)
assert review["state"]=="update",review
assert review["rebar"]["after"]>review["rebar"]["before"]
rejected(before["token"])
groups = rebar_panel.children(obj)
child = groups[0]
child["Fabricante"]="Local"
mat = child.data.materials[0]
initial = [(g.data,g["Cantidad"]) for g in groups]
mesh = obj.data
old_location = obj.location.copy()
# Fail after swapping the curves, before committing the ledger.
token=preview(rev)["token"]
with patch.object(cad_rebar, "_validate", side_effect=[None,ValueError("post-check")]) as check:
    rejected(token)
    assert check.call_count==2
assert mesh==obj.data and obj.location==old_location
assert initial==[(g.data,g["Cantidad"]) for g in groups]
assert preview(rev)["token"]==token
pt=child.data.splines[0].points[0]
x=pt.co.x
pt.co.x+=.02
assert row(rev)["state"]=="reinforced"
rejected(token)
pt.co.x=x
bad=dict(rev,items=[dict(column,width=.09),beam,stair,*pipes])
assert row(bad)["state"]=="reinforced"
result=apply(rev)
assert result["rebarUpdated"]==1
assert get("3")==obj and rebar_panel.children(obj)==groups
assert abs(obj.dimensions.y-.55)<1e-5 and abs(obj.dimensions.z-4)<1e-5
assert child["Fabricante"]=="Local" and child.data.materials[0]==mat
assert row(rev)["state"]=="same"
assert sum(g["Cantidad"] for g in groups)==review["rebar"]["after"]
part,basis=rebar_panel.recognize(obj,ctx)
rebar_panel.collect(ctx.scene,dict(parts=[part],basis=basis),only=groups)
# A second drawing with a rotated beam, slab and footing can update by floor.
from lumora_blender import guided_rebar
def floor_plan(n):
    edge = 4 + n
    return dict(drawingId="second", revision=n, name="Estructura", items=[
        dict(id="B1", layer="0", kind="path", points=[[0,0,0],[edge,1,0]],
             category="IfcBeam", width=.35, height=.55, offset=3),
        *[dict(id=uid, layer="0", kind="contour", category=kind, width=.3, height=h, offset=z,
               points=[[0,0,z],[edge,0,z],[edge,3,z],[0,3,z]])
          for uid,kind,z,h in [("B2","IfcSlab",3,.22),("B3","IfcFooting",0,.5)]]])
apply(floor_plan(1))
hosts=[get(uid) for uid in ("B1","B2","B3")]
for host in hosts:
    part,basis=rebar_panel.recognize(host,ctx)
    spec=guided_rebar.settings(ctx,host,part["kind"])
    host[rebar_panel.KEY]=json.dumps(spec)
    rebar_panel.place(host,rebar_panel.steel.layout(part,spec),basis,1)
ctx.view_layer.update()
review=preview(floor_plan(2))
assert all(r["state"]=="update" and r.get("rebar") for r in review["rows"]),review
assert apply(floor_plan(2))["rebarUpdated"]==3
assert all(r["state"]=="same" for r in preview(floor_plan(2))["rows"])
for host in hosts:
    part,basis=rebar_panel.recognize(host,ctx)
    rebar_panel.collect(ctx.scene,dict(parts=[part],basis=basis),only=rebar_panel.children(host))
assert len([o for o in ctx.scene.objects if o.get("CAD.Drawing")=="second"])==3
addon.unregister()
print("PASS selective CAD reinforcement, rollback, stale decisions, local edits and replay")
