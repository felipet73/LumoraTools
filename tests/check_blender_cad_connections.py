"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_cad_connections.py"""
import math
import os
from pathlib import Path
import sys
import bpy
from mathutils import Vector
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from lumora_blender import cad_plan, ifc_builder, scene

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
bpy.context.scene.unit_settings.scale_length = .1

wall = dict(id="A+B", layer="A-WALL", kind="path", points=[[0, 0, 0], [6, 0, 0]],
            category="IfcWall", width=.2, height=3, offset=0)
door = dict(wall, id="C", kind="block", category="IfcDoor", width=.8, height=2.1, useDynamic=True,
            points=[[2, .1, 0]], scale=[-1, 1, 1], distancesM={"Ancho": 1.})
window = dict(wall, id="D", kind="block", category="IfcWindow", centered=True, width=1.5,
              height=1.2, offset=.9, points=[[4, 0, 0]])
pipe = dict(wall, id="1", layer="Plumbing", category="IfcPipeSegment", points=[[0, 1, 0], [2, 1, 0]],
            width=.05, height=.05, offset=1.)
valve = dict(pipe, id="2", kind="block", category="IfcValve", points=[[2.1, 1, 0]],
             ports=[[2,1,0],[2.2,1,0]], width=.2, height=.1)
other = dict(pipe, id="3", points=[[2.2, 1, 0], [4, 1, 0]])
branch = dict(pipe, id="4", points=[[3, 1.015, 0], [3, 2, 0]])
duct = dict(pipe, id="5", category="IfcDuctSegment", layer="HVAC", width=.3, height=.25, offset=2.5)
elbow = dict(duct, id="6", kind="block", category="IfcDuctFitting", points=[[2, 1, 0]])
vent = dict(duct, id="7", points=[[2, 1, 0], [2, 3, 0]])
items = [wall, door, window, pipe, valve, other, branch, duct, elbow, vent]
request = dict(items=items, toleranceMm=20)
review = cad_plan.inspect(request)
assert len(bpy.context.scene.objects) == 0
assert review["opened"] == 2 and review["issueCount"] == 0, review
assert review["connections"] == 5 and review["networks"] == 2 and review["free"] == 5, review
assert cad_plan.inspect(dict(request, toleranceMm=10))["connections"] == 4
assert not cad_plan.inspect(dict(request, cutOpenings=False))["opened"]
assert not cad_plan.inspect(dict(request, connectMep=False))["links"]
for second in [
    dict(pipe, id="8", points=[[1,.5,0],[1,1.5,0]]),
    dict(pipe, id="8", points=[[2,1,0],[2,2,0]], offset=1.3),
    dict(pipe, id="8", points=[[2,1,0],[2,2,0]], system="Hot"),
    dict(duct, id="8", offset=1.),
]:
    assert not cad_plan.inspect({"items":[dict(pipe,system="Cold"), second]})["connections"]
for change in (dict(rotation=math.pi/2), dict(points=[[2,0,4]]), dict(points=[[.1,0,0]])):
    report = cad_plan.inspect({"items":[wall,dict(door,**change)]})
    assert report["issues"] == [("C","host")], report
assert cad_plan.inspect({"items":[wall, dict(wall,id="F"), door]})["issues"] == [("C","ambiguous")]
assert cad_plan.inspect({"items":[wall,door,dict(door,id="F")]})["issues"] == [("F","overlap")]
full = dict(window, height=3, offset=0, width=6, points=[[3,0,0]])
assert cad_plan.inspect({"items":[wall,full]})["issues"] == [("D","empty")]
summary = cad_plan.build(request)
assert all(summary[k] == review[k] for k in review)
objects = {o['CAD.Handle']:o for o in bpy.context.scene.objects}
assert objects['C']['CAD.Wall'] == 'A+B'
assert objects['A+B']['CAD.Openings'] == 'C, D'
assert objects['2']['CAD.MEP.Neighbors'] == '1, 3'
assert objects['2']['CAD.MEP.Network'] != objects['6']['CAD.MEP.Network']
assert abs(objects['C'].location.y)<1e-6

def solid(x, z):
    return objects['A+B'].ray_cast(Vector((x*10,-3,z*10)),Vector((0,1,0)))[0]

assert not solid(1.5,1) and not solid(4,1.4)
assert solid(1.5,2.5) and solid(4,.45) and solid(4,2.5) and solid(2.7,.4)
data = scene.collect()
m = next(o for o in ifc_builder.describe(data['objects']) if o["ifc_class"]=="IfcWall")
assert m["closed"] and abs(m["volume"]-2.82)<1e-4, m["volume"]
raw=scene.ifc_bytes()
assert raw.count(b"IFCDISTRIBUTIONPORT(")==10
assert raw.count(b"IFCRELCONNECTSPORTS(")==5
assert raw.count(b"IFCRELNESTS(")==7
if path:=os.environ.get("LUMORA_IFC_TEST"):
    Path(path).write_bytes(raw)
# Hidden counterparts do not leave dangling ports.
objects["2"].hide_set(True)
assert scene.ifc_bytes().count(b"IFCRELCONNECTSPORTS(")==3

# A path on the second face of a rotated wall with large map coordinates.
turn=dict(wall,id="8",points=[[500000,9000000,3],[500005,9000000,3],[500008,9000004,3]])
line=dict(window,id="9",kind="path",points=[[500005.6,9000000.8,3],[500006.2,9000001.6,3]])
assert cad_plan.build({"items":[turn,line],"origin":[500000,9000000,0]})["opened"]==1
print("PASS two manifold openings, rays through both voids, exact volume, five MEP links, IFC ports")
