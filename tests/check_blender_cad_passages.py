"""Integration of DWG review with real meshes, reinforcement and anchored MEP runs."""
from pathlib import Path
import json
import sys
import bpy
import bmesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"blender"))
import lumora_blender as addon
from lumora_blender import cad_plan, cad_live, cad_live_geometry, cad_passages, guided_rebar, rebar_panel as bars
from lumora_blender.link import LinkError

addon.register()
ctx=bpy.context
ctx.scene.unit_settings.scale_length=.1


def review(message):
    return cad_plan.revision(dict(message,action="preview"))


def apply(message,selected):
    return cad_plan.revision(dict(message,action="apply",selected=selected,token=review(message)["token"]))


def read(message,uid):
    return next(r for r in review(message)["rows"] if r["id"]==uid)


def obj(key):
    return next(o for o in ctx.scene.objects if o.get("CAD.Handle")==key)


def reservations(message):
    return cad_plan.revision(dict(message,action="passages",token=review(message)["token"]))


def drawing(rev,x,mode="AUTO"):
    pipe=dict(id="A",category="IfcPipeSegment",kind="path",layer="P",width=.08,height=.08,
              points=[[0,0,0],[8,0,0]],offset=1.)
    branch=dict(pipe,id="B",points=[[8,0,0],[8,3,0]])
    support=dict(pipe,id="C",category="IfcColumn",kind="block",width=.45,height=3.,
                 offset=0.,points=[[x,0,0]])
    return dict(drawingId="protected",items=[pipe,support,branch],revision=rev,mepReview=mode,
                origin=[0,0,0],mepClearanceMm=45)


apply(drawing(1,-2),["A","B","C"])
column=obj("C")
part,basis=bars.recognize(column,ctx)
spec=guided_rebar.settings(ctx,column,part["kind"])
column[bars.KEY]=json.dumps(spec)
bars.place(column,bars.steel.layout(part,spec),basis,.1)
ctx.view_layer.update()
steel=bars.children(column)
pipe=obj("A")
check=drawing(2,4,"CHECK")
before=pipe.data
report=read(check,"A")
assert report["inspection"]["status"]=="review" and report["inspection"]["widthMm"]==170,report
assert report["inspection"]["steel"],report
assert reservations(check)["count"]==1
assert reservations(check)["count"]==1
assert len([o for o in ctx.scene.objects if o.get(cad_passages.TAG)])==1
assert pipe.data==before and column.location.x<0
auto=drawing(2,4)
row=read(auto,"A")
assert row["inspection"]["status"]=="reroute" and row["inspection"]["bends"]==4,row
assert row["group"]==read(auto,"C")["group"]
try:
    apply(auto,["A"])
except LinkError:
    pass
else:
    raise AssertionError("Partial bypass was accepted")
assert reservations(auto)["count"]==0
token=review(auto)["token"]
bpy.ops.mesh.primitive_cube_add(location=(40,0,10),scale=(30,20,25))
blocker=ctx.active_object
blocker["ifc_class"]="IfcSlab"
try:
    cad_plan.revision(dict(auto,action="apply",token=token,selected=["A","C"]))
except LinkError:
    pass
else:
    raise AssertionError("Stale detour")
bpy.data.objects.remove(blocker,do_unlink=True)
assert apply(auto,["A","C"])["rerouted"]==1
assert pipe==obj("A") and column==obj("C") and bars.children(column)==steel
part,basis=bars.recognize(column,ctx)
bars.collect(ctx.scene,dict(parts=[part],basis=basis),only=steel)
bm=bmesh.new()
bm.from_mesh(pipe.data)
assert all(e.is_manifold for e in bm.edges)
bm.free()
data=json.loads(pipe[cad_live.SOURCE])
pts=cad_live_geometry.run(pipe,data,.1)["points"]
assert len(pts)==6 and abs(pts[0][0])<1e-5 and abs(pts[-1][0]-8)<1e-5
assert pipe["CAD.MEP.Neighbors"]=="B"
assert all(r["state"]=="same" for r in review(auto)["rows"]),review(auto)
assert read(drawing(3,4,"OFF"),"A")["state"]=="same"
browser=drawing(2,4)
for item in browser["items"]:
    item["offset"]=int(item["offset"])
assert all(r["state"]=="same" for r in review(browser)["rows"])
# Fixed ports inside a column are never moved to force an offset.
end=drawing(3,0)
end["items"][0]["points"]=[[0,0,0],[7,0,0]]
assert read(end,"A")["inspection"]["status"]=="review"
assert read(end,"A")["state"] in ("geometry","joint")
duct=drawing(1,4,"CHECK")
duct["drawingId"]="air"
duct["items"]=duct["items"][:2]
duct["items"][0].update(category="IfcDuctSegment",width=.25,height=.15)
inspection=read(duct,"A")["inspection"]
assert (inspection["widthMm"],inspection["heightMm"])==(340,240)
pipe.location.x+=1
ctx.view_layer.update()
assert read(auto,"A")["state"]=="local"
addon.unregister()
print("PASS physical CAD clashes, reservations, rebar, stale scene, connected bypass and replay")
