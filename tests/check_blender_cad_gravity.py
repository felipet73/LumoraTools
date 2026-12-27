"""Blender 4.3+. Two revisions of a sloped collector, one fixed tee and a column."""
import bpy
import sys
import json
import math
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"blender"))
import lumora_blender as addon
from lumora_blender import cad_plan,cad_route_view as view,cad_live,cad_live_geometry
from lumora_blender.link import LinkError

addon.register()
scene=bpy.context.scene
scene.unit_settings.scale_length=.1
def plan(n,x):
    pipe=dict(id="A",category="IfcPipeSegment",kind="path",layer="P",width=.0603,height=.0603,
              points=[[0,0,2],[10,0,1.8]],offset=0.)
    lateral=dict(pipe,id="B",points=[[2,3,2.02],[2,0,1.96]])
    column=dict(pipe,id="C",category="IfcColumn",kind="block",width=.4,height=3.,points=[[x,0,0]])
    return dict(drawingId="sewer",items=[pipe,lateral,column],revision=n,mepReview="AUTO",
                origin=[0,0,0],mepClearanceMm=25,mepMinSlope=1,mepRadiusMm=0)

def send(msg,action="preview",**kwargs):
    return cad_plan.revision(dict(msg,action=action,**kwargs))

def row(review):
    return next(r for r in review["rows"] if r["id"]=="A")

def obj(uid):
    return next(o for o in scene.objects if o.get("CAD.Handle")==uid)

one=plan(1,-3)
send(one,"apply",selected=["A","B","C"],token=send(one)["token"])
two=plan(2,6)
from lumora_blender import cad_water
unconfigured=row(send(two))["inspection"]
assert unconfigured["baseline"]["issues"]==["missing"] and unconfigured["baseline"]["cost"] is None
rates=dict(rate=12,price45=4,k45=.4)
fixed=dict(mode="PRESSURE",bore=50,flow=1.,**rates)
local=row(send(dict(two,mepHydraulics=fixed)))["inspection"]
assert abs(local["baseline"]["cost"]-12*math.hypot(10,.2))<1e-5
variant=local["alternatives"][0]["metrics"]
assert variant["cost"]>120 and abs(variant["delta"]-variant["cost"]+local["baseline"]["cost"])<1e-7
assert variant["loss"]>local["baseline"]["loss"] and abs(variant["velocity"]-.509296)<1e-5
head=row(send(dict(two,mepHydraulics=dict(fixed,mode="HEAD",head=1.))))["inspection"]
assert head["alternatives"][0]["metrics"]["flow"]<head["baseline"]["flow"]
assert abs(head["alternatives"][0]["metrics"]["loss"]-1)<1e-6
assert row(send(dict(two,mepHydraulics=dict(fixed,bore=80))))["inspection"]["baseline"]["issues"]==["bore"]
config=dict(mode="GRAVITY",bore=50,manning=.013,fill=75,minimumGrade=1,minSpeed=.1,maxSpeed=3)
obj("A")[cad_water.CONFIG]=json.dumps(dict(config,start=["FLOW",.18],end=["OUTLET",0]))
obj("B")[cad_water.CONFIG]=json.dumps(dict(config,start=["FLOW",.09]))
cad_live.sync(scene)
two["mepHydraulics"]=rates
first=send(two)
issue=row(first)["inspection"]
assert issue["status"]=="reroute" and issue["taps"]==1 and issue["angle"]==45,first
baseline=issue["baseline"]
estimate=issue["alternatives"][1]["metrics"]
assert baseline["network"] and abs(baseline["flow"]-.27)<1e-6,baseline
assert estimate["capacity"]<baseline["capacity"] and estimate["loss"]>baseline["loss"]
assert .25<estimate["velocity"]<2 and .2<estimate["loss"]<.4,estimate
backup=obj("B")[cad_water.CONFIG]
obj("B")[cad_water.CONFIG]=json.dumps(dict(config,start=["FLOW",.15]))
try:
    send(two,"apply",selected=["A","C"],token=first["token"])
    raise AssertionError("stale hydraulic demand")
except LinkError:
    pass
obj("B")[cad_water.CONFIG]=backup
assert issue["series"]=="LR DN 50" and issue["radiusMm"]==76 and issue["grade"]>=1,issue
assert len(issue["alternatives"])==2,issue
assert row(send(dict(two,mepMinSlope=2)))["inspection"]["status"]=="review"
assert row(send(dict(two,mepRadiusMm=15)))["inspection"]["status"]=="review"
before=list(scene.objects)
send(two,"routeView",token=first["token"],focus="A")
assert all(view._lines[i] for i in (0,1,3))
a=view._lines[1]
other=dict(two,mepChoices={"A":1})
second=send(other)
assert second["token"]!=first["token"]
send(other,"routeView",token=second["token"],focus="A")
assert view._lines[1]!=a and list(scene.objects)==before
send(two,"hideRoutes")
assert view._lines is None
try:
    send(other,"apply",selected=["A","C"],token=first["token"])
    raise AssertionError("stale choice")
except LinkError:
    pass
assert send(other,"apply",selected=["A","C"],token=second["token"])["rerouted"]==1
run=obj("A")
saved=json.loads(run["CAD.MEP.ApprovedEstimate"])
assert saved["metrics"]["cost"]==estimate["cost"]
cad_live.sync(scene)
assert abs(run["CAD.Hydraulic.LossM"]-estimate["loss"])<1e-4,dict(run.items())
assert run["CAD.MEP.series"]=="LR DN 50"
assert run["CAD.MEP.Neighbors"]=="B"
pts=cad_live_geometry.run(run,json.loads(run[cad_live.SOURCE]),.1)["points"]
assert len(pts)>30
assert math.dist(pts[0],[0,0,2])<1e-5 and math.dist(pts[-1],[10,0,1.8])<1e-5
for p,q in zip(pts,pts[1:]):
    assert p[2]-q[2] >= math.dist(p[:2],q[:2])*.01-1e-6,(p,q)
assert all(r["state"]=="same" for r in send(two)["rows"]),send(two)
assert list(scene.objects)==before
addon.unregister()
print("PASS commercial LR, gravity grade, tee, 3D alternatives, no data changes, selective approval and replay")
