"""blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_cad_joints.py"""
from pathlib import Path
import sys, json, tempfile
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"blender"))
import lumora_blender as addon
from lumora_blender import cad_plan, rebar_panel as bars, guided_rebar
from lumora_blender.link import LinkError

addon.register()
ctx=bpy.context
def drawing(revision,x):
    def make(uid,category,points,w,h,offset=0):
        return dict(id=uid,layer="0",category="Ifc"+category,points=points,width=w,height=h,offset=offset,
                    kind={1:"block",2:"path",4:"contour"}[len(points)])
    return dict(drawingId="frame",revision=revision,items=[
        make("C","Column",[[x,0,0]],.4,3),
        make("B","Beam",[[0,0,0],[5,0,0]],.35,.5,2.5),
        make("F","Footing",[[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]],1,.5,-.5),
        make("S","Slab",[[0,0,0],[5,0,0],[5,4,0],[0,4,0]],.22,.22,2.78),
        make("A1","PipeSegment",[[0,0,3],[0,-2,3]],.06,.06),
        make("A2","PipeSegment",[[0,-2,3],[-2,-2,3]],.06,.06),
        make("D","Column",[[9,9,0]],.35,3)])
def objects():
    return {o["CAD.Handle"]:o for o in ctx.scene.objects if o.get("CAD.Handle")}
def preview(m):
    return cad_plan.revision(dict(m,action="preview"))
def apply(m,ids):
    return cad_plan.revision(dict(m,action="apply",token=preview(m)["token"],selected=list(ids)))
def rows(m):
    return {r["id"]:r for r in preview(m)["rows"]}

one=drawing(1,0)
apply(one,rows(one))
objs=objects()
for k in "CBFS":
    obj=objs[k]
    part,basis=bars.recognize(obj,ctx)
    spec=guided_rebar.settings(ctx,obj,part["kind"])
    obj[bars.KEY]=json.dumps(spec)
    bars.place(obj,bars.steel.layout(part,spec),basis,1.)
ctx.view_layer.update()
two=drawing(2,1)
r=rows(two)
ids=set(objs)-{"D"}
assert {k for k in r if r[k]["state"]=="update"}==ids,r
assert len({r[k]["group"] for k in ids})==1
assert all(r[k]["coordination"]=="follow" for k in ids-{"C"})
try:
    apply(two,["C"])
except LinkError:
    pass
else:
    raise AssertionError("Split a joint")
objs["A2"].location.y+=.1
assert rows(two)["C"]["state"]=="dependency",rows(two)
objs["A2"].location.y=-2
bad=drawing(2,1)
bad["items"][1]["points"][0][0]=-1
assert rows(bad)["B"]["state"]=="joint" and rows(bad)["C"]["state"]=="dependency"
res=apply(two,ids)
assert res["rebarUpdated"]==4 and res["connections"]==1,res
assert objects()==objs and len(objs)==7
assert abs(objs["B"].dimensions.x-4)<1e-6 and abs(objs["F"].location.x)<1e-6
assert all(abs(objs[k].location.x-1)<1e-6 for k in ("A1","A2","S","B","C"))
assert all(row["state"]=="same" for row in rows(two).values()),rows(two)
for k in "CBFS":
    obj=objs[k]
    part,basis=bars.recognize(obj,ctx)
    bars.collect(ctx.scene,dict(parts=[part],basis=basis),only=bars.children(obj))
with tempfile.TemporaryDirectory() as temp:
    path=temp+"/frame.blend"
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    assert all(row["state"]=="same" for row in rows(two).values()),rows(two)
    three=drawing(3,1.5)
    apply(three,ids)
    assert abs(objects()["B"].dimensions.x-3.5)<1e-6 and abs(objects()["A2"].location.x-1.5)<1e-6
# With a second fixed column, the slab edge moves instead of detaching it.
def span(revision,x):
    plan=drawing(revision,x)
    plan["drawingId"]="span"
    plan["items"][-1]["points"]=[[5,0,0]]
    return plan

apply(span(1,0),rows(span(1,0)))
apply(span(2,1),ids)
slab=next(o for o in ctx.scene.objects if o.get("CAD.Drawing")=="span" and o["CAD.Handle"]=="S")
assert abs(slab.dimensions.x-4)<1e-6 and abs(slab.location.x-1)<1e-6
assert all(row["state"]=="same" for row in rows(span(2,1)).values())
addon.unregister()
print("PASS CAD joint, four reinforced hosts, connected MEP, local and DWG conflicts, replay and reload")
