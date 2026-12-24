"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_cad_routing.py"""
import json
import math
from pathlib import Path
import sys
import tempfile

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import cad_live, cad_live_geometry as geometry, cad_plan, scene
from lumora_blender.link import LinkError

addon.register()
scale = bpy.context.scene.unit_settings.scale_length = .1
pipe = dict(id="P", layer="P", category="IfcPipeSegment", kind="path",
            points=[[0,0,0],[6,0,0]], width=.12, height=.12, offset=1.)
wall = dict(pipe, id="M", category="IfcWall", points=[[3,-1,0],[3,1,0]], width=.2, height=3, offset=0)
beam = dict(wall, id="B", category="IfcBeam", height=.5, offset=.8)
duct = dict(pipe, id="D", category="IfcDuctSegment", width=.32, height=.18)
valve = dict(pipe, id="V", category="IfcValve", kind="block", points=[[0,0,0]])
check = dict(mode="CHECK",clearanceMm=20)
auto = dict(mode="90",clearanceMm=20)
drain = dict(mode="45",clearanceMm=50,slope=2)


def build(*items):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    return cad_plan.build(dict(items=list(items)))


def part(uid):
    return next(o for o in bpy.context.scene.objects if o.get("CAD.Handle") == uid)


def axis(uid):
    obj = part(uid)
    return geometry.run(obj, json.loads(obj[cad_live.SOURCE]), scale)["points"]


def manifold(uid):
    bm = bmesh.new()
    bm.from_mesh(part(uid).data)
    assert all(e.is_manifold and e.is_contiguous for e in bm.edges)
    assert bm.calc_volume(signed=True) > 0
    bm.free()


def select(uid):
    bpy.ops.object.select_all(action="DESELECT")
    obj = part(uid)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


for invalid in [dict(duct,routing=drain),dict(pipe,routing=dict(mode="45",slope=-1)),
                dict(pipe,routing=dict(mode="45",clearanceMm=1001)),dict(wall,routing=check)]:
    try:
        cad_plan.inspect({"items":[invalid]})
        raise AssertionError("Invalid routing accepted")
    except LinkError:
        pass

# A solid obstacle, a cut, and a translated obstacle use actual geometry.
door = dict(wall,id="W",category="IfcDoor",kind="block",points=[[3,0,0]],
            rotation=math.pi/2, centered=True,width=1,height=2.1)
plan = build(dict(pipe,routing=check),wall,door)
assert plan["checked"] == 1 and not plan["clashes"], plan
part("W").location.y += 20
r = cad_live.refresh(plan)
assert r["clashes"] == [("P", part("M").name)],r
select("P")
assert bpy.ops.lumora.cad_clashes() == {"FINISHED"}
assert set(bpy.context.selected_objects) == {part("P"),part("M")}
assert bpy.ops.lumora.cad_route(mode="90",gap=50) == {"FINISHED"}
r = cad_live.refresh(plan)
assert r["bends"] == 4 and r["clashCount"] == 0, (r,axis("P"))
manifold("P")
part("M").location.y += 30
assert cad_live.refresh(plan)["bends"] == 0
assert len(axis("P")) == 2

for barrier in (beam, dict(duct,points=[[3,-2,0],[3,2,0]]),
                dict(pipe,id="X",system="cold",points=[[3,-2,0],[3,2,0]])):
    plan = build(dict(pipe,routing=check),barrier)
    assert plan["clashCount"] == 1,plan
    part(barrier["id"]).location.z += 15
    assert not cad_live.refresh(plan)["clashes"]

# Clearance only. A pipe entirely inside a beam is also a clash.
plan = build(dict(pipe,routing=check),dict(beam,offset=1.07))
assert plan["clashCount"] == 1
select("P")
bpy.ops.lumora.cad_route(mode="CHECK",gap=0)
assert not cad_live.refresh(plan)["clashes"]
plan = build(dict(pipe,routing=auto),dict(beam,points=[[-1,0,0],[7,0,0]],width=1))
assert plan["clashCount"] == 1,plan

# Sloped bypass follows a moving valve, without adding more bends at every refresh.
plan = build(dict(pipe,routing=drain),wall,valve)
assert plan["connections"] == 1 and plan["bends"] == 4 and not plan["clashes"], (plan,axis("P"))
assert part("P")["CAD.MEP.Bends"] == "45, 45, 45, 45"
for i in range(3):
    part("V").location.z += 1
    r = cad_live.refresh(plan)
    path = axis("P")
    assert r["connections"] == 1 and r["bends"] == 4 and r["issueCount"] == 0, (path,r)
    assert math.dist(path[0],part("V").location*scale)<.00001
    assert abs(path[1][1]-path[0][1]) < .00001
    assert abs(path[-1][1]-path[-2][1]) < .00001
    for a,b in zip(path,path[1:]):
        assert abs(a[2]-b[2]-.02*math.dist(a[:2],b[:2]))<.00001
    manifold("P")
before = geometry.signature(part("P").data)
for i in range(4):
    assert not cad_live.refresh(plan)["clashes"]
    assert geometry.signature(part("P").data)==before
with tempfile.TemporaryDirectory() as d:
    path = str(Path(d)/"Routing.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    assert cad_live.refresh(plan)["bends"] == 4
    assert geometry.signature(part("P").data)==before
    assert b"IFCRELCONNECTSPORTS(" in scene.ifc_bytes()

# Two fixed ends keep their elevations, including after a fitting moves.
plan = build(dict(pipe,routing=drain),valve,dict(valve,id="R",points=[[6,0,0]]))
assert ("P","slopeConflict") in plan["issues"] and plan["connections"] == 2,plan
part("R").location.z -= 1.2
r = cad_live.refresh(plan)
assert r["connections"] == 2 and r["issueCount"] == 0, r

plan = build(dict(duct,routing=auto),beam)
assert plan["bends"] == 4 and plan["clashCount"] == 0,(plan,axis("D"))
manifold("D")
v = part("D").data.vertices
assert abs((v[0].co-v[1].co).length*scale-.32)<.00001
assert abs((v[0].co-v[3].co).length*scale-.18)<.00001
part("D").data.vertices[0].co.x += .01
manual = geometry.signature(part("D").data)
assert ("D","stretchProtected") in cad_live.refresh(plan)["issues"]
assert geometry.signature(part("D").data) == manual
# An existing square corner is also bevelled, not just new diversions.
plan = build(dict(pipe,routing=drain,points=[[0,0,0],[3,0,0],[3,3,0],[6,3,0]]))
assert part("P")["CAD.MEP.Bends"] == "45, 45, 45, 45",axis("P")
before = geometry.signature(part("P").data)
for _ in range(3):
    cad_live.refresh(plan)
    assert geometry.signature(part("P").data) == before, axis("P")
select("P")
bpy.ops.lumora.cad_route(mode="90")
assert part("P")["CAD.MEP.Bends"] == "90, 90",axis("P")
manifold("P")
# A real contact is local. A remote crossing of the same runs is still a clash.
branch = dict(pipe,id="T",points=[[0,0,0],[0,2,0],[4,2,0],[4,-1,0]])
plan = build(dict(pipe,routing=check),branch)
assert plan["connections"] == 1 and plan["clashCount"] == 1, plan
plan = build(dict(pipe,routing=auto),dict(branch,points=[[0,0,0],[0,2,0]]),valve)
assert plan["clashCount"] == 0 and plan["bends"] == 0, plan
print("PASS routing, clearance, openings, slope, real mesh, fixed ports, manual protection, reload, IFC")
addon.unregister()
