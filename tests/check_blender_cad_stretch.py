"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_cad_stretch.py"""
import json
import math
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import cad_plan, cad_live, cad_live_geometry, cad_ports, cad_stretch, scene

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
scale = bpy.context.scene.unit_settings.scale_length = .1
pipe = dict(id="A", layer="P", category="IfcPipeSegment", kind="path",
            points=[[0,0,0],[2,0,0]], width=.08, height=.08, offset=1.)
valve = dict(pipe, id="V", category="IfcValve", kind="block", points=[[2.1,0,0]],
             ports=[[2,0,0],[2.2,0,0]], width=.2, height=.12)
other = dict(pipe, id="B", points=[[2.2,0,0],[5,0,0]])
duct = dict(pipe, id="D", category="IfcDuctSegment", offset=2.5, width=.4, height=.25)
elbow = dict(duct, id="E", category="IfcDuctFitting", kind="block", points=[[2,0,0]])
outlet = dict(duct, id="F", points=[[2,0,0],[2,3,0]])
request = dict(items=[pipe,valve,other,duct,elbow,outlet], toleranceMm=12)
plan = cad_plan.build(request)


def parts(plan):
    return {o["CAD.Handle"]: o for o in bpy.context.scene.objects if o.get(cad_live.BATCH) == plan["batch"]}


def axis(obj):
    return cad_live_geometry.run(obj, json.loads(obj[cad_live.SOURCE]), scale)["points"]


def port_positions(obj):
    return dict(cad_ports.world_ports(obj, obj.matrix_world, scale))


def coincident(a, b):
    left, right = port_positions(a), port_positions(b)
    common = left.keys() & right.keys()
    assert common and all(math.dist(left[k],right[k]) < .00001 for k in common), (left,right)


def near(p, q):
    assert math.dist(p,q)<.00001, (p,q)


def profile(obj, width, height=None):
    v = [obj.matrix_world @ v.co * scale for v in obj.data.vertices]
    n = 4 if height else 16
    for i in range(0,len(v),n):
        a = v[i+1 if height else i+8] - v[i]
        b = v[i+3 if height else i+4] - v[i]
        assert abs(a.length-width)<.00001, a
        if height:
            assert abs(b.length-height)<.00001, b
        normal = a.cross(b).normalized()
        tangent = (v[i+n] - v[i]) if i%(2*n)==0 else (v[i]-v[i-n])
        assert abs(normal.dot(tangent.normalized())) > .9999


o = parts(plan)
mat = o["D"].active_material
o["V"].location += Vector((3,5,4))
o["V"].rotation_euler.z = math.pi/2
o["E"].location += Vector((6,4,2))
# Force the export before the debounce timer fires.
assert scene.ifc_bytes().count(b"IFCRELCONNECTSPORTS(") == 4
near(axis(o["A"])[0], (0,0,1))
near(axis(o["A"])[1], (2.4,.4,1.4))
near(axis(o["B"])[0], (2.4,.6,1.4))
near(axis(o["B"])[1], (5,0,1))
near(axis(o["D"])[1], (2.6,.4,2.7))
near(axis(o["F"])[0], (2.6,.4,2.7))
near(axis(o["F"])[1], (2,3,2.5))
for a, b in [("A","V"),("B","V"),("D","E"),("F","E")]:
    coincident(o[a],o[b])
    profile(o[a],.08) if b=="V" else profile(o[a],.4,.25)
assert o["D"].active_material == mat
previous = [cad_live_geometry.signature(o[k].data) for k in o]
for _ in range(3):
    assert cad_live.refresh(plan)["connections"] == 4
assert previous == [cad_live_geometry.signature(o[k].data) for k in o]
# Save and open, then move a second time.
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder)/"Prueba.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
o = parts(plan)
o["E"].location.z += 2
assert cad_live.refresh(plan)["connections"] == 4
near(axis(o["D"])[1], (2.6,.4,2.9))
# Disable follow on this fitting only, leaving the pipes fixed.
o["V"][cad_stretch.FOLLOW] = False
o["V"].location.x += 3
assert cad_live.refresh(plan)["connections"] == 2
near(axis(o["A"])[1], (2.4,.4,1.4))
o["V"].location.x -= 3
assert cad_live.refresh(plan)["connections"] == 4

# A tee inserted at the middle of the main can slide, then bend both spans.
trunk = dict(pipe, points=[[0,0,0],[6,0,0]])
branch = dict(pipe, id="B", points=[[3,0,0],[3,2,0]])
tee = dict(pipe, id="T", category="IfcPipeFitting", kind="block", points=[[3,0,0]])
joined = cad_plan.build(dict(items=[trunk,branch,tee]))
j = parts(joined)
j["T"].location.x += 5
assert cad_live.refresh(joined)["connections"] == 2
assert len(axis(j["A"])) == 2
near(axis(j["B"])[0],(3.5,0,1))
for delta in (2, 6, -4):
    j["T"].location.z += delta
    report = cad_live.refresh(joined)
    assert report["connections"] == 2, report
    path = axis(j["A"])
    assert len(path) == 3
    near(path[0],(0,0,1))
    near(path[-1],(6,0,1))
    near(path[1],axis(j["B"])[0])
    near(path[1],j["T"].location * scale)
    coincident(j["T"],j["A"])
    profile(j["A"],.08)
# Other imports, including repeated handles, remain independent.
near(axis(o["D"])[1], (2.6,.4,2.9))

# User edits survive and a blocked contact is reported.
j["B"].data.vertices[0].co.x += .1
j["B"].data.update()
edited = cad_live_geometry.signature(j["B"].data)
j["T"].location.z += 4
r = cad_live.refresh(joined)
assert ("B","stretchProtected") in r["issues"], r
assert cad_live_geometry.signature(j["B"].data) == edited
# A valve attached to a line with a branch keeps the branch at its takeoff.
anchored = cad_plan.build(dict(items=[pipe,valve,other,dict(branch,id="C")]))
a = parts(anchored)
a["V"].location.y -= 10
r = cad_live.refresh(anchored)
assert r["connections"] == 3, r
near(axis(a["B"])[1],(3,0,1))
near(axis(a["C"])[0],(3,0,1))
coincident(a["B"],a["C"])
# Do not silently collapse a segment to zero length.
a["V"].location = (1,0,10)
r = cad_live.refresh(anchored)
assert ("A","stretchConflict") in r["issues"],r
near(axis(a["A"])[1],(2,-1,1))
# A 0.51 linked file has the original paired ports but no stretch metadata.
# Move the fitting as the very first action after reopening it.
legacy = cad_plan.build(request)
for obj in parts(legacy).values():
    data = json.loads(obj[cad_live.SOURCE])
    data.pop("ties", None)
    data.pop("signature", None)
    obj[cad_live.SOURCE] = json.dumps(data)
    if cad_stretch.FOLLOW in obj:
        del obj[cad_stretch.FOLLOW]
cad_live.install(False)
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder)/"Legacy.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    cad_live.install(True)
    bpy.ops.wm.open_mainfile(filepath=path)
o = parts(legacy)
o["V"].location.y += 7
assert cad_live.refresh(legacy)["connections"] == 4
near(axis(o["B"])[0],(2.2,.7,1.))
# A second import of the same IDs remains separate.
near(axis(parts(plan)["B"])[0],(2.4,.6,1.4))
addon.unregister()
print("PASS valve rotation, sloped ducts, unchanged profiles, tees, manual protection, save/reload, IFC")
