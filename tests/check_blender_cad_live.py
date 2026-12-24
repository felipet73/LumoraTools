"""blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_cad_live.py"""
import math
from pathlib import Path
import sys
import tempfile
import time
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import lumora_blender as addon
from lumora_blender import cad_plan, cad_live, scene
from lumora_blender.link import LinkError

addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
bpy.context.scene.unit_settings.scale_length = .1
wall = dict(id="A", layer="P", category="IfcWall", kind="path", points=[[0,0,0],[8,0,0]],
            width=.2, height=3, offset=0)
other = dict(wall, id="B", points=[[8,0,0],[8,6,0]])
door = dict(wall, id="C", category="IfcDoor", kind="block", points=[[1,0,0]],
            centered=True, width=.8, height=2.1)
window = dict(door, id="D", category="IfcWindow", points=[[5,0,0]], offset=.9, width=1.2, height=1.2)
pipe = dict(wall, id="1", category="IfcPipeSegment", points=[[0,2,0],[2,2,0]],
            width=.05, height=.05, offset=1., system="agua")
valve = dict(pipe, id="2", category="IfcValve", kind="block", points=[[2.1,2,0]],
             ports=[[2,2,0],[2.2,2,0]], system="")
pipe2 = dict(pipe, id="3", points=[[2.2,2,0],[4,2,0]], system="")
duct = dict(pipe, id="4", category="IfcDuctSegment", offset=2.5, width=.3, height=.25, system="")
elbow = dict(duct, id="5", category="IfcDuctFitting", kind="block", points=[[2,2,0]])
duct2 = dict(duct, id="6", points=[[2,2,0],[2,5,0]])
items = [wall,other,door,window,pipe,valve,pipe2,duct,elbow,duct2]
# Explicit disconnect mode continues to support free movement and reconnection.
req = dict(items=items, toleranceMm=10, stretchMep=False)
result = cad_plan.build(req)
batch = result["batch"]
assert batch and result["opened"] == 2 and result["connections"] == 4


def objects():
    return {o["CAD.Handle"]: o for o in bpy.context.scene.objects if o.get(cad_live.BATCH) == batch}


def solid(w, x, z=1):
    if w == "A":
        return objects()[w].ray_cast(Vector((x*10,-4,z*10)),Vector((0,1,0)))[0]
    return objects()[w].ray_cast(Vector((-4,x*10,z*10)),Vector((1,0,0)))[0]


def tick():
    # The event loop does not run in -b. Require real depsgraph invalidation,
    # then let exactly the timer registered by the add-on process this edit.
    bpy.context.view_layer.update()
    assert bpy.app.timers.is_registered(cad_live._tick) and cad_live._pending, "missed graph update"
    bpy.app.timers.unregister(cad_live._tick)
    time.sleep(.18)
    assert cad_live._tick() is None
    bpy.context.view_layer.update()
    assert not cad_live._pending, "reentered after recut"


o = objects()
assert not solid("A",1) and solid("A",3)
mat = o["A"].active_material
o["C"].location.x += 20
tick()
assert solid("A",1) and not solid("A",3) and o["A"].active_material == mat, o["A"].get(cad_live.ISSUE)
o["C"].scale.x = 2.
tick()
assert not solid("A",3.7) and solid("A",3.9)
o["D"].location.z += 3.
o["D"].scale.z = .5
tick()
assert solid("A",5,1.) and not solid("A",5,1.4) and solid("A",5,1.95)
o["C"].rotation_euler.z = math.pi/2
o["C"].location = (80,20,0)
tick()
assert solid("A",3) and not solid("B",2) and o["C"]["CAD.Wall"] == "B"
o["C"].location.x -= 10
tick()
assert solid("B",2) and "CAD.Wall" not in o["C"] and "CAD.Openings" not in o["B"]
o["C"].location.x += 10
tick()
# Alter a single jamb in the mesh, not just Object.scale.
for v in o["D"].data.vertices:
    if v.co.x > 0:
        v.co.x += 5.
o["D"].data.update()
tick()
assert not solid("A",6,1.4)
o["2"].location.z += .2
tick()
assert o["2"]["CAD.MEP.Neighbors"] == "" and o["2"]["CAD.MEP.OpenEnds"] == 2
assert not o["3"]["CAD.MEP.System"] and "_lumora_cad_ports" not in o["3"]
assert o["4"]["CAD.MEP.Neighbors"] == "5"
o["2"].location.z -= .2
tick()
assert o["2"]["CAD.MEP.Neighbors"] == "1, 3" and o["3"]["CAD.MEP.System"] == "agua"
o["5"].location.x += 10
o["6"].location.y += 10
tick()
assert not o["4"]["CAD.MEP.Neighbors"] and not o["6"]["CAD.MEP.Neighbors"]
o["5"].location.x -= 10
o["6"].location.y -= 10
o["1"].scale.x = .8
# Export immediately, before a timer fires.
assert scene.ifc_bytes().count(b"IFCRELCONNECTSPORTS(") == 3
assert o["2"]["CAD.MEP.Neighbors"] == "3"
o["1"].scale.x = 1
o["1"].location.y += .09
tick()
assert o["1"]["CAD.MEP.Neighbors"] == "2"
o["1"].location.y += .03
tick()
assert not o["1"]["CAD.MEP.Neighbors"]
o["1"].location.y -= .12
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder)/"Prueba.blend")
    o["C"].location.y = 40
    bpy.ops.wm.save_as_mainfile(filepath=path)
    assert solid("B",2) and not solid("B",4)
    bpy.ops.wm.open_mainfile(filepath=path)
o = objects()
assert not solid("B",4)
o["C"].location.y = 20
tick()
assert solid("B",4) and not solid("B",2)
assert scene.ifc_bytes().count(b"IFCRELCONNECTSPORTS(") == 4
bpy.data.objects.remove(o["C"], do_unlink=True)
bpy.data.objects.remove(o["2"], do_unlink=True)
tick()
assert solid("B",2) and not o["1"]["CAD.MEP.Neighbors"]
# Protect manual wall edits and preserve unrelated imports of the same CAD handles.
o["A"].data.vertices[0].co.y += .3
o["A"].data.update()
edited = o["A"].data.vertices[0].co.copy()
o["D"].location.x -= 20
tick()
assert o["A"].data.vertices[0].co == edited and o["A"][cad_live.ISSUE] == "manual"
again = cad_plan.build(req)
static = cad_plan.build(dict(req, drawingId="legacy", autoUpdate=False))
assert not static["batch"]
r = cad_live.refresh(again)
assert again["batch"] != batch and r["connections"] == 4 and r["opened"] == 2, r
assert not o["1"]["CAD.MEP.Neighbors"]
old = bpy.data.collections[static["collection"]]
legacy = {o["CAD.Handle"]: o for o in old.all_objects}
legacy["C"].select_set(True)
bpy.context.view_layer.objects.active = legacy["C"]
legacy["C"].location.x += 15
try:
    cad_plan.relink(dict(req, drawingId="legacy", items=[dict(wall, width=.3), *items[1:]]))
    raise AssertionError("Wrong import settings")
except LinkError:
    assert all(cad_live.BATCH not in obj for obj in old.all_objects)
count = len(bpy.context.scene.objects)
linked = cad_plan.relink(dict(req, drawingId="legacy"))
assert linked["opened"] == 2 and linked["connections"] == 4
assert len(bpy.context.scene.objects) == count and legacy["C"].location.x == 25
assert legacy["A"].ray_cast(Vector((10,-3,10)),Vector((0,1,0)))[0]
assert not legacy["A"].ray_cast(Vector((25,-3,10)),Vector((0,1,0)))[0]
assert len({batch, again["batch"], linked["batch"]}) == 3
# Oblique wall and a Shift+D copy retain distinct references.
axis = Vector((math.cos(.79), math.sin(.79), 0))
angle_plan = cad_plan.build(dict(items=[
    dict(wall, points=[[0,0,0], list(axis*8)]),
    dict(door, points=[list(axis)], rotation=.79)]))
angled = {ob["CAD.Handle"]:ob for ob in bpy.context.scene.objects
          if ob.get(cad_live.BATCH) == angle_plan["batch"]}
second = angled["C"].copy()
angled["C"].users_collection[0].objects.link(second)
second.location += axis*30
tick()
assert angled["A"]["CAD.Openings"] == "C, C~2"
normal = Vector((-axis.y,axis.x,0))
assert not angled["A"].ray_cast(axis*40+normal*3+Vector((0,0,10)), -normal)[0]
addon.unregister()
assert not bpy.app.timers.is_registered(cad_live._tick)
assert cad_live._changed not in bpy.app.handlers.depsgraph_update_post
print("PASS automatic wall recut, moving networks, IFC, deletion, reload, isolated imports, manual protection")
